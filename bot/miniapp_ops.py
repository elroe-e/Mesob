"""Admin: banners, support role, backup restore, fraud scan."""
import glob
import logging
import os
import re
import sqlite3

from flask import g, jsonify

from . import config, db
from .miniapp import bp, body
from .miniapp_manage import admin_only
from .services import applications, backup, fraud, notify
from .util import esc, fmt_dt, now, to_int

log = logging.getLogger("bot.miniapp_ops")


def is_staff():
    """Admin, rider or shop owner/staff: only these people need the Manage screens (and their ~30 KB of code)."""
    from .miniapp_manage import is_admin, shops_of
    r = db.get("riders", g.uid, key="user_id")
    return bool(is_admin() or (r and r["status"] in ("active", "suspended")) or shops_of(g.uid))


# ----------------------------------------------------------------------------
# Banners (shown on the customer home screen)
# ----------------------------------------------------------------------------
def active_banners():
    t = now()
    rows = db.q("SELECT * FROM banners WHERE active=1 AND (starts_at=0 OR starts_at<=?) AND (ends_at=0 OR ends_at>?) "
                "ORDER BY sort, id DESC LIMIT 5", (t, t))
    out = []
    for b in rows:
        if b["shop_id"]:
            s = db.get("shops", b["shop_id"])
            if not s or s["status"] != "active":
                continue
        out.append({"id": b["id"], "title": b["title"], "text": b["text"], "emoji": b["emoji"], "shop_id": b["shop_id"], "url": b["url"]})
    return out


def _banner_json(b):
    st = "live"
    if not b["active"]:
        st = "off"
    elif b["ends_at"] and b["ends_at"] <= now():
        st = "ended"
    elif b["starts_at"] and b["starts_at"] > now():
        st = "scheduled"
    return {"id": b["id"], "title": b["title"], "text": b["text"], "emoji": b["emoji"], "shop_id": b["shop_id"], "url": b["url"],
            "active": bool(b["active"]), "state": st, "ends": fmt_dt(b["ends_at"]) if b["ends_at"] else ""}


@bp.route("/api/ad/banners", methods=["POST"])
@admin_only
def ad_banners():
    shops = db.q("SELECT id, name FROM shops WHERE status='active' ORDER BY name")
    return jsonify(banners=[_banner_json(b) for b in db.q("SELECT * FROM banners ORDER BY id DESC LIMIT 50")],
                   shops=[{"id": s["id"], "name": s["name"]} for s in shops])


@bp.route("/api/ad/banner/save", methods=["POST"])
@admin_only
def ad_banner_save():
    d = body()
    title = str(d.get("title") or "").strip()[:60]
    text = str(d.get("text") or "").strip()[:140]
    emoji = str(d.get("emoji") or "🎉").strip()[:8] or "🎉"
    url = str(d.get("url") or "").strip()[:200]
    sid = to_int(d.get("shop_id")) or 0
    days = to_int(d.get("days")) or 0
    if not title:
        return jsonify(code="bad", field="title")
    if url and not url.startswith("https://"):
        return jsonify(code="bad", field="link")
    if sid and not db.get("shops", sid):
        return jsonify(code="bad", field="shop")
    if not 0 <= days <= 365:
        return jsonify(code="bad", field="days")
    bid = db.insert("banners", title=title, text=text, emoji=emoji, shop_id=sid, url=url, active=1,
                    ends_at=now() + days * 86400 if days else 0, created_at=now())
    return jsonify(code="ok", id=bid)


@bp.route("/api/ad/banner/<int:bid>/<act>", methods=["POST"])
@admin_only
def ad_banner_act(bid, act):
    b = db.get("banners", bid)
    if not b:
        return jsonify(error="gone"), 404
    if act == "toggle":
        db.update("banners", "id", bid, active=0 if b["active"] else 1)
    elif act == "delete":
        db.run("DELETE FROM banners WHERE id=?", (bid,))
    else:
        return jsonify(code="bad")
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin roles
# ----------------------------------------------------------------------------
@bp.route("/api/ad/admin/role", methods=["POST"])
@admin_only
def ad_admin_role():
    d = body()
    uid, role = to_int(d.get("id")), d.get("role")
    u = db.get("users", uid) if uid else None
    if not u or not u["is_admin"] or role not in ("full", "support") or uid == g.uid or uid in config.ADMIN_IDS:
        return jsonify(code="bad")
    db.update("users", "id", uid, admin_role=role)
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Fraud scan
# ----------------------------------------------------------------------------
@bp.route("/api/ad/flags/scan", methods=["POST"])
@admin_only
def ad_flags_scan():
    return jsonify(code="ok", new=fraud.scan())


