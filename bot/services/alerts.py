"""Order alerts: how hard we push shops (and riders) to answer a new order."""
import logging

from .. import db, runtime
from ..kb import btn, kb
from ..util import now, esc
from . import notify

log = logging.getLogger("bot.alerts")

# mult scales the repeat interval; pings = messages sent per reminder; escalate = platform alert to admin earlier
LEVELS = {
    0: {"name": "Gentle", "desc": "Reminder every ~3 min, one message", "mult": 1.5, "pings": 1, "early": 0},
    1: {"name": "Normal", "desc": "Reminder every 2 min", "mult": 1.0, "pings": 1, "early": 0},
    2: {"name": "Aggressive", "desc": "Reminder every minute, urgent wording, rider offers get a nudge", "mult": 0.5, "pings": 1, "early": 1},
    3: {"name": "Maximum", "desc": "Two pings every minute, admin warned early", "mult": 0.25, "pings": 2, "early": 2},
}


def level_for(shop):
    lv = shop["alert_level"] if shop and shop["alert_level"] is not None and shop["alert_level"] >= 0 else db.setting("alert_level")
    return lv if lv in LEVELS else 1


def interval_s(shop):
    return max(0, int(db.setting("shop_alert_every_min") * 60 * LEVELS[level_for(shop)]["mult"]))


def due(order, shop, ts):
    """True when the next reminder is due (10 s of slack because cron ticks are ~60 s apart)."""
    return ts - order["last_shop_alert"] >= interval_s(shop) - 10


def reminder_text(order, shop, n):
    from . import orders
    lv = level_for(shop)
    waited = max(1, (now() - order["paid_at"]) // 60)
    left = max(0, db.setting("shop_timeout_min") - waited)
    base = orders.shop_text(order)
    if n == 0:
        return base + ("\n\n👉 <b>Please accept now — the customer is waiting.</b>" if lv >= 2 else "")
    if lv <= 1:
        return f"⏰ <b>Reminder {n}</b> — order #{order['code']} is still waiting ({waited} min).\n\n" + base
    return (f"🚨🚨 <b>ORDER #{order['code']} IS WAITING — {waited} MIN</b>\n"
            f"Accept or reject now. It will be cancelled in <b>{left} min</b>.\n\n" + base)


def send_shop_alert(order):
    """Send the first alert (shop_alerts == 1) or a reminder. Call after shop_alerts was incremented."""
    shop = db.get("shops", order["shop_id"])
    n = max(0, order["shop_alerts"] - 1)
    lv = level_for(shop)
    markup = kb([btn("✅ Accept", f"sh:acc:{order['id']}"), btn("❌ Reject", f"sh:rej:{order['id']}")])
    tg = runtime.get_tg()
    if n and order["shop_msg_id"]:  # keep the chat tidy: remove the previous reminder
        for uid in notify.shop_team(order["shop_id"]):
            try:
                tg.delete_message(uid, order["shop_msg_id"])
            except Exception:
                pass
    last_id = 0
    text = reminder_text(order, shop, n)
    for uid in notify.shop_team(order["shop_id"]):
        m = notify.to_user(uid, text, markup)
        if m:
            last_id = m.get("message_id", 0) if isinstance(m, dict) else 0
    if LEVELS[lv]["pings"] > 1 and n:
        notify.shop(order["shop_id"], f"🔔 Order #{order['code']} needs an answer NOW")
    db.update("orders", "id", order["id"], shop_msg_id=last_id)
    return True


def maybe_escalate(order, n_sent):
    """Tell the admin when a shop keeps ignoring an order (once per order)."""
    if order["shop_escalated"]:
        return
    shop = db.get("shops", order["shop_id"])
    after = max(1, db.setting("shop_escalate_after") - LEVELS[level_for(shop)]["early"])
    if n_sent >= after:
        db.update("orders", "id", order["id"], shop_escalated=1)
        notify.admins(f"📞 <b>{esc(shop['name'])}</b> has not answered order #{order['code']} after {n_sent} reminders.\n"
                      f"Call them: {esc(shop['phone'] or 'no phone saved')}",
                      kb([btn("🧾 Open", f"ad:ord:{order['id']}")]))


def nudge_rider_offers():
    """Aggressive levels: a second message when half of the offer time is gone."""
    if db.setting("alert_level") < 2:
        return
    half = now() - db.setting("offer_timeout_s") // 2
    for off in db.q("SELECT * FROM dispatch_offers WHERE status='offered' AND nudged=0 AND created_at<=?", (half,)):
        db.update("dispatch_offers", "id", off["id"], nudged=1)
        order = db.get("orders", off["order_id"])
        if not order or order["rider_id"]:
            continue
        left = max(5, off["created_at"] + db.setting("offer_timeout_s") - now())
        notify.push(off["rider_id"], f"⏳ <b>Offer for #{order['code']} expires in {left} s</b> — tap Accept!",
                       kb([btn("✅ Accept", f"rd:acc:{order['id']}"), btn("❌ Decline", f"rd:dec:{order['id']}")]))
