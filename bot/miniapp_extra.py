"""Mini App extras: admin tickets + broadcasts (/api/ad/*) and shop/rider sign-up (/api/apply/*)."""
import os
import threading
import time

from flask import g, jsonify, request

from . import db, runtime
from .core import shops_of
from .handlers.customer_order import _norm_phone
from .kb import btn, kb
from .miniapp import auth, bp, body, photo_url
from .miniapp_manage import admin_only, forbidden, mins_ago, plain, shop_or_none, upload_to_telegram
from .services import alerts, applications, fees, ledger, notify, promos, ratings, wallet
from .util import esc, fmt_dt, now, to_int

KINDS = {"cust": "customer", "rider_issue": "rider"}


# ----------------------------------------------------------------------------
# Admin: tickets
# ----------------------------------------------------------------------------
def _ticket_row(t, full=False):
    o = db.get("orders", t["order_id"]) if t["order_id"] else None
    d = {"id": t["id"], "kind": (t["kind"] or "").replace("_", " "), "status": t["status"], "user": t.get("name") or str(t["user_id"]),
         "order": o["code"] if o else "", "age": mins_ago(t["created_at"]), "text": plain(t["text"])[:140]}
    if full:
        d.update(text=plain(t["text"]), note=t["admin_note"] or "", photo=photo_url(t["photo_file_id"]) if t["photo_file_id"] else "",
                 order_id=o["id"] if o else 0, order_info=f"{o['status']} · {o['total']} birr" if o else "", created=fmt_dt(t["created_at"]),
                 user_id=t["user_id"])
    return d


@bp.route("/api/ad/tickets", methods=["POST"])
@admin_only
def ad_tickets():
    scope = "closed" if body().get("scope") == "closed" else "open"
    rows = db.q("SELECT t.*, u.name FROM tickets t LEFT JOIN users u ON u.id=t.user_id WHERE t.status=? ORDER BY t.id DESC LIMIT 60", (scope,))
    return jsonify(tickets=[_ticket_row(t) for t in rows])


@bp.route("/api/ad/ticket/<int:tid>", methods=["POST"])
@admin_only
def ad_ticket(tid):
    t = db.one("SELECT t.*, u.name FROM tickets t LEFT JOIN users u ON u.id=t.user_id WHERE t.id=?", (tid,))
    if not t:
        return jsonify(error="gone"), 404
    return jsonify(ticket=_ticket_row(t, True))


@bp.route("/api/ad/ticket/<int:tid>/<act>", methods=["POST"])
@admin_only
def ad_ticket_act(tid, act):
    t = db.get("tickets", tid)
    if not t:
        return jsonify(error="gone"), 404
    d = body()
    if act == "reply":
        text = str(d.get("text") or "").strip()[:1000]
        if not text:
            return jsonify(code="bad", field="text")
        notify.push(t["user_id"], f"🆘 <b>Support · ticket #{tid}</b>\n{esc(text)}")
        db.update("tickets", "id", tid, admin_note=text[:300])
        db.audit(g.uid, "ticket_reply", tid)
        return jsonify(code="ok")
    if t["status"] != "open":
        return jsonify(code="handled")
    if act == "close":
        db.update("tickets", "id", tid, status="closed", closed_at=now())
        db.audit(g.uid, "ticket_close", tid)
        return jsonify(code="ok")
    if act == "refund":
        n = to_int(d.get("amount"))
        if not n or n <= 0 or n > 5000:
            return jsonify(code="bad", field="amount")
        wallet.credit(t["user_id"], n, "ticket_refund", ref=f"T{tid}")
        ledger.add("platform", 0, t["order_id"], -n, "credit_issued")
        db.update("tickets", "id", tid, status="closed", closed_at=now(), admin_note=f"Refunded {n} to wallet")
        notify.push(t["user_id"], f"💰 {n} birr was added to your wallet for ticket #{tid}. Sorry for the trouble!")
        db.audit(g.uid, "ticket_refund", f"{tid} {n}")
        return jsonify(code="ok")
    return jsonify(code="bad")


