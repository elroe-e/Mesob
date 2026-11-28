"""Mini App: rider screens (/api/rd/*). Live location is still shared in the bot chat (Telegram only allows it there)."""
from flask import g, jsonify

from . import db, runtime
from .core import rider_of
from .kb import btn, kb, reply_kb, loc_btn, REMOVE
from .miniapp import auth, bp, body
from .services import dispatch, ledger, notify, orders as osvc, ratings, reports
from .util import day_bounds, eat_date, esc, fmt_dt, maps_link, now, to_int

LIVE = ("preparing", "ready", "awaiting_balance", "picked_up")
MAX_PIN_TRIES = 5
NO = ({"error": "forbidden"}, 403)


def me():
    r = rider_of(g.uid)
    return r if r and r["status"] in ("active", "suspended") else None


def mine(oid):
    o = db.get("orders", int(oid))
    return o if o and o["rider_id"] == g.uid else None


def card(o):
    shop = db.rget("shops", o["shop_id"]) or {}
    cust = db.rget("users", o["customer_id"]) or {}
    items = db.items_of(o["id"])
    picked = o["status"] == "picked_up"
    return {"id": o["id"], "code": o["code"], "status": o["status"], "label": osvc.status_label(o["status"], "en"),
            "shop": shop.get("name", ""), "shop_note": shop.get("address_note") or "", "shop_phone": shop.get("phone") or "",
            "shop_map": maps_link(shop["lat"], shop["lng"]) if shop.get("lat") is not None else "",
            "landmark": o["landmark"] or "", "km": round(o["distance_km"] or 0, 1), "earn": o["rider_pay"] + o["tip"], "tip": o["tip"],
            "customer": cust.get("name", ""), "phone": o["phone"] or "", "note": o["note"] or "",
            "drop_map": maps_link(o["lat"], o["lng"]) if o["lat"] is not None else "",
            "balance_due": o["balance_due"], "prep": max(0, o["prep_minutes"]) if o["status"] == "preparing" else 0,
            "items": [f"{i['qty']}× {i['name']}" for i in items], "picked": picked, "can_drop": not picked}


@bp.route("/api/rd/home", methods=["POST"])
@auth
def rd_home():
    r = me()
    if not r:
        return jsonify(error="forbidden"), 403
    d0, d1 = day_bounds(eat_date())
    today = db.one("SELECT COUNT(DISTINCT order_id) AS n, COALESCE(SUM(amount),0) AS amt FROM ledger WHERE party='rider' "
                   "AND party_id=? AND created_at>=? AND created_at<?", (g.uid, d0, d1))
    active = db.q("SELECT * FROM orders WHERE rider_id=? AND status IN (%s) ORDER BY id" % ",".join("?" * len(LIVE)), (g.uid,) + LIVE)
    offers = db.q("SELECT o.* FROM orders o JOIN dispatch_offers f ON f.order_id=o.id WHERE f.rider_id=? AND f.status='offered' "
                  "AND o.rider_id=0 AND o.status IN ('preparing','ready','awaiting_balance') GROUP BY o.id ORDER BY o.id", (g.uid,))
    hist = db.q("SELECT o.code, o.delivered_at, o.rider_pay + o.tip AS earn, s.name AS shop FROM orders o JOIN shops s ON s.id=o.shop_id "
                "WHERE o.rider_id=? AND o.status='delivered' ORDER BY o.id DESC LIMIT 15", (g.uid,))
    db.prefetch_items([o["id"] for o in active + offers])
    return jsonify(rider={"name": r["name"], "status": r["status"], "online": bool(r["online"]),
                          "loc_known": r["lat"] is not None and now() - r["loc_at"] < 900,
                          "rating": round(r["rating_sum"] / r["rating_count"], 1) if r["rating_count"] else 0,
                          "rating_count": r["rating_count"], "score": reports.rider_score(r), "delivered": r["delivered"]},
                   today={"n": today["n"], "amt": today["amt"]}, owed=ledger.owed("rider", g.uid),
                   reviews=ratings.public_list("rider", g.uid, 6),
                   active=[card(o) for o in active], offers=[card(o) for o in offers],
                   history=[{"code": h["code"], "earn": h["earn"], "shop": h["shop"], "at": fmt_dt(h["delivered_at"])} for h in hist])


