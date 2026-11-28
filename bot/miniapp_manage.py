"""Mini App: shop-owner panel (/api/mg/*) and admin panel (/api/ad/*). Panels are English."""
import re

from flask import g, jsonify, request

from . import config, db, runtime
from .core import shop_role, shops_of
from .miniapp import _is_image, auth, bp, body, photo_url, MAX_UPLOAD
from .services import dispatch, ledger, notify, orders as osvc, payments, ratings, reports, stock
from .util import esc, fmt_dt, now, to_int, valid_hm

TAG = re.compile(r"<[^>]+>")
PREP = [10, 15, 20, 30, 45, 60]
REJECT = ["Item sold out", "Too busy right now", "Closing soon", "Cannot make this order"]
ACTIVE = ("awaiting_shop", "preparing", "awaiting_balance", "ready", "picked_up")


def forbidden():
    return jsonify(error="forbidden"), 403


def plain(text):
    return TAG.sub("", text or "").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def is_admin():
    return bool(g.user.get("is_admin"))


def is_support():
    """Support admins can handle orders, tickets and payments but cannot touch money settings."""
    return bool(g.user.get("is_admin")) and g.user.get("admin_role") == "support"


import re as _re  # noqa: E402
_SUPPORT_DENY = _re.compile(r"/(settle|settings|autopay|promo|promos|admin|admins|invite|data|backups|commission|wallet|maintenance|delete|remove|doc|application|applications|"
                            r"profit|refund|msg|msgs|payouts|statement|broadcast/send)(/|$)")


def shop_or_none(sid):
    """The shop if the caller may manage it (owner/staff/admin)."""
    s = db.get("shops", int(sid))
    if not s or not (shop_role(g.uid, s["id"]) or is_admin()):
        return None
    return s


def mins_ago(ts):
    return max(0, (now() - (ts or now())) // 60)


# ----------------------------------------------------------------------------
# Who am I
# ----------------------------------------------------------------------------
@bp.route("/api/mg/me", methods=["POST"])
@auth
def mg_me():
    r = db.get("riders", g.uid, key="user_id")
    rider = bool(r and r["status"] in ("active", "suspended"))
    shops = [{"id": s["id"], "name": s["name"], "role": s["role"], "status": s["status"]} for s in shops_of(g.uid)]
    return jsonify(shops=shops, admin=is_admin(), support=is_support(), rider=rider)


# ----------------------------------------------------------------------------
# Shop: overview + orders
# ----------------------------------------------------------------------------
def order_card(o):
    cust = db.rget("users", o["customer_id"]) or {}
    items = db.items_of(o["id"])
    rider = db.rget("riders", o["rider_id"], key="user_id") if o["rider_id"] else None
    return {"id": o["id"], "code": o["code"], "status": o["status"], "label": osvc.status_label(o["status"], "en"),
            "subtotal": o["subtotal"], "share": o["subtotal"] - o["commission_amt"], "customer": cust.get("name", ""),
            "km": round(o["distance_km"] or 0, 1), "note": o["note"] or "", "age": mins_ago(o["created_at"]),
            "scheduled": fmt_dt(o["scheduled_for"]) if o["scheduled_for"] else "", "balance_due": o["balance_due"],
            "rider": rider["name"] if rider else "", "prep": o["prep_minutes"] if o["status"] == "preparing" else 0,
            "items": [{"name": i["name"], "qty": i["qty"], "variant": i["variant_name"] or "", "note": i["note"] or ""} for i in items]}


@bp.route("/api/mg/shop/<int:sid>", methods=["POST"])
@auth
def mg_shop(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    from .util import day_bounds, eat_date
    d0, d1 = day_bounds(eat_date())
    done = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal-commission_amt),0) AS earn FROM orders "
                  "WHERE shop_id=? AND status='delivered' AND delivered_at>=? AND delivered_at<?", (sid, d0, d1))
    ok, reason = stock.shop_state(s)
    ords = db.q("SELECT * FROM orders WHERE shop_id=? AND status IN (%s) ORDER BY id" % ",".join("?" * len(ACTIVE)), (sid,) + ACTIVE)
    return jsonify(shop={"id": s["id"], "name": s["name"], "status": s["status"], "is_open": bool(s["is_open"]), "accepting": ok,
                         "reason": stock.SHOP_REASON_EN.get(reason, reason) if not ok else "", "busy_extra": s["busy_extra_min"],
                         "paused": s["busy_until"] > now(), "photo": photo_url(s["logo_file_id"]),
                         "hours": f"{s['open_time']}–{s['close_time']}", "owner": shop_role(g.uid, sid) == "owner" or is_admin()},
                   today={"delivered": done["n"], "earned": done["earn"], "orders": stock.orders_today(sid)},
                   owed=ledger.owed("shop", sid), orders=(db.prefetch_items([o["id"] for o in ords]), [order_card(o) for o in ords])[1], prep=PREP, reject=REJECT)


