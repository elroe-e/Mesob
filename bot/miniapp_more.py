"""Mini App parity with the bot's buttons: customer problem/map/reminder, admin tools, shop staff."""
import logging

from flask import g, jsonify, request

from . import config, db, runtime
from .kb import btn, kb
from .miniapp import MAX_UPLOAD, _is_image, auth, bp, body, photo_url
from .miniapp_manage import admin_only, forbidden, shop_or_none
from .services import backup, ledger, notify, promos, reports, tracking, wallet
from .util import esc, fmt_dt, gen_code, now, to_int

log = logging.getLogger("bot.miniapp_more")
PROBLEM_KINDS = ("late", "wrong", "quality", "rider", "other")


# ----------------------------------------------------------------------------
# Customer
# ----------------------------------------------------------------------------
def _mine(oid):
    o = db.get("orders", oid)
    return o if o and o["customer_id"] == g.uid else None


@bp.route("/api/order/<int:oid>/problem", methods=["POST"])
@auth
def api_problem(oid):
    o = _mine(oid)
    if not o or o["status"] == "awaiting_payment":
        return jsonify(error="gone"), 404
    d = request.form if request.files or request.form else body()
    kind = str(d.get("kind") or "other")
    kind = kind if kind in PROBLEM_KINDS else "other"
    text = str(d.get("text") or "").strip()[:1000]
    f = request.files.get("file")
    data = f.read(MAX_UPLOAD + 1) if f else b""
    if not text and not data:
        return jsonify(code="empty")
    if db.val("SELECT COUNT(*) FROM tickets WHERE user_id=? AND order_id=? AND created_at>?", (g.uid, oid, now() - 86400), default=0) >= 3:
        return jsonify(code="limit")
    file_id = ""
    if data:
        if len(data) > MAX_UPLOAD or not _is_image(data):
            return jsonify(code="bad_file")
        try:
            file_id, _u = runtime.get_tg().upload_photo(g.uid, data, caption="📨 Problem report")
        except Exception as e:  # noqa
            log.warning("problem photo failed: %s", e)
            return jsonify(code="upload_failed")
    tid = db.insert("tickets", user_id=g.uid, order_id=oid, kind=kind, text=text, photo_file_id=file_id, created_at=now())
    cap = (f"🎫 <b>Ticket #{tid}</b> · order #{o['code']} · {kind}\n👤 {esc(g.user['name'])} (id {g.uid})\n{esc(text)}")
    markup = kb([btn("🛠 Open ticket", f"ad:tk:{tid}")])
    if file_id:
        notify.admin_photo(file_id, cap, markup)
    else:
        notify.admins(cap, markup)
    return jsonify(code="ok", id=tid)


@bp.route("/api/order/<int:oid>/where", methods=["POST"])
@auth
def api_where(oid):
    o = _mine(oid)
    if not o or o["status"] not in ("picked_up", "ready", "preparing"):
        return jsonify(found=False)
    r = db.get("riders", o["rider_id"], key="user_id") if o["rider_id"] else None
    pos = tracking.where_is(oid)
    if not pos:
        return jsonify(found=False)
    return jsonify(found=True, lat=pos[0], lng=pos[1], age=max(0, now() - (r["loc_at"] or now())),
                   drop={"lat": o["lat"], "lng": o["lng"]} if o["lat"] is not None else None)


@bp.route("/api/order/<int:oid>/remind", methods=["POST"])
@auth
def api_remind(oid):
    o = _mine(oid)
    if not o or o["status"] != "delivered":
        return jsonify(error="gone"), 404
    if not db.one("SELECT 1 AS x FROM reminders WHERE order_id=? AND user_id=?", (oid, g.uid)):
        from .util import eat_dt
        d = eat_dt(o["delivered_at"] or now())
        db.insert("reminders", user_id=g.uid, shop_id=o["shop_id"], order_id=oid, remind_on=f"{d.month:02d}-{d.day:02d}")
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin: customers
# ----------------------------------------------------------------------------
def _user_card(u):
    n = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=? AND status='delivered'", (u["id"],), default=0)
    spent = db.val("SELECT COALESCE(SUM(total),0) FROM orders WHERE customer_id=? AND status='delivered'", (u["id"],), default=0)
    recent = db.q("SELECT code, status, total, created_at FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 5", (u["id"],))
    return {"id": u["id"], "name": u["name"] or "", "username": u["username"] or "", "phone": u["phone"] or "", "lang": u["lang"] or "",
            "wallet": u["wallet"], "points": u["points"], "cancels": u["cancels"], "blocked": bool(u["blocked"]), "admin": bool(u["is_admin"]),
            "delivered": n, "spent": spent,
            "flags": db.val("SELECT COUNT(*) FROM flags WHERE user_id=? AND resolved=0", (u["id"],), default=0),
            "recent": [{"code": r["code"], "status": r["status"], "total": r["total"], "at": fmt_dt(r["created_at"])} for r in recent]}