# ----------------------------------------------------------------------------
# Backups: list, make now, restore
# ----------------------------------------------------------------------------
_NAME = re.compile(r"^(deliverybot|prerestore)-[0-9\-]{8,20}\.sqlite3$")
REQUIRED = {"users", "orders", "shops", "settings", "ledger"}


def _files():
    fs = glob.glob(os.path.join(config.BACKUP_DIR, "deliverybot-*.sqlite3")) + glob.glob(os.path.join(config.BACKUP_DIR, "prerestore-*.sqlite3"))
    return sorted(fs, key=os.path.getmtime, reverse=True)


@bp.route("/api/ad/backups", methods=["POST"])
@admin_only
def ad_backups():
    return jsonify(files=[{"name": os.path.basename(f), "kb": os.path.getsize(f) // 1024, "at": fmt_dt(int(os.path.getmtime(f))),
                           "safety": os.path.basename(f).startswith("prerestore")} for f in _files()[:30]])


@bp.route("/api/ad/backups/now", methods=["POST"])
@admin_only
def ad_backups_now():
    p = backup.make_backup()
    return jsonify(code="ok", name=os.path.basename(p))


def _check_file(path):
    """(ok, why) — the file must be a healthy copy of this app's database."""
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return False, "corrupt"
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            c.close()
    except sqlite3.Error:
        return False, "unreadable"
    return (REQUIRED <= have), "not_ours"


def restore_from(path):
    """Copy a backup over the live database. A safety copy of the current data is taken first."""
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    safety = os.path.join(config.BACKUP_DIR, f"prerestore-{now()}.sqlite3")
    dst = sqlite3.connect(safety)
    try:
        db.conn().backup(dst)
    finally:
        dst.close()
    with db._write_lock:
        bk = sqlite3.connect(path)
        try:
            bk.backup(db.conn())
        finally:
            bk.close()
    db.init_db()  # old backups may lack newer columns/tables
    return os.path.basename(safety)


@bp.route("/api/ad/backups/restore", methods=["POST"])
@admin_only
def ad_backups_restore():
    d = body()
    name = str(d.get("name") or "")
    if str(d.get("confirm") or "").strip().upper() != "RESTORE":
        return jsonify(code="confirm")
    if not _NAME.match(name):
        return jsonify(code="bad")
    path = os.path.join(config.BACKUP_DIR, name)
    if not os.path.isfile(path):
        return jsonify(code="gone")
    ok, why = _check_file(path)
    if not ok:
        return jsonify(code=why)
    safety = restore_from(path)
    db.audit(g.uid, "restore_backup", f"{name} (safety copy {safety})")
    return jsonify(code="ok", safety=safety)


# ----------------------------------------------------------------------------
# Delete a shop / remove a rider (they can apply again afterwards)
# ----------------------------------------------------------------------------
def _same(a, b):
    return " ".join(str(a or "").split()).lower() == " ".join(str(b or "").split()).lower() and bool(str(a or "").strip())


@bp.route("/api/ad/shop/<int:sid>/delete", methods=["POST"])
@admin_only
def ad_shop_delete(sid):
    from .services import ledger
    from .services.orders import ACTIVE
    s = db.get("shops", sid)
    if not s or s["status"] == "removed":
        return jsonify(code="gone"), 404
    if not _same(body().get("confirm"), s["name"]):
        return jsonify(code="confirm")
    ph = ",".join("?" * len(ACTIVE))
    live = db.val(f"SELECT COUNT(*) FROM orders WHERE shop_id=? AND status IN ({ph})", (sid, *ACTIVE), default=0)
    if live:
        return jsonify(code="active_orders", n=live)
    owed = ledger.owed("shop", sid)
    if owed:
        return jsonify(code="owed", amount=owed)
    had_orders = db.val("SELECT COUNT(*) FROM orders WHERE shop_id=?", (sid,), default=0) > 0
    with db.tx() as t:
        t.execute("DELETE FROM shop_staff WHERE shop_id=?", (sid,))
        t.execute("DELETE FROM invites WHERE shop_id=? AND used=0", (sid,))
        t.execute("DELETE FROM favorites WHERE shop_id=?", (sid,))
        t.execute("DELETE FROM cart_items WHERE item_id IN (SELECT id FROM items WHERE shop_id=?)", (sid,))
        t.execute("DELETE FROM cart_meta WHERE shop_id=?", (sid,))
        t.execute("DELETE FROM promos WHERE shop_id=?", (sid,))
        t.execute("UPDATE banners SET active=0 WHERE shop_id=?", (sid,))
        t.execute("UPDATE shops SET featured=0 WHERE id=?", (sid,))
        if had_orders:  # keep the row so past orders, receipts and statements still make sense
            t.execute("UPDATE shops SET status='removed', is_open=0 WHERE id=?", (sid,))
        else:
            t.execute("DELETE FROM item_variants WHERE item_id IN (SELECT id FROM items WHERE shop_id=?)", (sid,))
            t.execute("DELETE FROM items WHERE shop_id=?", (sid,))
            t.execute("DELETE FROM menu_sections WHERE shop_id=?", (sid,))
            t.execute("DELETE FROM shops WHERE id=?", (sid,))
    if db.setting("featured_shop_id") == sid:
        db.set_setting("featured_shop_id", 0)
    db.audit(g.uid, "shop_delete", f"{sid} {s['name']} ({'archived' if had_orders else 'erased'})")
    if s["owner_id"]:
        notify.push(s["owner_id"], f"🗑 Your shop <b>{esc(s['name'])}</b> was removed by the admin. You can apply again from the app.")
    return jsonify(code="ok", archived=had_orders)