@bp.route("/api/mg/order/<int:oid>/act", methods=["POST"])
@auth
def mg_order_act(oid):
    o = db.get("orders", oid)
    if not o or not shop_or_none(o["shop_id"]):
        return forbidden()
    d = body()
    act = d.get("action")
    if act == "accept":
        m = to_int(d.get("minutes"))
        ok = bool(m and 5 <= m <= 180 and osvc.shop_accept(oid, m, g.uid))
    elif act == "reject":
        i = to_int(d.get("reason"))
        ok = i is not None and 0 <= i < len(REJECT) and bool(osvc.shop_reject(oid, REJECT[i], g.uid))
    elif act == "ready":
        ok = bool(osvc.shop_ready(oid, g.uid))
    else:
        return jsonify(code="bad")
    return jsonify(code="ok" if ok else "handled", order=order_card(db.get("orders", oid)))


@bp.route("/api/mg/shop/<int:sid>/toggle", methods=["POST"])
@auth
def mg_toggle(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    db.update("shops", "id", sid, is_open=0 if s["is_open"] else 1)
    return jsonify(code="ok")


@bp.route("/api/mg/shop/<int:sid>/busy", methods=["POST"])
@auth
def mg_busy(sid):
    if not shop_or_none(sid):
        return forbidden()
    d = body()
    if "extra" in d:
        db.update("shops", "id", sid, busy_extra_min=max(0, min(120, to_int(d["extra"]) or 0)))
    if "pause" in d:
        n = max(0, min(480, to_int(d["pause"]) or 0))
        db.update("shops", "id", sid, busy_until=now() + n * 60 if n else 0)
    return jsonify(code="ok")


@bp.route("/api/mg/shop/<int:sid>/report", methods=["POST"])
@auth
def mg_report(sid):
    if not shop_or_none(sid):
        return forbidden()
    days = to_int(body().get("days")) or 1
    return jsonify(text=plain(reports.shop_report(sid, days if days in (1, 7, 30) else 1)))


# ----------------------------------------------------------------------------
# Shop: menu
# ----------------------------------------------------------------------------
def item_row(i):
    ok, reason = stock.item_state(i)
    rem = stock.remaining(i)
    return {"id": i["id"], "name": i["name"], "desc": i["description"] or "", "price": i["price"], "old_price": i["old_price"],
            "photo": photo_url(i["photo_file_id"]), "available": bool(i["is_available"]), "fasting": bool(i["is_fasting"]),
            "sellable": ok, "reason": reason, "mode": i["stock_mode"], "qty": i["stock_qty"], "daily": i["daily_limit"],
            "left": rem, "lead_hours": i["lead_hours"], "deposit_pct": i["deposit_pct"], "section_id": i["section_id"]}


@bp.route("/api/mg/shop/<int:sid>/menu", methods=["POST"])
@auth
def mg_menu(sid):
    if not shop_or_none(sid):
        return forbidden()
    secs = db.q("SELECT id, name FROM menu_sections WHERE shop_id=? ORDER BY sort, id", (sid,))
    items = db.q("SELECT * FROM items WHERE shop_id=? AND deleted=0 ORDER BY id", (sid,))
    return jsonify(sections=secs, items=[item_row(i) for i in items])


def item_or_none(iid):
    i = db.get("items", int(iid))
    return i if i and not i["deleted"] and shop_or_none(i["shop_id"]) else None


@bp.route("/api/mg/item/<int:iid>/update", methods=["POST"])
@auth
def mg_item_update(iid):
    i = item_or_none(iid)
    if not i:
        return forbidden()
    d = body()
    upd = {}
    if "name" in d and str(d["name"]).strip():
        upd["name"] = str(d["name"]).strip()[:120]
    if "desc" in d:
        upd["description"] = str(d["desc"]).strip()[:300]
    for k, col, hi in (("price", "price", 10_000_000), ("old_price", "old_price", 10_000_000), ("lead_hours", "lead_hours", 720),
                       ("deposit_pct", "deposit_pct", 100)):
        if k in d:
            n = to_int(d[k])
            if n is None or n < 0 or n > hi:
                return jsonify(code="bad", field=k)
            upd[col] = n
    if upd.get("price") == 0:
        return jsonify(code="bad", field="price")
    for k in ("available", "fasting"):
        if k in d:
            upd["is_" + k] = 1 if d[k] else 0
    if "mode" in d:
        if d["mode"] not in ("none", "count", "daily"):
            return jsonify(code="bad", field="mode")
        upd["stock_mode"] = d["mode"]
    if "stock" in d:
        n = to_int(d["stock"])
        if n is None or n < 0:
            return jsonify(code="bad", field="stock")
        mode = upd.get("stock_mode", i["stock_mode"])
        upd["daily_limit" if mode == "daily" else "stock_qty"] = n
    if upd:
        db.update("items", "id", iid, **upd)
    return jsonify(code="ok", item=item_row(db.get("items", iid)))


@bp.route("/api/mg/shop/<int:sid>/item/new", methods=["POST"])
@auth
def mg_item_new(sid):
    if not shop_or_none(sid):
        return forbidden()
    d = body()
    name, price = str(d.get("name") or "").strip()[:120], to_int(d.get("price"))
    if not name or not price or price <= 0:
        return jsonify(code="bad")
    sec = to_int(d.get("section_id")) or 0
    if sec and not db.one("SELECT 1 AS x FROM menu_sections WHERE id=? AND shop_id=?", (sec, sid)):
        sec = 0
    iid = db.insert("items", shop_id=sid, section_id=sec, name=name, description=str(d.get("desc") or "")[:300],
                    price=price, created_at=now())
    return jsonify(code="ok", item=item_row(db.get("items", iid)))


@bp.route("/api/mg/item/<int:iid>/delete", methods=["POST"])
@auth
def mg_item_delete(iid):
    i = item_or_none(iid)
    if not i:
        return forbidden()
    db.update("items", "id", iid, deleted=1)
    db.run("DELETE FROM cart_items WHERE item_id=?", (iid,))
    return jsonify(code="ok")


# ---- copy an item / bulk add from pasted text ---------------------------------
@bp.route("/api/mg/item/<int:iid>/copy", methods=["POST"])
@auth
def mg_item_copy(iid):
    i = item_or_none(iid)
    if not i:
        return forbidden()
    if db.val("SELECT COUNT(*) FROM items WHERE shop_id=? AND deleted=0", (i["shop_id"],), default=0) >= MAX_ITEMS:
        return jsonify(code="limit")
    name = (str(body().get("name") or "").strip() or f"{i['name']} (copy)")[:120]
    with db.tx() as t:
        cur = t.execute(
            "INSERT INTO items(shop_id, section_id, name, description, price, photo_file_id, is_available, is_fasting, old_price, lead_hours, "
            "deposit_pct, low_stock, created_at) VALUES(?,?,?,?,?,?,1,?,?,?,?,?,?)",
            (i["shop_id"], i["section_id"], name, i["description"], i["price"], i["photo_file_id"], i["is_fasting"], i["old_price"],
             i["lead_hours"], i["deposit_pct"], i["low_stock"], now()))
        new = cur.lastrowid
        t.execute("INSERT INTO item_variants(item_id, name, price_delta) SELECT ?, name, price_delta FROM item_variants WHERE item_id=? AND deleted=0",
                  (new, iid))
    return jsonify(code="ok", item=item_row(db.get("items", new)))


_CUR = re.compile(r"(?i)\b(birr|etb|br)\b\.?|ብር|/-")
_PRICE = re.compile(r"(\d[\d,]*(?:\.\d+)?)")
MAX_ITEMS = 500
MAX_BULK = 200


def parse_menu_text(text, existing):
    """Turns pasted lines ('Burger 250', 'Tea - 20 birr', 'Drinks:') into rows. Returns (rows, errors)."""
    rows, errs, seen, section = [], [], {n.lower() for n in existing}, ""
    for n, line in enumerate(str(text or "").splitlines()[:MAX_BULK + 50], 1):
        raw = line.strip()
        if not raw:
            continue
        clean = _CUR.sub(" ", raw)
        nums = _PRICE.findall(clean)
        if not nums:
            if raw.endswith(":") and len(raw) <= 41:
                section = raw[:-1].strip()[:40]
                continue
            errs.append({"line": n, "text": raw[:60], "why": "no price"})
            continue
        last = nums[-1]
        pos = clean.rfind(last)
        name = (clean[:pos] + " " + clean[pos + len(last):]).strip(" \t-–—:=,|.•*")
        name = re.sub(r"\s+", " ", re.sub(r"^\d+[.)]\s+", "", name)).strip(" \t-–—:=,|.•*")[:120]
        try:
            price = int(round(float(last.replace(",", ""))))
        except ValueError:
            price = 0
        if not name:
            errs.append({"line": n, "text": raw[:60], "why": "no name"})
        elif not 0 < price <= 10_000_000:
            errs.append({"line": n, "text": raw[:60], "why": "bad price"})
        elif name.lower() in seen:
            errs.append({"line": n, "text": raw[:60], "why": "already on the menu"})
        elif len(rows) >= MAX_BULK:
            errs.append({"line": n, "text": raw[:60], "why": f"over {MAX_BULK} per paste"})
        else:
            seen.add(name.lower())
            rows.append({"name": name, "price": price, "section": section})
    return rows, errs


@bp.route("/api/mg/shop/<int:sid>/items/bulk", methods=["POST"])
@auth
def mg_items_bulk(sid):
    if not shop_or_none(sid):
        return forbidden()
    d = body()
    sec_id = to_int(d.get("section_id")) or 0
    if sec_id and not db.one("SELECT 1 AS x FROM menu_sections WHERE id=? AND shop_id=?", (sec_id, sid)):
        sec_id = 0
    names = [r["name"] for r in db.q("SELECT name FROM items WHERE shop_id=? AND deleted=0", (sid,))]
    rows, errs = parse_menu_text(d.get("text"), names)
    if not d.get("commit"):
        return jsonify(code="ok", rows=rows, errors=errs)
    if not rows:
        return jsonify(code="bad", errors=errs)
    if len(names) + len(rows) > MAX_ITEMS:
        return jsonify(code="limit")
    with db.tx() as t:
        secs = {r["name"].lower(): r["id"] for r in t.execute("SELECT id, name FROM menu_sections WHERE shop_id=?", (sid,)).fetchall()}
        nxt = t.execute("SELECT COALESCE(MAX(sort),0)+1 AS n FROM menu_sections WHERE shop_id=?", (sid,)).fetchone()["n"]
        for r in rows:
            sec = sec_id
            if r["section"]:
                key = r["section"].lower()
                if key not in secs:
                    secs[key] = t.execute("INSERT INTO menu_sections(shop_id, name, sort) VALUES(?,?,?)", (sid, r["section"], nxt)).lastrowid
                    nxt += 1
                sec = secs[key]
            t.execute("INSERT INTO items(shop_id, section_id, name, description, price, created_at) VALUES(?,?,?,?,?,?)",
                      (sid, sec, r["name"], "", r["price"], now()))
    return jsonify(code="ok", added=len(rows), errors=errs)


def upload_to_telegram(data, caption):
    """Store an image on Telegram (sent to the uploader's own chat) and return its file_id."""
    if not data or len(data) > MAX_UPLOAD or not _is_image(data):
        return None
    try:
        return runtime.get_tg().upload_photo(g.uid, data, caption=caption)[0]
    except Exception:  # noqa
        return None


@bp.route("/api/mg/item/<int:iid>/photo", methods=["POST"])
@auth
def mg_item_photo(iid):
    i = item_or_none(iid)
    if not i:
        return forbidden()
    f = request.files.get("file")
    fid = upload_to_telegram(f.read(MAX_UPLOAD + 1) if f else b"", "🖼 " + i["name"])
    if not fid:
        return jsonify(code="bad_file")
    db.update("items", "id", iid, photo_file_id=fid)
    return jsonify(code="ok", item=item_row(db.get("items", iid)))


@bp.route("/api/mg/shop/<int:sid>/logo", methods=["POST"])
@auth
def mg_logo(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    f = request.files.get("file")
    fid = upload_to_telegram(f.read(MAX_UPLOAD + 1) if f else b"", "🖼 " + s["name"])
    if not fid:
        return jsonify(code="bad_file")
    db.update("shops", "id", sid, logo_file_id=fid)
    return jsonify(code="ok")


@bp.route("/api/mg/shop/<int:sid>/section", methods=["POST"])
@auth
def mg_section(sid):
    if not shop_or_none(sid):
        return forbidden()
    name = str(body().get("name") or "").strip()[:40]
    if not name:
        return jsonify(code="bad")
    db.insert("menu_sections", shop_id=sid, name=name, sort=(db.val("SELECT COALESCE(MAX(sort),0)+1 FROM menu_sections WHERE shop_id=?", (sid,), default=1)))
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Shop: settings
# ----------------------------------------------------------------------------
@bp.route("/api/mg/shop/<int:sid>/settings", methods=["POST"])
@auth
def mg_settings_get(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    return jsonify(settings={"name": s["name"], "description": s["description"] or "", "phone": s["phone"] or "",
                             "open_time": s["open_time"], "close_time": s["close_time"], "min_order": s["min_order"],
                             "daily_limit": s["daily_limit"], "payout_info": s["payout_info"] or "",
                             "deposit": bool(s["deposit_enabled"]), "sched": bool(s["scheduling_enabled"]),
                             "location": s["lat"] is not None})


@bp.route("/api/mg/shop/<int:sid>/settings/save", methods=["POST"])
@auth
def mg_settings_save(sid):
    if not shop_or_none(sid):
        return forbidden()
    d = body()
    upd = {}
    for k in ("name", "description", "phone", "payout_info"):
        if k in d:
            v = str(d[k]).strip()[:200]
            if k == "name" and not v:
                return jsonify(code="bad", field=k)
            upd[k] = v
    for k in ("min_order", "daily_limit"):
        if k in d:
            n = to_int(d[k])
            if n is None or n < 0:
                return jsonify(code="bad", field=k)
            upd[k] = n
    if "open_time" in d or "close_time" in d:
        a, b = str(d.get("open_time", "")), str(d.get("close_time", ""))
        if not (valid_hm(a) and valid_hm(b)):
            return jsonify(code="bad", field="hours")
        upd["open_time"], upd["close_time"] = a, b
    if "deposit" in d:
        upd["deposit_enabled"] = 1 if d["deposit"] else 0
    if "sched" in d:
        upd["scheduling_enabled"] = 1 if d["sched"] else 0
    if "lat" in d and "lng" in d:
        try:
            upd["lat"], upd["lng"] = float(d["lat"]), float(d["lng"])
        except (TypeError, ValueError):
            return jsonify(code="bad", field="location")
    if upd:
        db.update("shops", "id", sid, **upd)
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin
# ----------------------------------------------------------------------------
def admin_only(fn):
    from functools import wraps

    @wraps(fn)
    @auth
    def w(*a, **kw):
        if not is_admin():
            return forbidden()
        if is_support() and _SUPPORT_DENY.search(request.path):
            return forbidden()
        return fn(*a, **kw)
    return w


@bp.route("/api/ad/dashboard", methods=["POST"])
@admin_only
def ad_dashboard():
    from .util import day_bounds, eat_date
    d0, d1 = day_bounds(eat_date())
    today = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal+delivery_fee-discount),0) AS gmv, COALESCE(SUM(commission_amt),0) AS comm "
                   "FROM orders WHERE status='delivered' AND delivered_at>=? AND delivered_at<?", (d0, d1))
    stages = db.q("SELECT status, COUNT(*) AS n FROM orders WHERE status IN ('awaiting_payment','payment_review','awaiting_shop',"
                  "'preparing','awaiting_balance','ready','picked_up') GROUP BY status")
    v = lambda sql: db.val(sql, default=0)  # noqa
    return jsonify(today={"delivered": today["n"], "sales": today["gmv"], "commission": today["comm"]},
                   stages={r["status"]: r["n"] for r in stages},
                   riders={"online": v("SELECT COUNT(*) FROM riders WHERE status='active' AND online=1"),
                           "total": v("SELECT COUNT(*) FROM riders WHERE status='active'")},
                   todo={"payments": payments.pending_count(), "shops": v("SELECT COUNT(*) FROM shops WHERE status='pending'"),
                         "riders": v("SELECT COUNT(*) FROM riders WHERE status='pending'"),
                         "tickets": v("SELECT COUNT(*) FROM tickets WHERE status='open'"),
                         "flags": v("SELECT COUNT(*) FROM flags WHERE resolved=0")})