@bp.route("/api/ad/users", methods=["POST"])
@admin_only
def ad_users():
    q = str(body().get("q") or "").strip().lstrip("@")[:60]
    if not q:
        rows = db.q("SELECT * FROM users ORDER BY last_active DESC LIMIT 12")
    else:
        like = f"%{q}%"
        rows = db.q("SELECT * FROM users WHERE CAST(id AS TEXT)=? OR name LIKE ? OR username LIKE ? OR phone LIKE ? LIMIT 12",
                    (q, like, like, like))
    return jsonify(users=[{"id": u["id"], "name": u["name"] or "", "phone": u["phone"] or "", "blocked": bool(u["blocked"])} for u in rows],
                   total=db.val("SELECT COUNT(*) FROM users", default=0))


@bp.route("/api/ad/user/<int:uid>", methods=["POST"])
@admin_only
def ad_user(uid):
    u = db.get("users", uid)
    return jsonify(user=_user_card(u)) if u else (jsonify(error="gone"), 404)


@bp.route("/api/ad/user/<int:uid>/<act>", methods=["POST"])
@admin_only
def ad_user_act(uid, act):
    u = db.get("users", uid)
    if not u:
        return jsonify(error="gone"), 404
    d = body()
    if act == "block":
        if u["is_admin"]:
            return jsonify(code="admin")
        db.update("users", "id", uid, blocked=0 if u["blocked"] else 1)
        db.audit(g.uid, "block_toggle", uid)
    elif act == "wallet":
        n = to_int(d.get("amount"))
        if n is None or n == 0 or abs(n) > 100000:
            return jsonify(code="bad")
        if n > 0:
            wallet.credit(uid, n, "admin_credit", ref=str(d.get("reason") or "")[:100])
            ledger.add("platform", 0, 0, -n, "credit_issued")
        elif not wallet.debit(uid, -n, "admin_debit"):
            return jsonify(code="low")
        db.audit(g.uid, "wallet_adjust", f"{uid} {n}")
        notify.push(uid, f"💰 Your wallet was adjusted by {n:+d} birr.")
    elif act == "dm":
        text = str(d.get("text") or "").strip()[:1000]
        if not text:
            return jsonify(code="empty")
        notify.push(uid, f"✉️ <b>Support</b>\n{esc(text)}")
        db.audit(g.uid, "dm", uid)
    else:
        return jsonify(code="bad")
    return jsonify(code="ok", user=_user_card(db.get("users", uid)))


# ----------------------------------------------------------------------------
# Admin: money, flags, data
# ----------------------------------------------------------------------------
@bp.route("/api/ad/profit", methods=["POST"])
@admin_only
def ad_profit():
    days = to_int(body().get("days")) or 7
    return jsonify(text=reports.profit(days if days in (1, 7, 30) else 7))


@bp.route("/api/ad/flags", methods=["POST"])
@admin_only
def ad_flags():
    rows = db.q("SELECT f.*, u.name FROM flags f LEFT JOIN users u ON u.id=f.user_id WHERE f.resolved=0 ORDER BY f.id DESC LIMIT 30")
    return jsonify(flags=[{"id": f["id"], "user": f["user_id"], "name": f["name"] or "", "kind": f["kind"], "detail": f["detail"] or "",
                           "at": fmt_dt(f["created_at"])} for f in rows])