# ----------------------------------------------------------------------------
# Admin: broadcasts
# ----------------------------------------------------------------------------
from .services import broadcasts as bcs  # noqa: E402

AUDIENCES = bcs.AUDIENCES
audience_ids = bcs.audience_ids
_run_broadcast = bcs.run


@bp.route("/api/ad/broadcast/info", methods=["POST"])
@admin_only
def ad_bc_info():
    counts = {k: len(bcs.audience_ids(k, g.uid)) for k in AUDIENCES}
    hist = db.q("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 8")
    shops = db.q("SELECT s.id, s.name, (SELECT COUNT(DISTINCT customer_id) FROM orders o WHERE o.shop_id=s.id) AS n FROM shops s "
                 "WHERE s.status='active' ORDER BY s.name")
    return jsonify(audiences=[{"key": k, "name": v[0], "count": counts[k]} for k, v in AUDIENCES.items()],
                   shops=[{"key": f"shop:{x['id']}", "name": x["name"], "count": x["n"]} for x in shops],
                   history=[{"id": b["id"], "text": b["text"][:80], "audience": bcs.audience_name(b["audience"]), "total": b["total"],
                             "ok": b["ok"], "fail": b["fail"], "status": b["status"], "age": mins_ago(b["created_at"]),
                             "at": fmt_dt(b["scheduled_for"]) if b["scheduled_for"] else ""} for b in hist])


@bp.route("/api/ad/broadcast/send", methods=["POST"])
@admin_only
def ad_bc_send():
    d = body()
    aud = str(d.get("audience") or "")
    text = str(d.get("text") or "").strip()
    if not bcs.valid(aud):
        return jsonify(code="bad", field="audience")
    if not text or len(text) > 3500:
        return jsonify(code="bad", field="text")
    later = to_int(d.get("in_minutes")) or 0
    if later:
        if aud == "me" or not 1 <= later <= 60 * 24 * 14:
            return jsonify(code="bad", field="time")
        bid = db.insert("broadcasts", by_user=g.uid, audience=aud, text=text, total=0, status="scheduled",
                        scheduled_for=now() + later * 60, created_at=now())
        db.audit(g.uid, "broadcast_schedule", f"{aud} in {later} min")
        return jsonify(code="ok", id=bid, scheduled=True)
    if db.val("SELECT COUNT(*) FROM broadcasts WHERE status='running' AND created_at>?", (now() - 3600,), default=0):
        return jsonify(code="busy")
    ids = bcs.audience_ids(aud, g.uid)
    if not ids:
        return jsonify(code="empty")
    bid = db.insert("broadcasts", by_user=g.uid, audience=aud, text=text, total=len(ids), created_at=now())
    db.audit(g.uid, "broadcast", f"{aud} {len(ids)}")
    bcs.launch(bid, ids, text, sync=(aud == "me"))
    return jsonify(code="ok", id=bid, total=len(ids))


@bp.route("/api/ad/broadcast/<int:bid>/cancel", methods=["POST"])
@admin_only
def ad_bc_cancel(bid):
    ok = db.run("UPDATE broadcasts SET status='cancelled' WHERE id=? AND status='scheduled'", (bid,)).rowcount == 1
    return jsonify(code="ok" if ok else "handled")


@bp.route("/api/ad/broadcast/<int:bid>", methods=["POST"])
@admin_only
def ad_bc_status(bid):
    b = db.get("broadcasts", bid)
    if not b:
        return jsonify(error="gone"), 404
    return jsonify(status=b["status"], total=b["total"], ok=b["ok"], fail=b["fail"])


# ----------------------------------------------------------------------------
# Sign-up inside the app
# ----------------------------------------------------------------------------
MAX_OPEN_SHOPS = 5