@bp.route("/api/ad/rider/<int:uid>/remove", methods=["POST"])
@admin_only
def ad_rider_remove(uid):
    from .services import ledger
    from .services.orders import ACTIVE
    r = db.get("riders", uid, key="user_id")
    if not r:
        return jsonify(code="gone"), 404
    if not _same(body().get("confirm"), r["name"]):
        return jsonify(code="confirm")
    ph = ",".join("?" * len(ACTIVE))
    live = db.val(f"SELECT COUNT(*) FROM orders WHERE rider_id=? AND status IN ({ph})", (uid, *ACTIVE), default=0)
    if live:
        return jsonify(code="active_orders", n=live)
    owed = ledger.owed("rider", uid)
    if owed:
        return jsonify(code="owed", amount=owed)
    with db.tx() as t:
        t.execute("DELETE FROM dispatch_offers WHERE rider_id=? AND status='offered'", (uid,))
        t.execute("DELETE FROM riders WHERE user_id=?", (uid,))
    db.audit(g.uid, "rider_remove", f"{uid} {r['name']}")
    notify.push(uid, "ℹ️ You were removed as a rider. You can apply again from the app.")
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Applications: accepting switch, waiting list, review sheet, documents
# ----------------------------------------------------------------------------
from flask import Response  # noqa: E402
from . import runtime  # noqa: E402
from .miniapp_extra import RIDER_DOCS, SHOP_DOCS, _tell_admins_rider, _tell_admins_shop  # noqa: E402

_KIND = {"rider": ("riders", "user_id", RIDER_DOCS), "shop": ("shops", "id", SHOP_DOCS)}


def _rec(kind, key):
    if kind not in _KIND:
        return None
    t, k, _ = _KIND[kind]
    r = db.get(t, key, key=k)
    return r if r and r["status"] != "removed" else None


@bp.route("/api/ad/applications", methods=["POST"])
@admin_only
def ad_applications():
    return jsonify(rider=applications.summary("rider"), shop=applications.summary("shop"))


@bp.route("/api/ad/applications/set", methods=["POST"])
@admin_only
def ad_applications_set():
    d = body()
    kind = d.get("kind")
    if kind not in _KIND:
        return jsonify(code="bad")
    if "accepting" in d:
        db.set_setting(f"accept_{kind}s", 1 if d["accepting"] else 0)
    if "cap" in d:
        cap = to_int(d.get("cap"))
        if cap is None or not 0 <= cap <= 100000:
            return jsonify(code="bad")
        db.set_setting(f"{kind}_cap", cap)
    db.audit(g.uid, "applications_set", f"{kind} {d}")
    return jsonify(code="ok", **applications.summary(kind))


@bp.route("/api/ad/applications/promote", methods=["POST"])
@admin_only
def ad_applications_promote():
    """Take the first n people off the waiting list and into review; they get a message."""
    d = body()
    kind, n = d.get("kind"), to_int(d.get("n"))
    if kind not in _KIND or n is None or not 1 <= n <= 500:
        return jsonify(code="bad")
    ids = applications.promote(kind, n)
    for key in ids:
        r = _rec(kind, key)
        to = key if kind == "rider" else r["owner_id"]
        if to:
            notify.push(to, f"📬 Good news! A spot opened up. Your {kind} application <b>{esc(r['name'])}</b> is now under review.")
        (_tell_admins_rider if kind == "rider" else _tell_admins_shop)(key)
    db.audit(g.uid, "applications_promote", f"{kind} {len(ids)}")
    return jsonify(code="ok", moved=len(ids))