@bp.route("/api/ad/payments", methods=["POST"])
@admin_only
def ad_payments():
    rows = db.q("SELECT p.*, o.code, u.name AS cname, s.name AS sname FROM payments p JOIN orders o ON o.id=p.order_id "
                "LEFT JOIN users u ON u.id=p.user_id LEFT JOIN shops s ON s.id=o.shop_id WHERE p.status='pending' ORDER BY p.id LIMIT 30")
    return jsonify(payments=[{"id": p["id"], "code": p["code"], "amount": p["amount"], "kind": p["kind"], "customer": p["cname"] or "",
                              "shop": p["sname"] or "", "photo": photo_url(p["file_id"]), "age": mins_ago(p["created_at"]),
                              "ref": p["txn_ref"] or "", "note": p["note"] or ""} for p in rows],
                   reasons=payments.REJECT_REASONS)


@bp.route("/api/ad/payment/<int:pid>/<act>", methods=["POST"])
@admin_only
def ad_payment_act(pid, act):
    if act == "approve":
        res = payments.approve(pid, g.uid)
    elif act == "reject":
        i = to_int(body().get("reason")) or 0
        res = payments.reject(pid, g.uid, payments.REJECT_REASONS[i if 0 <= i < len(payments.REJECT_REASONS) else 0])
    else:
        return jsonify(code="bad")
    return jsonify(code=res)