RIDER_DOCS = {"id_front": "🪪 ID front", "id_back": "🪪 ID back", "selfie": "🤳 Selfie with ID", "license_doc": "📄 Driver license"}
SHOP_DOCS = {"license_file_id": "📄 Business license", "owner_id_file_id": "🪪 Owner ID", "storefront_file_id": "🏪 Shop photo"}
_DOC_ALIAS = {"license": "license_file_id", "owner_id": "owner_id_file_id", "storefront": "storefront_file_id"}
_VEHICLES = ("Motorbike", "Bicycle", "Car", "Bajaj")
_PAYOUT = ("Telebirr", "CBE", "")


def _clip(d, key, n):
    return str(d.get(key) or "").strip()[:n]


def _hhmm(v, default):
    v = str(v or "").strip()
    if len(v) == 5 and v[2] == ":" and v[:2].isdigit() and v[3:].isdigit() and int(v[:2]) < 24 and int(v[3:]) < 60:
        return v
    return default


def _app_view(kind, r, docs):
    """What the applicant sees about their own application."""
    key = r["user_id"] if kind == "rider" else r["id"]
    return {"id": key, "name": r["name"], "status": r["status"], "waiting": r["status"] == "pending" and bool(r["waitlisted_at"]),
            "position": applications.position(kind, key) if r["status"] == "pending" and r["waitlisted_at"] else 0,
            "info_req": r["info_req"] or "", "note": r["review_note"] if r["status"] == "rejected" else "",
            "docs": {f: bool(r[f]) for f in docs}}


@bp.route("/api/apply/state", methods=["POST"])
@auth
def ap_state():
    r = db.get("riders", g.uid, key="user_id")
    cats = db.q("SELECT id, name_en, name_am FROM shop_categories ORDER BY sort")
    mine = [_app_view("shop", s, SHOP_DOCS) for s in shops_of(g.uid) if s["role"] == "owner"]
    return jsonify(rider=r["status"] if r else "", rider_app=_app_view("rider", r, RIDER_DOCS) if r else None, shops=mine,
                   accepting={"rider": applications.accepting("rider"), "shop": applications.accepting("shop")},
                   categories=[{"id": c["id"], "name": c["name_am"] if g.lang == "am" and c["name_am"] else c["name_en"]} for c in cats])


@bp.route("/api/apply/rider", methods=["POST"])
@auth
def ap_rider():
    d = body()
    name = _clip(d, "name", 60)
    phone = _norm_phone(str(d.get("phone") or ""))
    vehicle = d.get("vehicle")
    if not name:
        return jsonify(code="bad", field="name")
    if not phone:
        return jsonify(code="bad", field="phone")
    if vehicle not in _VEHICLES:
        return jsonify(code="bad", field="vehicle")
    area = _clip(d, "area", 80)
    if not area:
        return jsonify(code="bad", field="area")
    em_phone = _norm_phone(str(d.get("emergency_phone") or ""))
    if not em_phone or not _clip(d, "emergency_name", 60):
        return jsonify(code="bad", field="emergency")
    phone2 = _norm_phone(str(d.get("phone2") or "")) if d.get("phone2") else ""
    gu_phone = _norm_phone(str(d.get("guarantor_phone") or "")) if d.get("guarantor_phone") else ""
    if (d.get("payout_method") or "") not in _PAYOUT or (d.get("payout_method") and not _clip(d, "payout_account", 40)):
        return jsonify(code="bad", field="payout")
    if not d.get("agree"):
        return jsonify(code="bad", field="agree")
    r = db.get("riders", g.uid, key="user_id")
    if r and r["status"] in ("active", "pending", "suspended"):
        return jsonify(code="exists", status=r["status"])
    wl = applications.stamp("rider")
    payout = f"{d['payout_method']}: {_clip(d, 'payout_account', 40)}" if d.get("payout_method") else ""
    db.run("INSERT OR REPLACE INTO riders(user_id, name, phone, vehicle, status, created_at, phone2, area, plate, emergency_name, emergency_phone, "
           "guarantor_name, guarantor_phone, payout_info, agreed_at, waitlisted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
           (g.uid, name, phone, vehicle, "pending", now(), phone2, area, _clip(d, "plate", 20), _clip(d, "emergency_name", 60), em_phone,
            _clip(d, "guarantor_name", 60), gu_phone, payout, now(), wl))
    if not wl:
        _tell_admins_rider(g.uid)
    return jsonify(code="ok", waiting=bool(wl), position=applications.position("rider", g.uid) if wl else 0)


