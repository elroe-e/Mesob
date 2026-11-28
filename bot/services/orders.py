"""Order engine: quotes, creation, status transitions, refunds, delivery settlement."""
import logging

from .. import db
from ..i18n import t
from ..kb import btn, kb, link
from ..util import (now, ceil5, esc, money, fmt_dt, maps_link, gen_pin, ts_from_eat, eat_dt, stars, avg)
from . import cart, fees, ledger, notify, promos, stock, wallet

log = logging.getLogger("bot.orders")

PRE_ACCEPT = ("awaiting_payment", "payment_review", "awaiting_shop")
ACTIVE = ("awaiting_payment", "payment_review", "awaiting_shop", "preparing", "awaiting_balance", "ready", "picked_up")


# ----------------------------------------------------------------------------
# Scheduling slots
# ----------------------------------------------------------------------------
def earliest_ts(cs):
    lead_h = max([l["lead_hours"] for l in cs["lines"]] + [0])
    return now() + max(db.setting("lead_minutes") * 60, lead_h * 3600)


def needs_schedule(cs):
    """True if some item has a lead time longer than the normal ASAP window."""
    return max([l["lead_hours"] for l in cs["lines"]] + [0]) > 0


def slots(cs, days=3):
    """Hourly delivery slots (epoch) in Ethiopia time for the next few days."""
    shop = cs["shop"]
    if not shop or not cs["lines"]:
        return []
    first = earliest_ts(cs)
    out = []
    base = eat_dt()
    from datetime import timedelta
    from ..util import in_window
    for off in range(days):
        d = base + timedelta(days=off)
        for hour in range(db.setting("open_hour"), db.setting("close_hour")):
            ts = ts_from_eat(d.year, d.month, d.day, hour, 0)
            if ts < first:
                continue
            if not in_window(shop["open_time"], shop["close_time"], ts):
                continue
            out.append(ts)
    return out


# ----------------------------------------------------------------------------
# Quote
# ----------------------------------------------------------------------------
def quote(uid, cs, lat, lng, promo_code="", use_wallet=False, use_points=False, tip=0):
    shop, subtotal = cs["shop"], cs["subtotal"]
    q = {"errors": [], "subtotal": subtotal, "promo_error": "", "promo_code": ""}
    dist = fees.distance_km(shop, lat, lng)
    fi = fees.fee_info(dist, lat, lng)
    fee = fi["fee"]
    q["fee_zone"], q["fee_peak"] = fi["zone"], fi["peak"]
    if not fees.in_range(dist):
        q["errors"].append("too_far")
    discount, first_disc = 0, 0
    code = (promo_code or "").strip().upper()
    if code:
        ok, d, err = promos.validate(code, uid, shop["id"], subtotal, fee)
        if ok:
            discount = d
            q["promo_code"] = code
        else:
            q["promo_error"] = err
            code = ""
    if not code and db.setting("first_order_discount") and promos.is_first_order(uid):
        first_disc = min(db.setting("first_order_discount"), subtotal)
        discount = first_disc
    gross = max(0, subtotal + fee - discount + int(tip))
    wallet_used = min(wallet.balance(uid), gross) if use_wallet else 0
    rem = gross - wallet_used
    points_used = 0
    if use_points and rem > 0:
        birr = min(wallet.points_value_birr(wallet.points(uid)), rem)
        points_used = birr * max(1, db.setting("points_per_birr"))
        rem -= birr
    total = max(0, rem)
    dep_base = 0
    if shop["deposit_enabled"]:
        dep_base = sum(int(l["line_total"] * l["deposit_pct"] / 100) for l in cs["lines"] if l["deposit_pct"])
    deposit = min(total, ceil5(dep_base)) if dep_base > 0 else total
    commission_pct = shop["commission_pct"] if shop["commission_pct"] is not None else db.setting("default_commission_pct")
    q.update({
        "distance_km": dist, "fee": fee, "discount": discount, "first_discount": first_disc,
        "tip": int(tip), "gross": gross, "wallet_used": wallet_used, "points_used": points_used,
        "total": total, "deposit": deposit, "balance": total - deposit,
        "commission_pct": commission_pct,
        "commission_amt": int(round(subtotal * commission_pct / 100.0)),
        "rider_pay": int(round(fee * db.setting("rider_share_pct") / 100.0)),
    })
    return q