@bp.route("/api/ad/flag/<int:fid>/resolve", methods=["POST"])
@admin_only
def ad_flag_resolve(fid):
    db.update("flags", "id", fid, resolved=1)
    return jsonify(code="ok")


@bp.route("/api/ad/data/<what>", methods=["POST"])
@admin_only
def ad_data(what):
    """Backups and CSV files are delivered to the admin's Telegram chat."""
    try:
        if what == "backup":
            backup.backup_and_send("🗄 Manual backup")
        elif what in ("orders", "ledger", "users"):
            data = {"orders": reports.csv_orders, "ledger": reports.csv_ledger, "users": reports.csv_users}[what]()
            runtime.get_tg().send_document(g.uid, data=data, filename=f"{what}.csv", caption=f"{what} export")
        else:
            return jsonify(code="bad")
    except Exception as e:  # noqa
        log.warning("data export failed: %s", e)
        return jsonify(code="failed")
    db.audit(g.uid, "data_" + what, "")
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin: platform promos, admins, invites
# ----------------------------------------------------------------------------
@bp.route("/api/ad/promos", methods=["POST"])
@admin_only
def ad_promos():
    rows = db.q("SELECT p.*, s.name AS sname FROM promos p LEFT JOIN shops s ON s.id=p.shop_id ORDER BY p.created_at DESC LIMIT 40")
    return jsonify(promos=[{"code": p["code"], "text": promos.describe(p), "active": bool(p["active"]), "uses": p["uses"],
                            "shop": p["sname"] or ""} for p in rows])


@bp.route("/api/ad/promo/new", methods=["POST"])
@admin_only
def ad_promo_new():
    d = body()
    code = str(d.get("code") or "").strip().upper()
    kind = d.get("kind")
    if not (3 <= len(code) <= 16 and code.isalnum()) or kind not in ("percent", "fixed", "free_delivery"):
        return jsonify(code="bad", field="code")
    val = to_int(d.get("value")) or 0
    if kind != "free_delivery" and not (1 <= val <= (100 if kind == "percent" else 5000)):
        return jsonify(code="bad", field="value")
    n = lambda k: max(0, to_int(d.get(k)) or 0)  # noqa: E731
    ok = promos.create(code, kind, val, n("min_order"), n("max_uses"), n("days"), 1 if d.get("first") else 0)
    return jsonify(code="ok" if ok else "taken")


@bp.route("/api/ad/promo/<code>/toggle", methods=["POST"])
@admin_only
def ad_promo_toggle(code):
    p = promos.get(code)
    if not p:
        return jsonify(code="gone")
    db.run("UPDATE promos SET active=? WHERE code=?", (0 if p["active"] else 1, p["code"]))
    return jsonify(code="ok")


@bp.route("/api/ad/admins", methods=["POST"])
@admin_only
def ad_admins():
    rows = db.q("SELECT id, name, admin_role FROM users WHERE is_admin=1")
    return jsonify(admins=[{"id": a["id"], "name": a["name"] or "", "root": a["id"] in config.ADMIN_IDS,
                            "role": a["admin_role"] or "full"} for a in rows])


@bp.route("/api/ad/admin/<act>", methods=["POST"])
@admin_only
def ad_admin_act(act):
    uid = to_int(body().get("id"))
    u = db.get("users", uid) if uid else None
    if act == "add":
        if not u:
            return jsonify(code="nouser")
        db.update("users", "id", uid, is_admin=1)
    elif act == "remove":
        if not u or uid in config.ADMIN_IDS or uid == g.uid:
            return jsonify(code="bad")
        db.update("users", "id", uid, is_admin=0)
    else:
        return jsonify(code="bad")
    db.audit(g.uid, "admin_" + act, uid)
    return jsonify(code="ok")


def _invite_url(kind, shop_id=0):
    code = gen_code(8)
    db.insert("invites", code=code, kind=kind, shop_id=shop_id, created_by=g.uid, created_at=now())
    return f"https://t.me/{config.BOT_USERNAME}?start=inv_{code}"


@bp.route("/api/ad/invite", methods=["POST"])
@admin_only
def ad_invite():
    kind = body().get("kind")
    if kind not in ("shop", "rider"):
        return jsonify(code="bad")
    return jsonify(code="ok", url=_invite_url(kind))