def _tell_admins_rider(uid):
    r = db.get("riders", uid, key="user_id")
    notify.admins(f"🆕 <b>Rider application</b>\n{esc(r['name'])} · {r['phone']} · {r['vehicle']}\n{esc(r['area'] or '')}\nid {uid} · open Manage > Riders > 📋 Review to see the documents",
                  kb([btn("✅ Approve", f"ad:rdok:{uid}"), btn("❌ Reject", f"ad:rdno:{uid}")]))


@bp.route("/api/apply/rider/doc/<field>", methods=["POST"])
@auth
def ap_rider_doc(field):
    r = db.get("riders", g.uid, key="user_id")
    if field not in RIDER_DOCS or not r or r["status"] != "pending":
        return jsonify(code="forbidden"), 403
    f = request.files.get("file")
    fid = upload_to_telegram(f.read(8 * 1024 * 1024 + 1) if f else b"", f"{RIDER_DOCS[field]} · {r['name']}")
    if not fid:
        return jsonify(code="bad_file")
    db.update("riders", "user_id", g.uid, **{field: fid})
    return jsonify(code="ok")


@bp.route("/api/apply/shop", methods=["POST"])
@auth
def ap_shop():
    d = body()
    name = _clip(d, "name", 60)
    phone = _norm_phone(str(d.get("phone") or ""))
    desc = _clip(d, "description", 200)
    cat = to_int(d.get("category")) or 0
    try:
        lat, lng = float(d.get("lat")), float(d.get("lng"))
    except (TypeError, ValueError):
        return jsonify(code="bad", field="location")
    if not name:
        return jsonify(code="bad", field="name")
    if not phone:
        return jsonify(code="bad", field="phone")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return jsonify(code="bad", field="location")
    if not db.one("SELECT 1 AS x FROM shop_categories WHERE id=?", (cat,)):
        return jsonify(code="bad", field="category")
    if (d.get("payout_method") or "") not in _PAYOUT or (d.get("payout_method") and not _clip(d, "payout_account", 40)):
        return jsonify(code="bad", field="payout")
    if not d.get("agree"):
        return jsonify(code="bad", field="agree")
    if db.val("SELECT COUNT(*) FROM shops WHERE owner_id=? AND status IN ('pending','active','suspended')", (g.uid,), default=0) >= MAX_OPEN_SHOPS:
        return jsonify(code="limit")
    if db.one("SELECT 1 AS x FROM shops WHERE owner_id=? AND status='pending' AND lower(name)=lower(?)", (g.uid, name)):
        return jsonify(code="exists")
    wl = applications.stamp("shop")
    payout = f"{d['payout_method']}: {_clip(d, 'payout_account', 40)}" if d.get("payout_method") else ""
    sid = db.insert("shops", name=name, category_id=cat, owner_id=g.uid, phone=phone, lat=lat, lng=lng, description=desc,
                    license_file_id="", status="pending", created_at=now(), tin=_clip(d, "tin", 30), payout_info=payout,
                    address_note=_clip(d, "address_note", 120), open_time=_hhmm(d.get("open_time"), "07:00"),
                    close_time=_hhmm(d.get("close_time"), "20:00"), waitlisted_at=wl)
    if not wl:
        _tell_admins_shop(sid)
    return jsonify(code="ok", id=sid, waiting=bool(wl), position=applications.position("shop", sid) if wl else 0)


