"""Admin power tools: control room, order search, force actions, audit log, payout history, scorecards."""
import logging
import re

from flask import g, jsonify, request

from . import db
from .miniapp import bp, body
from .miniapp_manage import admin_only, forbidden, is_support, mins_ago, order_card
from .services import dispatch, notify
from .services import orders as osvc
from .services import wallet
from .util import esc, fmt_dt, now, to_int

log = logging.getLogger("bot.miniapp_power")
FINAL = ("delivered", "cancelled")
FORCE_TARGETS = ("awaiting_shop", "preparing", "ready", "picked_up")


# ----------------------------------------------------------------------------
# Audit trail: every state-changing admin call is recorded automatically
# ----------------------------------------------------------------------------
_MUTATING = re.compile(r"/(approve|reject|suspend|toggle|save|reset|new|pay|force|hide|resolve|block|unblock|wallet|dm|remove|"
                       r"invite|add|settings|autopay|alerts|cancel|assign|broadcast|maintenance|feature|day|commission|"
                       r"grant|revoke|test|delete|set|scan|restore|role|cancel)(/|$)")
_SECRET = re.compile(r"token|secret|pass|key|init", re.I)


@bp.after_request
def _audit_admin(resp):
    try:
        p = request.path
        if (request.method == "POST" and p.startswith("/api/ad/") and resp.status_code == 200 and _MUTATING.search(p)
                and not p.startswith("/api/ad/audit") and "/force" not in p and getattr(g, "uid", None)):
            d = request.get_json(silent=True)
            bits = []
            if isinstance(d, dict):
                for k, v in list(d.items())[:6]:
                    if not _SECRET.search(str(k)):
                        bits.append(f"{k}={str(v)[:40]}")
            db.audit(g.uid, p[8:], " ".join(bits))
    except Exception:  # auditing must never break a request
        log.exception("audit hook failed")
    return resp


@bp.route("/api/ad/audit", methods=["POST"])
@admin_only
def ad_audit():
    d = body()
    q = str(d.get("q") or "").strip()[:40].replace("%", "").replace("_", "")
    off = max(0, to_int(d.get("offset")) or 0)
    where, args = "", []
    if q:
        like = "%" + q + "%"
        where = "WHERE a.action LIKE ? OR a.detail LIKE ? OR u.name LIKE ? OR CAST(a.user_id AS TEXT) LIKE ?"
        args = [like, like, like, like]
    rows = db.q(f"SELECT a.*, u.name FROM audit_log a LEFT JOIN users u ON u.id=a.user_id {where} "
                "ORDER BY a.id DESC LIMIT 41 OFFSET ?", tuple(args + [off]))
    more = len(rows) > 40
    return jsonify(rows=[{"id": r["id"], "who": r["name"] or str(r["user_id"]), "action": r["action"], "detail": r["detail"] or "",
                          "at": fmt_dt(r["created_at"])} for r in rows[:40]], more=more, next=off + 40)


# ----------------------------------------------------------------------------
# Control room
# ----------------------------------------------------------------------------
def _stuck():
    t = now()
    out = []

    def add(rows, why, mins):
        for o in rows:
            out.append({"id": o["id"], "code": o["code"], "shop": o["sname"], "status": o["status"], "why": why,
                        "mins": mins(o)})
    base = "SELECT o.*, s.name AS sname FROM orders o JOIN shops s ON s.id=o.shop_id WHERE "
    add(db.q(base + "o.status='awaiting_shop' AND COALESCE(NULLIF(o.paid_at,0),o.created_at)<? ORDER BY o.id LIMIT 20", (t - 600,)),
        "Shop has not accepted", lambda o: mins_ago(o["paid_at"] or o["created_at"]))
    add(db.q(base + "o.status='payment_review' AND o.created_at<? ORDER BY o.id LIMIT 20", (t - 900,)),
        "Payment waiting for review", lambda o: mins_ago(o["created_at"]))
    add(db.q(base + "o.status IN ('ready','preparing','awaiting_balance') AND o.rider_id=0 AND o.dispatch_at>0 AND o.dispatch_at<? "
             "ORDER BY o.id LIMIT 20", (t - 600,)),
        "No rider assigned", lambda o: mins_ago(o["dispatch_at"]))
    add(db.q(base + "o.status='preparing' AND o.promised_at>0 AND o.promised_at<? ORDER BY o.id LIMIT 20", (t - 600,)),
        "Shop is late preparing", lambda o: mins_ago(o["promised_at"]))
    add(db.q(base + "o.status='picked_up' AND o.picked_at>0 AND o.picked_at<? ORDER BY o.id LIMIT 20", (t - 3600,)),
        "Delivery taking over 1 hour", lambda o: mins_ago(o["picked_at"]))
    seen, uniq = set(), []
    for s in out:
        if s["id"] not in seen:
            seen.add(s["id"]); uniq.append(s)
    return sorted(uniq, key=lambda s: -s["mins"])


