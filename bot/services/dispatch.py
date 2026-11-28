"""Rider dispatch: nearest free rider first, then broadcast; manual assign/unassign."""
import logging

from .. import db, runtime
from ..i18n import t
from ..kb import btn, kb, link
from ..tg import TgError
from ..util import now, esc, haversine_km, maps_link
from . import notify

log = logging.getLogger("bot.dispatch")
OPEN_STATUSES = ("preparing", "ready", "awaiting_balance")
SEQUENTIAL_OFFERS = 3


def active_count(rider_uid):
    return db.val("SELECT COUNT(*) FROM orders WHERE rider_id=? AND status IN "
                  "('preparing','ready','awaiting_balance','picked_up')", (rider_uid,), default=0)


def eligible_riders(order):
    shop = db.get("shops", order["shop_id"])
    out = []
    for r in db.q("SELECT * FROM riders WHERE status='active' AND online=1"):
        if active_count(r["user_id"]) >= db.setting("rider_max_active"):
            continue
        dist = haversine_km(r["lat"], r["lng"], shop["lat"], shop["lng"]) if r["lat"] is not None else 999
        r["dist"] = dist
        out.append(r)
    out.sort(key=lambda r: r["dist"])
    return out


def rider_kb(order, lang="en"):
    shop = db.get("shops", order["shop_id"])
    oid = order["id"]
    rows = []
    if order["status"] in ("preparing", "ready", "awaiting_balance"):
        rows.append([btn("🚚 Picked up", f"rd:pick:{oid}")])
        if shop["lat"] is not None:
            rows.append([link("🧭 Navigate to shop", maps_link(shop["lat"], shop["lng"]))])
    elif order["status"] == "picked_up":
        rows.append([btn("✅ Delivered (enter PIN)", f"rd:done:{oid}")])
        if order["lat"] is not None:
            rows.append([link("🧭 Navigate to customer", maps_link(order["lat"], order["lng"]))])
    rows.append([btn("💬 Message customer", f"ch:start:{oid}"), btn("⚠️ Report issue", f"rd:issue:{oid}")])
    if order["status"] in ("preparing", "ready", "awaiting_balance"):
        rows.append([btn("↩️ I can't deliver this", f"rd:drop:{oid}")])
    return kb(*rows)


def _offer_text(order):
    from . import orders
    return orders.rider_text(order)


def _send_offer(order, rider, broadcast):
    offer_id = db.insert("dispatch_offers", order_id=order["id"], rider_id=rider["user_id"],
                         created_at=now(), broadcast=1 if broadcast else 0)
    markup = kb([btn("✅ Accept", f"rd:acc:{order['id']}"), btn("❌ Decline", f"rd:dec:{order['id']}")])
    msg = notify.to_user(rider["user_id"], "🔔 <b>New delivery offer</b>\n" + _offer_text(order), markup)
    if msg:
        db.update("dispatch_offers", "id", offer_id, msg_id=msg["message_id"])
    db.run("UPDATE riders SET offered = offered + 1 WHERE user_id=?", (rider["user_id"],))
    return offer_id


def start(order_id):
    """Offer the order to riders. Safe to call repeatedly. Returns True if an offer is out."""
    order = db.get("orders", order_id)
    if not order or order["rider_id"] or order["status"] not in OPEN_STATUSES:
        return False
    if db.val("SELECT COUNT(*) FROM dispatch_offers WHERE order_id=? AND status='offered'", (order_id,), default=0):
        return True
    tried = {r["rider_id"] for r in db.q("SELECT rider_id FROM dispatch_offers WHERE order_id=? "
                                         "AND status IN ('declined','expired')", (order_id,))}
    cands = [r for r in eligible_riders(order) if r["user_id"] not in tried]
    seq_n = db.val("SELECT COUNT(*) FROM dispatch_offers WHERE order_id=? AND broadcast=0", (order_id,), default=0)
    if seq_n < SEQUENTIAL_OFFERS and cands:
        _send_offer(order, cands[0], broadcast=False)
        return True
    # broadcast: everyone eligible who has not declined
    cands = [r for r in eligible_riders(order) if r["user_id"] not in tried]
    if not cands:
        return False
    for r in cands:
        _send_offer(order, r, broadcast=True)
    return True


def _close_offer_message(offer, text):
    if offer.get("msg_id"):
        try:
            runtime.get_tg().edit_message_text(offer["rider_id"], offer["msg_id"], text)
        except TgError:
            pass