def _tell_admins_shop(sid):
    s = db.get("shops", sid)
    u = db.get("users", s["owner_id"]) or {}
    notify.admins(f"🆕 <b>Shop application</b> (from the app)\n🏪 {esc(s['name'])}\n📞 {s['phone']}\n👤 {esc(u.get('name') or '')} (id {s['owner_id']})\n{esc(s['description'] or '')}\nOpen Manage > Shops > 📋 Review to see the documents",
                  kb([btn("✅ Approve", f"ad:shok:{sid}"), btn("❌ Reject", f"ad:shno:{sid}")]))


@bp.route("/api/apply/shop/<int:sid>/doc/<field>", methods=["POST"])
@auth
def ap_shop_doc(sid, field):
    s = db.get("shops", sid)
    col = _DOC_ALIAS.get(field)
    if not s or s["owner_id"] != g.uid or s["status"] != "pending" or not col:
        return jsonify(code="forbidden"), 403
    f = request.files.get("file")
    fid = upload_to_telegram(f.read(8 * 1024 * 1024 + 1) if f else b"", f"{SHOP_DOCS[col]} · {s['name']}")
    if not fid:
        return jsonify(code="bad_file")
    db.update("shops", "id", sid, **{col: fid})
    return jsonify(code="ok")


@bp.route("/api/apply/shop/<int:sid>/license", methods=["POST"])
@auth
def ap_shop_license(sid):  # older clients
    return ap_shop_doc.__wrapped__(sid, "license")


@bp.route("/api/apply/<kind>/<int:key>/resubmit", methods=["POST"])
@auth
def ap_resubmit(kind, key):
    """Applicant answered the admin's request for more information."""
    r = db.get("riders", key, key="user_id") if kind == "rider" else db.get("shops", key) if kind == "shop" else None
    owner = r and ((r["user_id"] == g.uid) if kind == "rider" else (r["owner_id"] == g.uid))
    if not r or not owner or r["status"] != "pending" or not r["info_req"]:
        return jsonify(code="forbidden"), 403
    t, k = ("riders", "user_id") if kind == "rider" else ("shops", "id")
    db.run(f"UPDATE {t} SET info_req='' WHERE {k}=?", (key,))
    notify.admins(f"📨 {kind.title()} <b>{esc(r['name'])}</b> sent the extra information you asked for. Review it in Manage.")
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Admin: delivery zones + fee preview
# ----------------------------------------------------------------------------
def _zone_json(z):
    return {"id": z["id"], "name": z["name"], "lat": z["lat"], "lng": z["lng"], "radius": z["radius_km"],
            "extra": z["extra_fee"], "flat": z["flat_fee"], "active": bool(z["active"])}


@bp.route("/api/ad/zones", methods=["POST"])
@admin_only
def ad_zones():
    peak = {k: db.setting(k) for k in ("peak1_from", "peak1_to", "peak2_from", "peak2_to", "peak_multiplier")}
    return jsonify(zones=[_zone_json(z) for z in db.q("SELECT * FROM zones ORDER BY id")], peak=peak, peak_now=fees.is_peak(),
                   base={"base": db.setting("base_fee"), "per_km": db.setting("per_km_fee"), "min": db.setting("min_fee")})


@bp.route("/api/ad/zone/save", methods=["POST"])
@admin_only
def ad_zone_save():
    d = body()
    name = str(d.get("name") or "").strip()[:40]
    try:
        lat, lng = float(d.get("lat")), float(d.get("lng"))
    except (TypeError, ValueError):
        return jsonify(code="bad", field="location")
    try:
        rad = float(d.get("radius"))
        extra, flat = int(float(d.get("extra") or 0)), int(float(d.get("flat") or 0))
    except (TypeError, ValueError):
        return jsonify(code="bad", field="number")
    if not name:
        return jsonify(code="bad", field="name")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return jsonify(code="bad", field="location")
    if not 0.2 <= rad <= 30:
        return jsonify(code="bad", field="radius")
    if not (0 <= extra <= 500 and 0 <= flat <= 1000):
        return jsonify(code="bad", field="fee")
    fields = dict(name=name, lat=lat, lng=lng, radius_km=rad, extra_fee=extra, flat_fee=flat, active=0 if d.get("active") is False else 1)
    zid = to_int(d.get("id"))
    if zid:
        if not db.get("zones", zid):
            return jsonify(error="gone"), 404
        db.update("zones", "id", zid, **fields)
    else:
        if db.val("SELECT COUNT(*) FROM zones", default=0) >= 30:
            return jsonify(code="limit")
        zid = db.insert("zones", **fields)
    db.audit(g.uid, "zone_save", zid)
    return jsonify(code="ok", id=zid)