@bp.route("/api/ad/control", methods=["POST"])
@admin_only
def ad_control():
    from .util import day_bounds, eat_date
    d0, d1 = day_bounds(eat_date())
    v = lambda sql, a=(): db.val(sql, a, default=0)  # noqa
    last_hr = now() - 3600
    return jsonify(
        maintenance=bool(db.setting("maintenance")),
        errors=v("SELECT COUNT(*) FROM audit_log WHERE action='error' AND created_at>?", (now() - 86400,)),
        stuck=_stuck(),
        live={"active_orders": v("SELECT COUNT(*) FROM orders WHERE status NOT IN ('delivered','cancelled')"),
              "orders_hour": v("SELECT COUNT(*) FROM orders WHERE created_at>=?", (last_hr,)),
              "delivered_today": v("SELECT COUNT(*) FROM orders WHERE status='delivered' AND delivered_at>=? AND delivered_at<?", (d0, d1)),
              "cancelled_today": v("SELECT COUNT(*) FROM orders WHERE status='cancelled' AND cancelled_at>=? AND cancelled_at<?", (d0, d1)),
              "sales_today": v("SELECT COALESCE(SUM(total),0) FROM orders WHERE status='delivered' AND delivered_at>=? AND delivered_at<?", (d0, d1)),
              "shops_open": v("SELECT COUNT(*) FROM shops WHERE status='active' AND is_open=1"),
              "shops_total": v("SELECT COUNT(*) FROM shops WHERE status='active'"),
              "riders_online": v("SELECT COUNT(*) FROM riders WHERE status='active' AND online=1"),
              "riders_busy": v("SELECT COUNT(DISTINCT rider_id) FROM orders WHERE rider_id>0 AND status IN "
                               "('preparing','ready','awaiting_balance','picked_up')"),
              "new_users_today": v("SELECT COUNT(*) FROM users WHERE created_at>=? AND created_at<?", (d0, d1))},
        recent=[{"who": r["name"] or str(r["user_id"]), "action": r["action"], "detail": r["detail"] or "", "at": fmt_dt(r["created_at"])}
                for r in db.q("SELECT a.*, u.name FROM audit_log a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 5")])


@bp.route("/api/ad/maintenance", methods=["POST"])
@admin_only
def ad_maintenance():
    on = 1 if body().get("on") else 0
    db.set_setting("maintenance", on)
    return jsonify(code="ok", maintenance=bool(on))


# ----------------------------------------------------------------------------
# Search
# ----------------------------------------------------------------------------
@bp.route("/api/ad/search", methods=["POST"])
@admin_only
def ad_search():
    q = str(body().get("q") or "").strip()[:40].lstrip("#").replace("%", "").replace("_", "")
    if len(q) < 2:
        return jsonify(orders=[])
    like = "%" + q + "%"
    rows = db.q("SELECT o.*, s.name AS sname, u.name AS cname FROM orders o JOIN shops s ON s.id=o.shop_id "
                "LEFT JOIN users u ON u.id=o.customer_id WHERE o.code LIKE ? OR o.phone LIKE ? OR u.name LIKE ? OR s.name LIKE ? "
                "OR CAST(o.customer_id AS TEXT)=? ORDER BY o.id DESC LIMIT 30", (like, like, like, like, q))
    return jsonify(orders=[{"id": o["id"], "code": o["code"], "shop": o["sname"], "customer": o["cname"] or "", "status": o["status"],
                            "label": osvc.status_label(o["status"], "en"), "total": o["total"], "age": mins_ago(o["created_at"]),
                            "rider": bool(o["rider_id"])} for o in rows])