@bp.route("/api/ad/application/<kind>/<int:key>", methods=["POST"])
@admin_only
def ad_application(kind, key):
    r = _rec(kind, key)
    if not r:
        return jsonify(code="gone"), 404
    docs = _KIND[kind][2]
    u = db.get("users", key if kind == "rider" else r["owner_id"]) or {}
    common = {"kind": kind, "id": key, "name": r["name"], "status": r["status"], "phone": r["phone"] or "", "applied": fmt_dt(r["created_at"]),
              "waiting": r["status"] == "pending" and bool(r["waitlisted_at"]), "position": applications.position(kind, key),
              "info_req": r["info_req"] or "", "note": r["review_note"] or "", "payout": r["payout_info"] or "",
              "telegram": f"@{u['username']}" if u.get("username") else f"id {u.get('id', '')}",
              "docs": [{"field": f, "label": lbl, "have": bool(r[f])} for f, lbl in docs.items()]}
    if kind == "rider":
        rows = [("Vehicle", r["vehicle"]), ("Plate", r["plate"]), ("Area", r["area"]), ("Second phone", r["phone2"]),
                ("Emergency contact", f"{r['emergency_name']} · {r['emergency_phone']}" if r["emergency_phone"] else ""),
                ("Guarantor", f"{r['guarantor_name']} · {r['guarantor_phone']}" if r["guarantor_phone"] else ""),
                ("Agreed to rules", fmt_dt(r["agreed_at"]) if r["agreed_at"] else "")]
    else:
        cat = db.one("SELECT name_en FROM shop_categories WHERE id=?", (r["category_id"],))
        rows = [("Category", cat["name_en"] if cat else ""), ("Description", r["description"]), ("TIN", r["tin"]), ("Hours", f"{r['open_time']}–{r['close_time']}"),
                ("Address note", r["address_note"]), ("Map", f"https://maps.google.com/?q={r['lat']},{r['lng']}" if r["lat"] else "")]
    common["rows"] = [{"k": k, "v": v} for k, v in rows if v]
    return jsonify(**common)


@bp.route("/api/ad/doc/<kind>/<int:key>/<field>", methods=["POST"])
@admin_only
def ad_doc(kind, key, field):
    """ID and license photos. Fetched on demand, never cached on disk and never public."""
    r = _rec(kind, key)
    if not r or field not in _KIND[kind][2] or not r[field]:
        return jsonify(code="gone"), 404
    try:
        tg = runtime.get_tg()
        data = tg.download_file(tg.get_file(r[field])["file_path"])
    except Exception:  # noqa
        return jsonify(code="unavailable"), 502
    db.audit(g.uid, "view_doc", f"{kind} {key} {field}")
    resp = Response(data, mimetype="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@bp.route("/api/ad/application/<kind>/<int:key>/<act>", methods=["POST"])
@admin_only
def ad_application_act(kind, key, act):
    r = _rec(kind, key)
    if not r:
        return jsonify(code="gone"), 404
    t, k, _ = _KIND[kind]
    to = key if kind == "rider" else r["owner_id"]
    msg = " ".join(str(body().get("message") or "").split())[:300]
    if act == "info":
        if not msg or r["status"] != "pending":
            return jsonify(code="bad")
        db.run(f"UPDATE {t} SET info_req=? WHERE {k}=?", (msg, key))
        if to:
            notify.push(to, f"ℹ️ About your {kind} application <b>{esc(r['name'])}</b>:\n{esc(msg)}\n\nOpen the app to answer.")
    elif act == "waitlist":
        on = bool(body().get("on"))
        if r["status"] != "pending":
            return jsonify(code="bad")
        db.run(f"UPDATE {t} SET waitlisted_at=? WHERE {k}=?", (now() if on else 0, key))
        if on and to:
            notify.push(to, f"⏳ Your {kind} application <b>{esc(r['name'])}</b> is on our waiting list. We will message you when a spot opens.")
    elif act == "reject":  # same as the quick Reject button, but with a reason the applicant can read
        db.run(f"UPDATE {t} SET status='rejected', review_note=?, waitlisted_at=0 WHERE {k}=?", (msg, key))
        if to:
            notify.push(to, f"😔 Your {kind} application <b>{esc(r['name'])}</b> was not approved." + (f"\nReason: {esc(msg)}" if msg else ""))
    else:
        return jsonify(code="bad")
    db.audit(g.uid, f"application_{act}", f"{kind} {key}")
    return jsonify(code="ok")