@bp.route("/api/ad/orders", methods=["POST"])
@admin_only
def ad_orders():
    scope = body().get("scope")
    if scope == "recent":
        rows = db.q("SELECT o.*, s.name AS sname FROM orders o JOIN shops s ON s.id=o.shop_id ORDER BY o.id DESC LIMIT 40")
    else:
        rows = db.q("SELECT o.*, s.name AS sname FROM orders o JOIN shops s ON s.id=o.shop_id WHERE o.status NOT IN "
                    "('delivered','cancelled') ORDER BY o.id DESC LIMIT 60")
    return jsonify(orders=[{"id": o["id"], "code": o["code"], "shop": o["sname"], "status": o["status"], "label": osvc.status_label(o["status"], "en"),
                            "total": o["total"], "age": mins_ago(o["created_at"]), "rider": bool(o["rider_id"])} for o in rows])


@bp.route("/api/ad/order/<int:oid>", methods=["POST"])
@admin_only
def ad_order(oid):
    o = db.get("orders", oid)
    if not o:
        return jsonify(error="gone"), 404
    cust = db.get("users", o["customer_id"]) or {}
    shop = db.get("shops", o["shop_id"]) or {}
    rider = db.get("riders", o["rider_id"], key="user_id") if o["rider_id"] else None
    riders = db.q("SELECT user_id, name, online FROM riders WHERE status='active' ORDER BY online DESC, name") \
        if o["status"] not in ("delivered", "cancelled") else []
    card = order_card(o)
    card.update(shop=shop.get("name", ""), customer_id=cust.get("id"), phone=o["phone"] or "", delivery=o["delivery_fee"],
                discount=o["discount"], tip=o["tip"], total=o["total"], paid=osvc.paid_amount(oid), created=fmt_dt(o["created_at"]),
                cancel_reason=o["cancel_reason"] or "", rider_phone=(rider or {}).get("phone", ""),
                can_cancel=o["status"] not in ("delivered", "cancelled"))
    return jsonify(order=card, riders=[{"id": r["user_id"], "name": r["name"], "online": bool(r["online"]),
                                        "active": dispatch.active_count(r["user_id"])} for r in riders])