# ----------------------------------------------------------------------------
# Creation
# ----------------------------------------------------------------------------
def create_order(uid, data):
    """data: lat,lng,landmark,phone,promo,use_wallet,use_points,tip,scheduled_for.
    Returns (code, payload): ('ok', order) or ('error', error_key[, detail])."""
    cs = cart.summary(uid)
    if not cs["lines"] or not cs["shop"]:
        return "empty", None
    shop = cs["shop"]
    scheduled = int(data.get("scheduled_for") or 0)
    ok, reason = stock.shop_state(shop, scheduled=bool(scheduled))
    if not ok:
        return f"shop_{reason}", None
    problems = cart.validate(uid)
    if problems:
        return "unavailable", problems
    if cs["subtotal"] < shop["min_order"]:
        return "min_order", shop["min_order"]
    if needs_schedule(cs) and not scheduled:
        return "needs_schedule", None
    if scheduled and scheduled < earliest_ts(cs) - 60:
        return "slot_gone", None
    q = quote(uid, cs, data["lat"], data["lng"], data.get("promo", ""), data.get("use_wallet", False),
              data.get("use_points", False), data.get("tip", 0))
    if q["errors"]:
        return q["errors"][0], q
    try:
        return _place(uid, data, cs, shop, q)
    except _Retry as e:
        return e.key, None


class _Retry(Exception):
    """Something changed between the quote and the booking (a double tap, a promo that just ran out)."""
    def __init__(self, key):
        super().__init__(key)
        self.key = key


def _place(uid, data, cs, shop, q):
    scheduled = int(data.get("scheduled_for") or 0)
    alerts = []
    sig = lambda c: sorted((l["item_id"], l["qty"], l["variant_name"]) for l in c["lines"])  # noqa: E731
    with db.tx():
        if sig(cart.summary(uid)) != sig(cs):  # a double tap: the first request already took this cart
            raise _Retry("empty")
        if q["wallet_used"] and not wallet.debit(uid, q["wallet_used"], "order_use"):
            raise _Retry("retry")
        if q["points_used"]:
            wallet.add_points(uid, -q["points_used"], "order_use")
        oid = db.insert(
            "orders", customer_id=uid, shop_id=shop["id"], status="awaiting_payment",
            subtotal=cs["subtotal"], delivery_fee=q["fee"], discount=q["discount"], tip=q["tip"],
            wallet_used=q["wallet_used"], points_used=q["points_used"], total=q["total"],
            deposit_amount=q["deposit"], balance_due=q["balance"], promo_code=q["promo_code"],
            lat=data["lat"], lng=data["lng"], landmark=data.get("landmark", ""), phone=data.get("phone", ""),
            note=cs["note"], pin=gen_pin(), distance_km=q["distance_km"], scheduled_for=scheduled,
            created_at=now(), commission_pct=q["commission_pct"], commission_amt=q["commission_amt"],
            rider_pay=q["rider_pay"])
        db.update("orders", "id", oid, code=str(1000 + oid))
        for l in cs["lines"]:
            db.insert("order_items", order_id=oid, item_id=l["item_id"], name=l["name"],
                      variant_name=l["variant_name"], unit_price=l["unit_price"], qty=l["qty"], note=l["line_note"])
        if q["promo_code"] and not promos.record_use(q["promo_code"], uid, oid):
            raise _Retry("promo_used")
        try:
            alerts = stock.reserve(oid)
        except stock.OutOfStock:
            raise _Retry("unavailable")
        cart.clear(uid)
    stock.send_alerts(alerts)
    order = db.get("orders", oid)
    if order["deposit_amount"] <= 0:
        mark_paid(oid)  # fully covered by credit
        order = db.get("orders", oid)
    return "ok", order