@bp.route("/api/rd/online", methods=["POST"])
@auth
def rd_online():
    r = me()
    if not r or r["status"] != "active":
        return jsonify(error="forbidden"), 403
    on = 1 if body().get("online") else 0
    db.update("riders", "user_id", g.uid, online=on)
    if on:  # location can only be shared in the chat; send the instructions there
        notify.push(g.uid, "🟢 You are online. Share your <b>live location</b> here so we can offer you nearby orders:\n"
                              "📎 → Location → <b>Share Live Location</b> (choose 8 hours).")
        try:
            runtime.get_tg().send_message(g.uid, "…or tap the button to send your current location once 👇",
                                          reply_kb([[loc_btn("📍 Send my location")]], one_time=False))
        except Exception:  # noqa
            pass
    else:
        try:
            runtime.get_tg().send_message(g.uid, "⚪ You are offline.", REMOVE)
        except Exception:  # noqa
            pass
    return jsonify(code="ok", online=bool(on))


@bp.route("/api/rd/offer/<int:oid>/<act>", methods=["POST"])
@auth
def rd_offer(oid, act):
    if not me() or me()["status"] != "active":
        return jsonify(error="forbidden"), 403
    if act == "accept":
        return jsonify(code=dispatch.accept(oid, g.uid))
    if act == "decline":
        dispatch.decline(oid, g.uid)
        return jsonify(code="ok")
    return jsonify(code="bad")


@bp.route("/api/rd/order/<int:oid>/<act>", methods=["POST"])
@auth
def rd_order_act(oid, act):
    if not me():
        return jsonify(error="forbidden"), 403
    o = mine(oid)
    if not o:
        return jsonify(error="forbidden"), 403
    if me()["status"] != "active":
        return jsonify(code="suspended")
    d = body()
    if act == "pickup":
        return jsonify(code=osvc.rider_pickup(oid, g.uid))
    if act == "drop":
        return jsonify(code="ok" if dispatch.unassign(oid, g.uid, "rider dropped") else "failed")
    if act == "issue":
        text = str(d.get("text") or "").strip()[:500]
        if not text:
            return jsonify(code="bad")
        tid = db.insert("tickets", user_id=g.uid, order_id=oid, kind="rider_issue", text=text, created_at=now())
        notify.admins(f"🎫 <b>Rider issue #{tid}</b> · order #{o['code']}\n{esc(text)}", kb([btn("🛠 Open ticket", f"ad:tk:{tid}")]))
        return jsonify(code="ok")
    if act == "deliver":
        if o["status"] != "picked_up":
            return jsonify(code="not_on_way")
        if o["pin_attempts"] >= MAX_PIN_TRIES:
            return jsonify(code="locked")
        pin = str(d.get("pin") or "").strip()
        if pin and pin == o["pin"]:
            if osvc.deliver(oid, g.uid):
                return jsonify(code="ok", earned=o["rider_pay"] + o["tip"])
            return jsonify(code="failed")
        tries = o["pin_attempts"] + 1
        db.update("orders", "id", oid, pin_attempts=tries)
        if tries >= MAX_PIN_TRIES:
            db.insert("flags", user_id=g.uid, kind="pin_attempts", detail=f"order {o['code']}: {tries} wrong PINs", created_at=now())
            notify.admins(f"🚩 Rider {g.uid} entered {tries} wrong PINs on order #{o['code']}. Check with customer.")
            return jsonify(code="locked")
        return jsonify(code="wrong_pin", left=MAX_PIN_TRIES - tries)
    return jsonify(code="bad")


# ---- chat with the customer (same chat_log as the customer's app and the bot) -------
@bp.route("/api/rd/order/<int:oid>/chat", methods=["POST"])
@auth
def rd_chat(oid):
    o = mine(oid) if me() else None
    if not o:
        return jsonify(error="forbidden"), 403
    rows = db.q("SELECT * FROM chat_log WHERE order_id=? ORDER BY id DESC LIMIT 30", (oid,))[::-1]
    return jsonify(live=o["status"] in LIVE, messages=[{"mine": r["from_id"] == g.uid, "text": r["text"], "time": fmt_dt(r["created_at"])} for r in rows])


@bp.route("/api/rd/order/<int:oid>/chat/send", methods=["POST"])
@auth
def rd_chat_send(oid):
    o = mine(oid) if me() else None
    if not o:
        return jsonify(error="forbidden"), 403
    text = str(body().get("text") or "").strip()[:500]
    if not text:
        return jsonify(code="bad")
    if o["status"] not in LIVE:
        return jsonify(code="closed")
    from . import i18n
    db.insert("chat_log", order_id=oid, from_id=g.uid, to_id=o["customer_id"], text=text, created_at=now())
    lang = notify.lang_of(o["customer_id"])
    notify.push(o["customer_id"], i18n.t(lang, "chat_from", who=esc(g.user["name"] or "Rider"), code=o["code"], text=esc(text)),
                   kb([btn("↩️ Reply", f"ch:reply:{oid}")]))
    return jsonify(code="ok")