@bp.route("/api/ad/order/<int:oid>/<act>", methods=["POST"])
@admin_only
def ad_order_act(oid, act):
    o = db.get("orders", oid)
    if not o:
        return jsonify(error="gone"), 404
    if act == "assign":
        ok = dispatch.assign_manual(oid, to_int(body().get("rider")) or 0, g.uid)
    elif act == "cancel":
        ok = o["status"] not in ("delivered", "cancelled")
        if ok:
            osvc.cancel(oid, "Cancelled by admin", by="admin")
            db.audit(g.uid, "cancel_order", oid)
    else:
        return jsonify(code="bad")
    return jsonify(code="ok" if ok else "failed")


@bp.route("/api/ad/shops", methods=["POST"])
@admin_only
def ad_shops():
    rows = db.q("SELECT * FROM shops WHERE status<>'removed' ORDER BY (status='pending') DESC, (waitlisted_at>0) ASC, id DESC LIMIT 100")
    default_cm = db.setting("default_commission_pct")
    return jsonify(shops=[{"id": s["id"], "name": s["name"], "status": s["status"], "phone": s["phone"] or "", "featured": bool(s["featured"]),
                           "commission": s["commission_pct"] if s["commission_pct"] is not None else default_cm,
                           "owed": ledger.owed("shop", s["id"]), "rating": round(ratings.shop_avg(s), 1), "photo": photo_url(s["logo_file_id"]),
                           "is_day": db.setting("featured_shop_id") == s["id"],
                           "waiting": s["status"] == "pending" and bool(s["waitlisted_at"]), "info_req": bool(s["info_req"])} for s in rows])