@bp.route("/api/ad/zone/<int:zid>/delete", methods=["POST"])
@admin_only
def ad_zone_delete(zid):
    db.run("DELETE FROM zones WHERE id=?", (zid,))
    db.audit(g.uid, "zone_delete", zid)
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Shop: own promo codes (the shop pays for the discount)
# ----------------------------------------------------------------------------
MAX_SHOP_PROMOS = 10
CODE_OK = __import__("re").compile(r"^[A-Z0-9]{3,16}$")


def _promo_json(p):
    st = "paused" if not p["active"] else "expired" if p["expires_at"] and p["expires_at"] < now() else \
        "used up" if p["max_uses"] and p["uses"] >= p["max_uses"] else "live"
    return {"code": p["code"], "text": promos.describe(p), "uses": p["uses"], "state": st, "active": bool(p["active"]),
            "expires": fmt_dt(p["expires_at"]) if p["expires_at"] else ""}


@bp.route("/api/mg/shop/<int:sid>/promos", methods=["POST"])
@auth
def mg_promos(sid):
    if not shop_or_none(sid):
        return forbidden()
    rows = db.q("SELECT * FROM promos WHERE shop_id=? ORDER BY created_at DESC LIMIT 30", (sid,))
    return jsonify(promos=[_promo_json(p) for p in rows])


@bp.route("/api/mg/shop/<int:sid>/promo/new", methods=["POST"])
@auth
def mg_promo_new(sid):
    if not shop_or_none(sid):
        return forbidden()
    d = body()
    code = str(d.get("code") or "").strip().upper()
    kind = d.get("kind")
    if not CODE_OK.match(code):
        return jsonify(code="bad", field="code")
    if kind not in promos.KINDS:
        return jsonify(code="bad", field="kind")
    value = to_int(d.get("value")) or 0
    if kind == "percent" and not 1 <= value <= 50:
        return jsonify(code="bad", field="value")
    if kind == "fixed" and not 1 <= value <= 500:
        return jsonify(code="bad", field="value")
    if kind == "free_delivery":
        value = 0
    mins, uses, days = (max(0, min(to_int(d.get(k)) or 0, cap)) for k, cap in (("min_order", 100000), ("max_uses", 100000), ("days", 365)))
    if db.val("SELECT COUNT(*) FROM promos WHERE shop_id=? AND active=1", (sid,), default=0) >= MAX_SHOP_PROMOS:
        return jsonify(code="limit")
    if not promos.create(code, kind, value, mins, uses, days, 1 if d.get("first") else 0, shop_id=sid):
        return jsonify(code="taken")
    db.audit(g.uid, "shop_promo_new", f"{sid} {code}")
    return jsonify(code="ok")


@bp.route("/api/mg/shop/<int:sid>/promo/<code>/toggle", methods=["POST"])
@auth
def mg_promo_toggle(sid, code):
    if not shop_or_none(sid):
        return forbidden()
    p = promos.get(code)
    if not p or p["shop_id"] != sid:
        return jsonify(error="gone"), 404
    db.run("UPDATE promos SET active=? WHERE code=?", (0 if p["active"] else 1, p["code"]))
    return jsonify(code="ok")