# ----------------------------------------------------------------------------
# Text builders
# ----------------------------------------------------------------------------
def item_lines(order_id, with_price=True):
    out = []
    for r in db.q("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_id,)):
        v = f" ({esc(r['variant_name'])})" if r["variant_name"] else ""
        price = f" — {r['unit_price'] * r['qty']}" if with_price else ""
        out.append(f"• {r['qty']}× {esc(r['name'])}{v}{price}")
        if r["note"]:
            out.append(f"   <i>📝 {esc(r['note'])}</i>")
    return "\n".join(out)


STEPS = ["paid", "accepted", "preparing", "onway", "delivered"]


def progress_index(order):
    st = order["status"]
    if st in ("awaiting_payment", "payment_review"):
        return 0
    if st == "awaiting_shop":
        return 1
    if st in ("preparing", "awaiting_balance", "ready"):
        return 2
    if st == "picked_up":
        return 3
    return 5


def progress_text(order, lang="en"):
    """Visual tracker, e.g.  ✅ Paid ▸ ✅ Accepted ▸ 👨‍🍳 Preparing ▸ ⚪ On the way ▸ ⚪ Delivered"""
    if order["status"] == "cancelled":
        return ""
    idx = progress_index(order)
    icons = ["💳", "🧾", "👨‍🍳", "🛵", "🎉"]
    done = idx
    rows = []
    for i, key in enumerate(STEPS):
        label = t(lang, "step_" + key)
        if i < done:
            rows.append(f"✅ {label}")
        elif i == done:
            rows.append(f"{icons[i]} <b>{label}</b> ◀")
        else:
            rows.append(f"⚪ {label}")
    bar = "".join("🟩" if i < done else ("🟨" if i == done else "⬜") for i in range(len(STEPS)))
    return bar + "\n" + "\n".join(rows)


def status_label(status, lang="en"):
    return t(lang, f"st_{status}")


def customer_text(order, lang):
    shop = db.get("shops", order["shop_id"])
    lines = [f"🧾 <b>#{order['code']}</b> · {esc(shop['name'])}", status_label(order["status"], lang)]
    prog = progress_text(order, lang)
    if prog:
        lines += ["", prog]
    lines += ["━━━━━━━━━━━━", item_lines(order["id"])]
    lines.append("━━━━━━━━━━━━")
    lines.append(f"{t(lang, 'l_subtotal')}: {money(order['subtotal'], lang)}")
    lines.append(f"{t(lang, 'l_delivery')}: {money(order['delivery_fee'], lang)}")
    if order["discount"]:
        lines.append(f"{t(lang, 'l_discount')}: −{money(order['discount'], lang)}")
    if order["tip"]:
        lines.append(f"{t(lang, 'l_tip')}: {money(order['tip'], lang)}")
    if order["wallet_used"]:
        lines.append(f"{t(lang, 'l_wallet')}: −{money(order['wallet_used'], lang)}")
    if order["points_used"]:
        lines.append(f"{t(lang, 'l_points')}: −{wallet.points_value_birr(order['points_used'])}")
    lines.append(f"<b>{t(lang, 'l_total')}: {money(order['total'], lang)}</b>")
    if order["balance_due"]:
        lines.append(t(lang, "l_deposit_split", dep=money(order["deposit_amount"], lang),
                       bal=money(order["balance_due"], lang)))
    if order["scheduled_for"]:
        lines.append(f"🗓 {t(lang, 'l_scheduled')}: {fmt_dt(order['scheduled_for'], lang)}")
    if order["status"] in ("preparing", "awaiting_balance", "ready", "picked_up") and order["pin"]:
        lines.append(f"🔐 {t(lang, 'l_pin')}: <b>{order['pin']}</b>")
    return "\n".join(lines)


def shop_text(order):
    cust = db.get("users", order["customer_id"])
    lines = [f"🔔 <b>New order #{order['code']}</b>",
             item_lines(order["id"]), "",
             f"Subtotal: <b>{order['subtotal']}</b> birr · your share after {order['commission_pct']:g}% commission: "
             f"<b>{order['subtotal'] - order['commission_amt']}</b>"]
    if order["scheduled_for"]:
        lines.append(f"🗓 <b>Scheduled for {fmt_dt(order['scheduled_for'])}</b>")
    if order["note"]:
        lines.append(f"📝 Order note: {esc(order['note'])}")
    lines.append(f"👤 {esc((cust or {}).get('name', ''))} · 📍 {order['distance_km']:.1f} km")
    if order["balance_due"]:
        lines.append(f"💳 Deposit paid; balance {order['balance_due']} birr due when ready.")
    return "\n".join(lines)


def rider_text(order):
    shop = db.get("shops", order["shop_id"])
    lines = [f"🛵 <b>Delivery #{order['code']}</b>",
             f"🏪 Pickup: <b>{esc(shop['name'])}</b> {esc(shop['address_note'] or '')}",
             f"📍 Drop-off: {esc(order['landmark'] or 'see map')} · {order['distance_km']:.1f} km",
             f"💵 You earn: <b>{order['rider_pay'] + order['tip']} birr</b>"
             + (f" (incl. {order['tip']} tip)" if order["tip"] else "")]
    if order["status"] in ("preparing",):
        lines.append(f"⏱ Order ready in ~{max(0, order['prep_minutes'])} min")
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Transitions
# ----------------------------------------------------------------------------
def set_status(order_id, status, **extra):
    db.update("orders", "id", order_id, status=status, **extra)


ALL_STATUSES = ("awaiting_payment", "payment_review", "awaiting_shop", "preparing", "awaiting_balance", "ready", "picked_up",
                "cancelled", "delivered")


def claim(order_id, from_statuses, status, **extra):
    """Atomic status change: only ONE caller wins when two taps/requests race. Returns True for the winner."""
    if isinstance(from_statuses, str):
        from_statuses = (from_statuses,)
    sets = ", ".join(["status=?"] + [f"{k}=?" for k in extra])
    marks = ", ".join("?" for _ in from_statuses)
    cur = db.run(f"UPDATE orders SET {sets} WHERE id=? AND status IN ({marks})",
                 (status, *extra.values(), order_id, *from_statuses))
    return cur.rowcount == 1


def mark_paid(order_id):
    order = db.get("orders", order_id)
    if not order or order["status"] not in ("awaiting_payment", "payment_review"):
        return
    if not claim(order_id, ("awaiting_payment", "payment_review"), "awaiting_shop", paid_at=now(), last_shop_alert=now(), shop_alerts=1):
        return
    order = db.get("orders", order_id)
    notify_shop_new(order)
    notify.key_to_user(order["customer_id"], "n_payment_ok", code=order["code"])


def notify_shop_new(order):
    from . import alerts
    alerts.send_shop_alert(order)


def shop_accept(order_id, prep_minutes, by_uid=0):
    order = db.get("orders", order_id)
    if not order or order["status"] != "awaiting_shop":
        return False
    shop = db.get("shops", order["shop_id"])
    extra = shop["busy_extra_min"] if shop["busy_extra_min"] else 0
    prep = int(prep_minutes) + extra
    eta = fees.eta_minutes(order["distance_km"])
    ts = now()
    if order["scheduled_for"]:
        promised = order["scheduled_for"]
        dispatch_at = max(ts, promised - (eta + 10) * 60)
    else:
        promised = ts + (prep + eta) * 60
        dispatch_at = ts + max(0, prep - 10) * 60
    if not claim(order_id, "awaiting_shop", "preparing", accepted_at=ts, prep_minutes=prep, dispatch_at=dispatch_at, promised_at=promised):
        return False
    order = db.get("orders", order_id)
    notify.key_to_user(order["customer_id"], "n_accepted", code=order["code"], shop=esc(shop["name"]),
                       minutes=prep + eta,
                       kb=kb([btn(t(notify.lang_of(order["customer_id"]), "btn_track"), f"o:view:{order_id}")]))
    from . import dispatch
    if dispatch_at <= ts:
        dispatch.start(order_id)
    return True


def shop_reject(order_id, reason, by_uid=0):
    order = db.get("orders", order_id)
    if not order or order["status"] != "awaiting_shop":
        return False
    cancel(order_id, reason or "Shop could not take the order", by="shop", rejected=True)
    return True


def shop_ready(order_id, by_uid=0):
    order = db.get("orders", order_id)
    if not order or order["status"] != "preparing":
        return False
    shop = db.get("shops", order["shop_id"])
    if order["balance_due"] > 0:
        if not claim(order_id, "preparing", "awaiting_balance", ready_at=now(), dispatch_at=0):
            return False
        lang = notify.lang_of(order["customer_id"])
        notify.push(order["customer_id"],
                       t(lang, "n_ready_balance", code=order["code"], amount=money(order["balance_due"], lang)),
                       kb([btn(t(lang, "btn_pay_balance"), f"pay:bal:{order_id}")]))
        return True
    if not claim(order_id, "preparing", "ready", ready_at=now()):
        return False
    order = db.get("orders", order_id)
    if order["rider_id"]:
        notify.push(order["rider_id"], f"✅ Order #{order['code']} is READY at {esc(shop['name'])}. Please pick it up.")
    else:
        from . import dispatch
        dispatch.start(order_id)
    return True


def balance_paid(order_id):
    order = db.get("orders", order_id)
    if not order or order["status"] != "awaiting_balance":
        return
    if not claim(order_id, "awaiting_balance", "ready", balance_due=0):
        return
    order = db.get("orders", order_id)
    if order["rider_id"]:
        notify.push(order["rider_id"], f"✅ Order #{order['code']} is READY. Balance paid. Pick it up.")
    else:
        from . import dispatch
        dispatch.start(order_id)


def rider_pickup(order_id, rider_uid):
    order = db.get("orders", order_id)
    if not order or order["rider_id"] != rider_uid:
        return "not_yours"
    if order["status"] == "awaiting_balance" or order["balance_due"] > 0:
        return "balance"
    if order["status"] not in ("preparing", "ready"):
        return "bad_status"
    if not claim(order_id, ("preparing", "ready"), "picked_up", picked_at=now()):
        return "bad_status"
    order = db.get("orders", order_id)
    lang = notify.lang_of(order["customer_id"])
    rider = db.get("riders", rider_uid, key="user_id")
    notify.push(order["customer_id"],
                   t(lang, "n_picked", code=order["code"], pin=order["pin"], rider=esc(rider["name"])),
                   kb([btn(t(lang, "btn_msg_rider"), f"ch:start:{order_id}")]))
    from . import tracking
    tracking.start(order_id)
    return "ok"


def deliver(order_id, by_uid=0):
    order = db.get("orders", order_id)
    if not order or order["status"] != "picked_up":
        return False
    ts = now()
    late = bool(order["promised_at"] and ts > order["promised_at"] + db.setting("late_grace_min") * 60)
    if not claim(order_id, "picked_up", "delivered", delivered_at=ts, late_flag=1 if late else order["late_flag"]):
        return False
    order = db.get("orders", order_id)
    ledger.record_delivery(order)
    # loyalty
    pts = (order["subtotal"] // 10) * db.setting("points_per_10birr")
    if pts:
        wallet.add_points(order["customer_id"], pts, "earned", ref=order["code"])
    if order["rider_id"]:
        db.run("UPDATE riders SET delivered = delivered + 1, late_count = late_count + ? WHERE user_id=?",
               (1 if late else 0, order["rider_id"]))
    wallet.reward_referral_if_due(order)
    from . import tracking
    tracking.stop(order_id)
    lang = notify.lang_of(order["customer_id"])
    notify.push(order["customer_id"], t(lang, "n_delivered", code=order["code"], pts=pts),
                   kb([btn(t(lang, "btn_rate"), f"rt:start:{order_id}")],
                      [btn(t(lang, "btn_remind"), f"o:remind:{order_id}"),
                       btn(t(lang, "btn_reorder"), f"o:reorder:{order_id}")]))
    shop = db.get("shops", order["shop_id"])
    notify.shop(order["shop_id"], f"✅ Order #{order['code']} was delivered. Earned: {order['subtotal'] - order['commission_amt']} birr.")
    return True


# ----------------------------------------------------------------------------
# Cancellation & refunds
# ----------------------------------------------------------------------------
def paid_amount(order_id):
    return db.val("SELECT COALESCE(SUM(amount),0) FROM payments WHERE order_id=? AND status='approved'",
                  (order_id,), default=0)


def cancel(order_id, reason, by="system", rejected=False, customer_initiated=False):
    order = db.get("orders", order_id)
    if not order or order["status"] in ("cancelled", "delivered"):
        return False
    uid = order["customer_id"]
    if not claim(order_id, tuple(x for x in ALL_STATUSES if x not in ("cancelled", "delivered")), "cancelled",
                 cancelled_at=now(), cancel_reason=reason[:200]):
        return False
    stock.release(order_id)
    promos.release_use(order_id)
    db.run("UPDATE dispatch_offers SET status='expired' WHERE order_id=? AND status='offered'", (order_id,))
    refund_note = ""
    if order["wallet_used"]:
        wallet.credit(uid, order["wallet_used"], "refund_wallet", ref=order["code"])
    if order["points_used"]:
        wallet.add_points(uid, order["points_used"], "refund_points", ref=order["code"])
    paid = paid_amount(order_id)
    if paid > 0:
        if db.setting("refund_to_wallet"):
            wallet.credit(uid, paid, "refund_cash", ref=order["code"])
            refund_note = f"refund {paid} to wallet"
        else:
            refund_note = f"MANUAL refund needed: {paid} birr"
            notify.admins(f"💸 <b>Manual refund needed</b> for order #{order['code']}: {paid} birr to customer "
                          f"{uid}. Mark done in Admin > Orders.")
        db.update("orders", "id", order_id, refunded=paid)
    # payments still pending are void
    db.run("UPDATE payments SET status='void' WHERE order_id=? AND status='pending'", (order_id,))
    lang = notify.lang_of(uid)
    extra = t(lang, "n_refund_wallet", amount=money(paid + order["wallet_used"], lang)) \
        if (paid or order["wallet_used"]) and db.setting("refund_to_wallet") else ""
    key = "n_rejected" if rejected else "n_cancelled"
    shop = db.get("shops", order["shop_id"])
    notify.push(uid, t(lang, key, code=order["code"], shop=esc(shop["name"]), reason=esc(reason), extra=extra),
                   kb([btn(t(lang, "btn_home"), "m:home")]))
    if order["rider_id"]:
        notify.push(order["rider_id"], f"❌ Order #{order['code']} was cancelled. You are free for the next delivery.")
    if by != "shop" and order["status"] not in ("awaiting_payment",):
        notify.shop(order["shop_id"], f"❌ Order #{order['code']} was cancelled ({esc(reason)}).")
    if customer_initiated:
        db.run("UPDATE users SET cancels = cancels + 1 WHERE id=?", (uid,))
        recent = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=? AND status='cancelled' AND cancelled_at>?",
                        (uid, now() - 7 * 86400), default=0)
        if recent >= db.setting("cancel_flag_threshold"):
            db.insert("flags", user_id=uid, kind="many_cancels", detail=f"{recent} cancels in 7 days", created_at=now())
            notify.admins(f"🚩 Customer {uid} cancelled {recent} orders in 7 days.")
    db.audit(0, "order_cancel", f"{order['code']} by {by}: {reason}")
    return True