# ----------------------------------------------------------------------------
# Shop staff (owner or admin only)
# ----------------------------------------------------------------------------
def _owner_shop(sid):
    s = shop_or_none(sid)
    if not s or not (g.user["is_admin"] or s["owner_id"] == g.uid):
        return None
    return s


@bp.route("/api/mg/shop/<int:sid>/staff", methods=["POST"])
@auth
def mg_staff(sid):
    if not _owner_shop(sid):
        return forbidden()
    rows = db.q("SELECT f.user_id, u.name FROM shop_staff f LEFT JOIN users u ON u.id=f.user_id WHERE f.shop_id=?", (sid,))
    return jsonify(staff=[{"id": r["user_id"], "name": r["name"] or str(r["user_id"])} for r in rows])


@bp.route("/api/mg/shop/<int:sid>/staff/invite", methods=["POST"])
@auth
def mg_staff_invite(sid):
    if not _owner_shop(sid):
        return forbidden()
    return jsonify(code="ok", url=_invite_url("staff", sid))


@bp.route("/api/mg/shop/<int:sid>/staff/<int:uid>/remove", methods=["POST"])
@auth
def mg_staff_remove(sid, uid):
    if not _owner_shop(sid):
        return forbidden()
    db.run("DELETE FROM shop_staff WHERE shop_id=? AND user_id=?", (sid, uid))
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin: edit the bot's chat messages (English / Amharic)
# ----------------------------------------------------------------------------
def _placeholders(text):
    import re
    return set(re.findall(r"\{(\w+)\}", text or ""))


@bp.route("/api/ad/msgs", methods=["POST"])
@admin_only
def ad_msgs():
    from . import i18n
    q = str(body().get("q") or "").strip().lower()[:40]
    over = {k for (k, _l) in i18n._overrides()}
    keys = [k for k in i18n.keys() if not k.startswith("btn_")]
    if q:
        keys = [k for k in keys if q in k.lower() or q in (i18n.STR[k].get("en") or "").lower()]
    return jsonify(total=len(keys), items=[{"key": k, "en": (i18n.STR[k].get("en") or "")[:80], "edited": k in over} for k in keys[:30]])


@bp.route("/api/ad/msg", methods=["POST"])
@admin_only
def ad_msg():
    from . import i18n
    key = str(body().get("key") or "")
    if key not in i18n.STR:
        return jsonify(error="gone"), 404
    return jsonify(key=key, en=i18n.t("en", key), am=i18n.t("am", key), default_en=i18n.STR[key].get("en", ""),
                   default_am=i18n.STR[key].get("am", ""), placeholders=sorted(_placeholders(i18n.STR[key].get("en", ""))))


@bp.route("/api/ad/msg/save", methods=["POST"])
@admin_only
def ad_msg_save():
    from . import i18n
    d = body()
    key, lang, text = str(d.get("key") or ""), d.get("lang"), str(d.get("text") or "").strip()
    if key not in i18n.STR or lang not in ("en", "am") or not text or len(text) > 2000:
        return jsonify(code="bad")
    need = _placeholders(i18n.STR[key].get("en", ""))
    missing = sorted(need - _placeholders(text))
    extra = sorted(_placeholders(text) - need)
    if missing or extra:
        return jsonify(code="placeholders", missing=missing, extra=extra)
    db.run("INSERT INTO msg_overrides(key, lang, text) VALUES(?,?,?) ON CONFLICT(key, lang) DO UPDATE SET text=excluded.text",
           (key, lang, text))
    i18n.invalidate()
    db.audit(g.uid, "msg_edit", f"{key}:{lang}")
    return jsonify(code="ok")


@bp.route("/api/ad/msg/reset", methods=["POST"])
@admin_only
def ad_msg_reset():
    from . import i18n
    key = str(body().get("key") or "")
    if key not in i18n.STR:
        return jsonify(code="bad")
    db.run("DELETE FROM msg_overrides WHERE key=?", (key,))
    i18n.invalidate()
    db.audit(g.uid, "msg_reset", key)
    return jsonify(code="ok")