@bp.route("/api/ad/shop/<int:sid>/<act>", methods=["POST"])
@admin_only
def ad_shop_act(sid, act):
    s = db.get("shops", sid)
    if not s:
        return jsonify(error="gone"), 404
    if act == "approve":
        db.update("shops", "id", sid, status="active", waitlisted_at=0, info_req="")
        if s["owner_id"]:
            notify.push(s["owner_id"], f"🎉 Your shop <b>{esc(s['name'])}</b> is approved! Open the app to add your menu.")
    elif act == "reject":
        db.update("shops", "id", sid, status="rejected")
        if s["owner_id"]:
            notify.push(s["owner_id"], f"😔 Your shop application for <b>{esc(s['name'])}</b> was not approved. Contact support for details.")
    elif act == "suspend":
        db.update("shops", "id", sid, status="suspended")
    elif act == "feature":
        db.update("shops", "id", sid, featured=0 if s["featured"] else 1)
    elif act == "day":
        db.set_setting("featured_shop_id", sid)
    elif act == "commission":
        try:
            pct = float(body().get("pct"))
        except (TypeError, ValueError):
            return jsonify(code="bad")
        if not 0 <= pct <= 50:
            return jsonify(code="bad")
        db.update("shops", "id", sid, commission_pct=pct)
    else:
        return jsonify(code="bad")
    db.audit(g.uid, "shop_" + act, sid)
    return jsonify(code="ok")