# ----------------------------------------------------------------------------
# Force actions on any order (reason required, always audited)
# ----------------------------------------------------------------------------
@bp.route("/api/ad/order/<int:oid>/force", methods=["POST"])
@admin_only
def ad_order_force(oid):
    d = body()
    act, reason = d.get("act"), str(d.get("reason") or "").strip()[:150]
    o = db.get("orders", oid)
    if not o:
        return jsonify(error="gone"), 404
    if len(reason) < 3:
        return jsonify(code="reason")
    if act == "status":
        to = d.get("to")
        if to not in FORCE_TARGETS or o["status"] in FINAL:
            return jsonify(code="bad")
        if to == "picked_up" and not o["rider_id"]:
            return jsonify(code="no_rider")
        extra = {}
        if to == "preparing" and not o["accepted_at"]:
            extra["accepted_at"] = now()
        if to == "ready":
            extra["ready_at"] = now()
        if to == "picked_up":
            extra["picked_at"] = now()
        if not osvc.claim(oid, tuple(x for x in osvc.ALL_STATUSES if x not in FINAL), to, **extra):
            return jsonify(code="busy")
        if to == "ready" and not o["rider_id"]:
            dispatch.start(oid)
        db.audit(g.uid, "force_status", f"#{o['code']} {o['status']}->{to}: {reason}")
        return jsonify(code="ok")
    if act == "refund":
        if is_support():
            return forbidden()
        amt = to_int(d.get("amount")) or 0
        room = osvc.paid_amount(oid) + (o["wallet_used"] or 0) - (o["refunded"] or 0)
        if amt <= 0 or amt > room:
            return jsonify(code="amount", max=max(0, room))
        db.run("UPDATE orders SET refunded=refunded+? WHERE id=?", (amt, oid))
        wallet.credit(o["customer_id"], amt, "admin_refund", ref=o["code"])
        notify.push(o["customer_id"], f"💸 <b>{amt}</b> birr was refunded to your wallet for order #{o['code']}.")
        db.audit(g.uid, "force_refund", f"#{o['code']} {amt}: {reason}")
        return jsonify(code="ok", amount=amt)
    if act == "unassign":
        if not o["rider_id"] or o["status"] not in dispatch.OPEN_STATUSES:
            return jsonify(code="bad")
        ok = dispatch.unassign(oid, o["rider_id"], reason)
        db.audit(g.uid, "force_unassign", f"#{o['code']}: {reason}")
        return jsonify(code="ok" if ok else "busy")
    if act == "note":
        db.audit(g.uid, "order_note", f"#{o['code']}: {reason}")
        return jsonify(code="ok")
    return jsonify(code="bad")


@bp.route("/api/ad/order/<int:oid>/history", methods=["POST"])
@admin_only
def ad_order_history(oid):
    o = db.get("orders", oid)
    if not o:
        return jsonify(error="gone"), 404
    like = f"%#{o['code']}%"
    audits = db.q("SELECT a.*, u.name FROM audit_log a LEFT JOIN users u ON u.id=a.user_id WHERE a.detail LIKE ? "
                  "ORDER BY a.id DESC LIMIT 30", (like,))
    ledger_rows = db.q("SELECT party, amount, kind FROM ledger WHERE order_id=? ORDER BY id", (oid,))
    stamps = [(lbl, o[k]) for lbl, k in (("Created", "created_at"), ("Paid", "paid_at"), ("Accepted", "accepted_at"), ("Ready", "ready_at"),
                                         ("Picked up", "picked_at"), ("Delivered", "delivered_at"), ("Cancelled", "cancelled_at")) if o[k]]
    return jsonify(times=[{"label": a, "at": fmt_dt(b)} for a, b in stamps],
                   admin=[{"who": r["name"] or str(r["user_id"]), "action": r["action"], "detail": r["detail"] or "", "at": fmt_dt(r["created_at"])} for r in audits],
                   ledger=[{"party": r["party"], "amount": r["amount"], "kind": r["kind"]} for r in ledger_rows])


# ----------------------------------------------------------------------------
# Payout history and statements
# ----------------------------------------------------------------------------
def _party_name(party, pid):
    row = db.get("shops", pid) if party == "shop" else db.get("riders", pid, key="user_id")
    return (row["name"] if row else None) or f"{party} {pid}"


@bp.route("/api/ad/payouts", methods=["POST"])
@admin_only
def ad_payouts():
    rows = db.q("SELECT s.*, u.name AS aname FROM settlements s LEFT JOIN users u ON u.id=s.paid_by ORDER BY s.id DESC LIMIT 60")
    return jsonify(rows=[{"id": r["id"], "party": r["party"], "name": _party_name(r["party"], r["party_id"]), "amount": r["amount"],
                          "by": r["aname"] or str(r["paid_by"]), "at": fmt_dt(r["created_at"])} for r in rows])


@bp.route("/api/ad/statement", methods=["POST"])
@admin_only
def ad_statement():
    d = body()
    party, pid = d.get("party"), to_int(d.get("id"))
    if party not in ("shop", "rider") or pid is None:
        return jsonify(code="bad")
    rows = db.q("SELECT l.*, o.code FROM ledger l LEFT JOIN orders o ON o.id=l.order_id "
                "WHERE l.party=? AND l.party_id=? AND l.settled=0 ORDER BY l.id DESC LIMIT 100", (party, pid))
    total = db.val("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE party=? AND party_id=? AND settled=0", (party, pid), default=0)
    return jsonify(name=_party_name(party, pid), total=total,
                   lines=[{"code": r["code"] or "", "kind": r["kind"], "amount": r["amount"], "at": fmt_dt(r["created_at"])} for r in rows])