def accept(order_id, rider_uid):
    """Returns 'ok' | 'taken' | 'busy' | 'gone'."""
    rider = db.get("riders", rider_uid, key="user_id")
    order = db.get("orders", order_id)
    if not rider or rider["status"] != "active" or not order:
        return "gone"
    if active_count(rider_uid) >= db.setting("rider_max_active"):
        return "busy"
    cur = db.run("UPDATE orders SET rider_id=? WHERE id=? AND rider_id=0 AND status IN "
                 "('preparing','ready','awaiting_balance')", (rider_uid, order_id))
    if cur.rowcount == 0:
        return "taken"
    db.run("UPDATE riders SET accepted = accepted + 1 WHERE user_id=?", (rider_uid,))
    for off in db.q("SELECT * FROM dispatch_offers WHERE order_id=? AND status='offered'", (order_id,)):
        if off["rider_id"] == rider_uid:
            db.update("dispatch_offers", "id", off["id"], status="accepted")
        else:
            db.update("dispatch_offers", "id", off["id"], status="expired")
            _close_offer_message(off, "⌛ This delivery was taken by another rider.")
    order = db.get("orders", order_id)
    notify.push(rider_uid, "✅ <b>You got it!</b>\n" + _offer_text(order), rider_kb(order))
    lang = notify.lang_of(order["customer_id"])
    notify.push(order["customer_id"], t(lang, "n_rider_assigned", code=order["code"], rider=esc(rider["name"])),
                   kb([btn(t(lang, "btn_msg_rider"), f"ch:start:{order_id}")]))
    return "ok"


def decline(order_id, rider_uid):
    off = db.one("SELECT * FROM dispatch_offers WHERE order_id=? AND rider_id=? AND status='offered'",
                 (order_id, rider_uid))
    if off:
        db.update("dispatch_offers", "id", off["id"], status="declined")
        db.run("UPDATE riders SET declined = declined + 1 WHERE user_id=?", (rider_uid,))
    start(order_id)


def expire_stale():
    """Time out unanswered offers and move on. Called by the scheduler."""
    cutoff = now() - db.setting("offer_timeout_s")
    for off in db.q("SELECT * FROM dispatch_offers WHERE status='offered' AND created_at<?", (cutoff,)):
        db.update("dispatch_offers", "id", off["id"], status="expired")
        _close_offer_message(off, "⌛ Offer expired.")
        db.run("UPDATE riders SET declined = declined + 1 WHERE user_id=?", (off["rider_id"],))
    for o in db.q("SELECT id FROM orders WHERE rider_id=0 AND status IN ('preparing','ready') "
                  "AND dispatch_at>0 AND dispatch_at<=?", (now(),)):
        start(o["id"])


def unassign(order_id, rider_uid, reason="rider dropped"):
    """Rider (or admin) releases an order that has not been picked up yet."""
    order = db.get("orders", order_id)
    if not order or order["rider_id"] != rider_uid or order["status"] not in OPEN_STATUSES:
        return False
    db.run("UPDATE orders SET rider_id=0, rider_alert_sent=0 WHERE id=?", (order_id,))
    db.insert("dispatch_offers", order_id=order_id, rider_id=rider_uid, status="declined", created_at=now())
    notify.admins(f"↩️ Rider {rider_uid} released order #{order['code']} ({esc(reason)}). Re-dispatching.")
    start(order_id)
    return True


def assign_manual(order_id, rider_uid, admin_uid):
    order = db.get("orders", order_id)
    rider = db.get("riders", rider_uid, key="user_id")
    if not order or not rider or order["status"] not in OPEN_STATUSES + ("picked_up",):
        return False
    old = order["rider_id"]
    db.run("UPDATE orders SET rider_id=?, rider_alert_sent=0 WHERE id=?", (rider_uid, order_id))
    for off in db.q("SELECT * FROM dispatch_offers WHERE order_id=? AND status='offered'", (order_id,)):
        db.update("dispatch_offers", "id", off["id"], status="expired")
        _close_offer_message(off, "⌛ This delivery was assigned to another rider.")
    order = db.get("orders", order_id)
    if old and old != rider_uid:
        notify.push(old, f"ℹ️ Order #{order['code']} was reassigned to another rider.")
    notify.push(rider_uid, "📌 <b>Assigned by admin</b>\n" + _offer_text(order), rider_kb(order))
    lang = notify.lang_of(order["customer_id"])
    notify.push(order["customer_id"], t(lang, "n_rider_assigned", code=order["code"], rider=esc(rider["name"])))
    db.audit(admin_uid, "assign_rider", f"{order['code']} -> {rider_uid}")
    return True