@bp.route("/api/ad/riders", methods=["POST"])
@admin_only
def ad_riders():
    rows = db.q("SELECT * FROM riders ORDER BY (status='pending') DESC, (waitlisted_at>0) ASC, online DESC, name LIMIT 100")
    act = {r["rider_id"]: r["n"] for r in db.q("SELECT rider_id, COUNT(*) AS n FROM orders WHERE rider_id>0 AND status IN "
                                              "('preparing','ready','awaiting_balance','picked_up') GROUP BY rider_id")}
    owed = {r["party_id"]: r["t"] for r in db.q("SELECT party_id, SUM(amount) AS t FROM ledger WHERE party='rider' AND settled=0 GROUP BY party_id")}
    return jsonify(riders=[{"id": r["user_id"], "name": r["name"], "phone": r["phone"] or "", "vehicle": r["vehicle"] or "",
                            "status": r["status"], "online": bool(r["online"]), "active": act.get(r["user_id"], 0),
                            "owed": owed.get(r["user_id"], 0),
                            "waiting": r["status"] == "pending" and bool(r["waitlisted_at"]), "info_req": bool(r["info_req"])} for r in rows])


@bp.route("/api/ad/rider/<int:uid>/<act>", methods=["POST"])
@admin_only
def ad_rider_act(uid, act):
    if not db.get("riders", uid, key="user_id"):
        return jsonify(error="gone"), 404
    if act == "approve":
        db.update("riders", "user_id", uid, status="active", waitlisted_at=0, info_req="")
        notify.push(uid, "🎉 You are approved as a rider! Open the bot and go online.")
    elif act == "reject":
        db.update("riders", "user_id", uid, status="rejected")
        notify.push(uid, "😔 Your rider application was not approved.")
    elif act == "suspend":
        db.update("riders", "user_id", uid, status="suspended", online=0)
    else:
        return jsonify(code="bad")
    db.audit(g.uid, "rider_" + act, uid)
    return jsonify(code="ok")