# ----------------------------------------------------------------------------
# Scorecards
# ----------------------------------------------------------------------------
def _avg(x):
    return None if x is None else round(x, 1)


@bp.route("/api/ad/scorecards", methods=["POST"])
@admin_only
def ad_scorecards():
    days = min(90, max(1, to_int(body().get("days")) or 30))
    since = now() - days * 86400
    # a few grouped queries for all shops and riders at once
    shop_m = {r["shop_id"]: r for r in db.q(
        "SELECT shop_id, COUNT(*) AS n, SUM(status='delivered') AS dl, SUM(status='cancelled') AS cx, "
        "COALESCE(SUM(CASE WHEN status='delivered' THEN total END),0) AS sales, "
        "AVG(CASE WHEN accepted_at>paid_at AND paid_at>0 THEN (accepted_at-paid_at)/60.0 END) AS acc, "
        "AVG(CASE WHEN status='delivered' AND delivered_at>created_at THEN (delivered_at-created_at)/60.0 END) AS dur "
        "FROM orders WHERE created_at>=? AND status NOT IN ('awaiting_payment') GROUP BY shop_id", (since,))}
    rate = {}
    for r in db.q("SELECT kind, target_id, AVG(stars) AS a, COUNT(*) AS n FROM ratings WHERE hidden=0 AND created_at>=? GROUP BY kind, target_id", (since,)):
        rate[(r["kind"], r["target_id"])] = r
    rider_m = {r["rider_id"]: r for r in db.q(
        "SELECT rider_id, COUNT(*) AS n, AVG(CASE WHEN picked_at>0 AND delivered_at>picked_at THEN (delivered_at-picked_at)/60.0 END) AS dur, "
        "COALESCE(SUM(tip),0) AS tips FROM orders WHERE rider_id>0 AND status='delivered' AND delivered_at>=? GROUP BY rider_id", (since,))}
    drops = {r["rider_id"]: r["n"] for r in db.q(
        "SELECT rider_id, COUNT(*) AS n FROM dispatch_offers WHERE status='declined' AND created_at>=? GROUP BY rider_id", (since,))}
    nothing = {"n": 0, "a": None, "dl": 0, "cx": 0, "sales": 0, "acc": None, "dur": None, "tips": 0}
    shops = []
    for s in db.q("SELECT id, name, status FROM shops WHERE status IN ('active','suspended') ORDER BY name"):
        m, r = shop_m.get(s["id"], nothing), rate.get(("shop", s["id"]), nothing)
        n, cx = m["n"] or 0, m["cx"] or 0
        cxp = round(100 * cx / n) if n else 0
        warn = []
        if n >= 5 and cxp >= 20:
            warn.append(f"{cxp}% cancelled")
        if m["acc"] is not None and m["acc"] > 8:
            warn.append(f"slow to accept ({round(m['acc'])} min)")
        if r["n"] >= 5 and r["a"] < 3.5:
            warn.append(f"low rating {round(r['a'], 1)}")
        shops.append({"id": s["id"], "name": s["name"], "status": s["status"], "orders": n, "delivered": m["dl"] or 0, "cancel_pct": cxp,
                      "sales": m["sales"], "accept_min": _avg(m["acc"]), "total_min": _avg(m["dur"]),
                      "rating": _avg(r["a"]), "reviews": r["n"], "warn": warn})
    riders = []
    for rd in db.q("SELECT user_id, name, status, online FROM riders WHERE status IN ('active','suspended') ORDER BY name"):
        m, r = rider_m.get(rd["user_id"], nothing), rate.get(("rider", rd["user_id"]), nothing)
        warn = []
        if r["n"] >= 5 and r["a"] < 3.5:
            warn.append(f"low rating {round(r['a'], 1)}")
        if m["dur"] is not None and m["n"] >= 5 and m["dur"] > 45:
            warn.append(f"slow deliveries ({round(m['dur'])} min)")
        riders.append({"id": rd["user_id"], "name": rd["name"], "status": rd["status"], "online": bool(rd["online"]), "deliveries": m["n"] or 0,
                       "delivery_min": _avg(m["dur"]), "tips": m["tips"], "rating": _avg(r["a"]), "reviews": r["n"],
                       "declined": drops.get(rd["user_id"], 0), "warn": warn})
    shops.sort(key=lambda s: (-len(s["warn"]), -s["orders"]))
    riders.sort(key=lambda s: (-len(s["warn"]), -s["deliveries"]))
    return jsonify(days=days, shops=shops, riders=riders)