# ----------------------------------------------------------------------------
# Reviews
# ----------------------------------------------------------------------------
def _reviews_json(kind, target_id, include_hidden=False):
    n = {1: 0}
    br = ratings.breakdown(kind, target_id)
    total = sum(br.values())
    avg = round(sum(k * v for k, v in br.items()) / total, 1) if total else 0
    return {"avg": avg, "count": total, "breakdown": br,
            "list": ratings.public_list(kind, target_id, 20, include_hidden)}


@bp.route("/api/shop/<int:sid>/reviews", methods=["POST"])
@auth
def api_shop_reviews(sid):
    s = db.get("shops", sid)
    if not s or s["status"] != "active":
        return jsonify(error="gone"), 404
    return jsonify(name=s["name"], **_reviews_json("shop", sid))


@bp.route("/api/mg/shop/<int:sid>/reviews", methods=["POST"])
@auth
def mg_shop_reviews(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    return jsonify(name=s["name"], admin=bool(g.user["is_admin"]), **_reviews_json("shop", sid, include_hidden=bool(g.user["is_admin"])))


@bp.route("/api/ad/review/<int:rid>/hide", methods=["POST"])
@admin_only
def ad_review_hide(rid):
    ok = ratings.hide(rid)
    db.audit(g.uid, "review_hide", f"rating {rid}")
    return jsonify(code="ok" if ok else "gone")


# ----------------------------------------------------------------------------
# Automatic payment check (admin)
# ----------------------------------------------------------------------------
AUTO_KEYS = ("auto_pay", "auto_pay_max", "auto_pay_receivers", "auto_pay_cbe_account", "auto_pay_max_age_h")


@bp.route("/api/ad/autopay", methods=["POST"])
@admin_only
def ad_autopay():
    week = now() - 7 * 86400
    return jsonify(settings={k: db.setting(k) for k in AUTO_KEYS},
                   stats={"auto": db.val("SELECT COUNT(*) FROM payments WHERE method='auto' AND created_at>?", (week,), default=0),
                          "manual": db.val("SELECT COUNT(*) FROM payments WHERE method!='auto' AND created_at>?", (week,), default=0),
                          "refused": db.val("SELECT COUNT(*) FROM payment_attempts WHERE result NOT IN ('ok','unreadable','review') "
                                            "AND created_at>?", (week,), default=0)})


@bp.route("/api/ad/autopay/test", methods=["POST"])
@admin_only
def ad_autopay_test():
    """Try a real receipt: shows what the bot could read, without touching any order."""
    from .services import receipts
    d = body()
    amount = to_int(d.get("amount")) or 0
    res = receipts.verify(str(d.get("ref") or ""), amount)
    return jsonify(res={k: v for k, v in res.items() if k in ("code", "provider", "ref", "amount", "receiver", "detail")})


# ----------------------------------------------------------------------------
# Order alert strength
# ----------------------------------------------------------------------------
@bp.route("/api/ad/alerts", methods=["POST"])
@admin_only
def ad_alerts():
    return jsonify(level=db.setting("alert_level"), escalate=db.setting("shop_escalate_after"),
                   every=db.setting("shop_alert_every_min"), timeout=db.setting("shop_timeout_min"),
                   levels=[{"id": i, "name": v["name"], "desc": v["desc"]} for i, v in alerts.LEVELS.items()])


@bp.route("/api/mg/shop/<int:sid>/alerts", methods=["POST"])
@auth
def mg_alerts(sid):
    s = shop_or_none(sid)
    if not s:
        return forbidden()
    d = body()
    if "level" in d:
        lv = to_int(d["level"])
        if lv is None or lv not in (-1, 0, 1, 2, 3):
            return jsonify(code="bad")
        db.update("shops", "id", sid, alert_level=lv)
        s = db.get("shops", sid)
    return jsonify(code="ok", level=s["alert_level"], platform=db.setting("alert_level"),
                   levels=[{"id": i, "name": v["name"], "desc": v["desc"]} for i, v in alerts.LEVELS.items()])