@bp.route("/api/ad/settle", methods=["POST"])
@admin_only
def ad_settle():
    return jsonify(rows=[{"party": r["party"], "id": r["party_id"], "name": r["name"], "amount": r["amount"]} for r in ledger.unsettled()])


@bp.route("/api/ad/settle/pay", methods=["POST"])
@admin_only
def ad_settle_pay():
    d = body()
    party, pid = d.get("party"), to_int(d.get("id"))
    if party not in ("shop", "rider") or pid is None:
        return jsonify(code="bad")
    amt = ledger.settle(party, pid, g.uid)
    if party == "shop":
        notify.shop(pid, f"💸 Settlement of <b>{amt}</b> birr has been paid to you.", owner_only=True)
    else:
        notify.push(pid, f"💸 Your payout of <b>{amt}</b> birr has been paid.")
    return jsonify(code="ok", amount=amt)


@bp.route("/api/ad/settings", methods=["POST"])
@admin_only
def ad_settings():
    return jsonify(settings=[{"key": k, "type": v[1], "desc": v[2], "value": db.setting(k)} for k, v in db.SETTINGS.items()])


@bp.route("/api/ad/settings/save", methods=["POST"])
@admin_only
def ad_settings_save():
    d = body()
    key = d.get("key")
    if key not in db.SETTINGS:
        return jsonify(code="bad")
    typ = db.SETTINGS[key][1]
    val = d.get("value")
    try:
        val = int(float(val)) if typ == "int" else float(val) if typ == "float" else str(val)
    except (TypeError, ValueError):
        return jsonify(code="bad")
    db.set_setting(key, val)
    db.audit(g.uid, "setting", f"{key}={val}")
    return jsonify(code="ok")
