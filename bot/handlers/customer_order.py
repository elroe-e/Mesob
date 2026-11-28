"""Customer: checkout, payment, order tracking, cancel, reorder, reminders, ratings, chat, wallet, support."""
import json

from .. import config, db, i18n
from ..core import cb, state, hook, rider_of
from ..kb import btn, kb, link, reply_kb, loc_btn, contact_btn, REMOVE, back_home, nav_row, stars_row
from ..services import cart, orders as osvc, payments, ratings, wallet, promos, notify, stock
from ..util import esc, money, fmt_dt, fmt_date, now, paginate, eat_dt, maps_link
from .customer_browse import show_home, cart_text_and_kb

i18n.add({
    "co_empty": {"en": "Your cart is empty.", "am": "ጋሪዎ ባዶ ነው።"},
    "co_ask_loc": {
        "en": "📍 Where should we deliver? Send your location (tap the button) or pick a saved address.",
        "am": "📍 የት እናድርስ? አካባቢዎን ይላኩ (ቁልፉን ይንኩ) ወይም የተቀመጠ አድራሻ ይምረጡ።"},
    "btn_send_loc": {"en": "📍 Send my location", "am": "📍 አካባቢዬን ላክ"},
    "btn_send_phone": {"en": "📱 Share my number", "am": "📱 ቁጥሬን አጋራ"},
    "co_ask_landmark": {
        "en": "🏠 Add a landmark or directions for the rider (e.g. “blue gate behind Total station”).",
        "am": "🏠 ለአሽከርካሪው የአካባቢ ምልክት ይጻፉ (ለምሳሌ “ከቶታል ጀርባ ሰማያዊ በር”)።"},
    "co_ask_phone": {"en": "📱 Phone number for the rider to reach you:", "am": "📱 አሽከርካሪው የሚደውልበት ስልክ ቁጥር፦"},
    "co_bad_phone": {"en": "Please send a valid phone number, e.g. 0911223344.", "am": "እባክዎ ትክክለኛ ስልክ ቁጥር ይላኩ፣ ለምሳሌ 0911223344።"},
    "co_too_far": {"en": "😔 Sorry, that location is too far for delivery (max {km} km).", "am": "😔 ይቅርታ፣ ይህ አካባቢ ከማድረሻ ክልል ውጭ ነው (ከፍተኛ {km} ኪ.ሜ)።"},
    "co_when": {"en": "🕒 When do you want it?", "am": "🕒 መቼ ይፈልጋሉ?"},
    "btn_asap": {"en": "⚡ As soon as possible", "am": "⚡ በተቻለ ፍጥነት"},
    "btn_schedule": {"en": "🗓 Schedule for later", "am": "🗓 በኋላ ሰዓት ይያዝ"},
    "co_pick_slot": {"en": "Pick a delivery time (Ethiopian clock):", "am": "የማድረሻ ሰዓት ይምረጡ (በኢትዮጵያ ሰዓት)፦"},
    "co_no_slots": {"en": "No time slots available. Try again later.", "am": "ምንም ክፍት ሰዓት የለም። ቆይተው ይሞክሩ።"},
    "co_needs_schedule": {"en": "ℹ️ Some items need advance notice, so please pick a delivery time.",
                          "am": "ℹ️ አንዳንድ እቃዎች ቀድመው መታዘዝ ስላለባቸው የማድረሻ ሰዓት ይምረጡ።"},
    "co_summary": {"en": "🧾 <b>Order summary</b> · {shop}", "am": "🧾 <b>የትዕዛዝ ማጠቃለያ</b> · {shop}"},
    "co_dist": {"en": "📏 Distance ≈ {km} km", "am": "📏 ርቀት ≈ {km} ኪ.ሜ"},
    "co_promo_ok": {"en": "🏷 Promo {code} applied", "am": "🏷 ኮድ {code} ተተግብሯል"},
    "co_first": {"en": "🎉 First-order discount applied", "am": "🎉 የመጀመሪያ ትዕዛዝ ቅናሽ ተተግብሯል"},
    "btn_promo": {"en": "🏷 Promo code", "am": "🏷 የቅናሽ ኮድ"},
    "btn_use_wallet": {"en": "💰 Use wallet ({n})", "am": "💰 ቦርሳ ተጠቀም ({n})"},
    "btn_use_points": {"en": "⭐ Use points ({n})", "am": "⭐ ነጥብ ተጠቀም ({n})"},
    "btn_tip": {"en": "🙏 Tip rider", "am": "🙏 ለአሽከርካሪ ጉርሻ"},
    "btn_place": {"en": "✅ Place order", "am": "✅ ትዕዛዝ አስገባ"},
    "co_ask_promo": {"en": "Type your promo code:", "am": "የቅናሽ ኮድዎን ይጻፉ፦"},
    "co_promo_bad": {"en": "❌ {why}", "am": "❌ {why}"},
    "promo_invalid": {"en": "Invalid code", "am": "ልክ ያልሆነ ኮድ"},
    "promo_expired": {"en": "This code has expired", "am": "ይህ ኮድ ጊዜው አልፏል"},
    "promo_used": {"en": "You already used this code", "am": "ይህን ኮድ ቀድሞ ተጠቅመዋል"},
    "promo_min": {"en": "Order is below the minimum for this code", "am": "ትዕዛዙ ለዚህ ኮድ ከሚያስፈልገው ዝቅተኛ ያነሰ ነው"},
    "promo_first": {"en": "This code is for first orders only", "am": "ይህ ኮድ ለመጀመሪያ ትዕዛዝ ብቻ ነው"},
    "promo_shop": {"en": "This code is for another shop", "am": "ይህ ኮድ ለሌላ ሱቅ ነው"},
    "promo_limit": {"en": "This code has reached its limit", "am": "ይህ ኮድ ከገደቡ ደርሷል"},
    "co_tip_pick": {"en": "Choose a tip for your rider:", "am": "ለአሽከርካሪዎ ጉርሻ ይምረጡ፦"},
    "co_err_shop": {"en": "😔 This shop can't take orders right now. Try scheduling or come back later.",
                    "am": "😔 ይህ ሱቅ አሁን ትዕዛዝ መቀበል አይችልም። ቆይተው ይሞክሩ።"},
    "co_err_unavail": {"en": "Some items changed. Please check your cart.", "am": "አንዳንድ እቃዎች ተቀይረዋል። ጋሪዎን ይመልከቱ።"},
    "co_err_min": {"en": "Minimum order is {n}.", "am": "ዝቅተኛ ትዕዛዝ {n} ነው።"},
    "co_err_slot": {"en": "That time slot is no longer available. Pick another.", "am": "ያ ሰዓት አይገኝም። ሌላ ይምረጡ።"},
    "pay_instr": {
        "en": "✅ Order <b>#{code}</b> created!\n\n💳 Please pay <b>{amount}</b> and send the screenshot here.\n\n{info}\n\nPay within {mins} min or the order is cancelled.",
        "am": "✅ ትዕዛዝ <b>#{code}</b> ተፈጥሯል!\n\n💳 እባክዎ <b>{amount}</b> ከፍለው ስክሪንሾቱን እዚህ ይላኩ።\n\n{info}\n\nበ{mins} ደቂቃ ውስጥ ካልከፈሉ ትዕዛዙ ይሰረዛል።"},
    "pay_instr_bal": {
        "en": "💳 Please pay the balance <b>{amount}</b> for order #{code} and send the screenshot.\n\n{info}",
        "am": "💳 ለትዕዛዝ #{code} ቀሪውን <b>{amount}</b> ከፍለው ስክሪንሾቱን ይላኩ።\n\n{info}"},
    "pay_send_now": {"en": "📸 Send the payment screenshot now (as a photo). /cancel to stop.",
                     "am": "📸 የክፍያ ስክሪንሾቱን አሁን ይላኩ (እንደ ፎቶ)። ለማቆም /cancel"},
    "pay_need_photo": {"en": "Please send the screenshot as a photo.", "am": "እባክዎ ስክሪንሾቱን እንደ ፎቶ ይላኩ።"},
    "pay_got": {"en": "📨 Screenshot received. We'll confirm your payment shortly.", "am": "📨 ስክሪንሾት ደርሶናል። ክፍያዎን በቅርቡ እናረጋግጣለን።"},
    "pay_nothing": {"en": "No payment is needed for this order.", "am": "ለዚህ ትዕዛዝ ክፍያ አያስፈልግም።"},
    "btn_cancel_order": {"en": "🚫 Cancel order", "am": "🚫 ትዕዛዝ ሰርዝ"},
    "btn_problem": {"en": "⚠️ Report a problem", "am": "⚠️ ችግር አሳውቅ"},
    "btn_rider_where": {"en": "📍 Where is my rider?", "am": "📍 አሽከርካሪዬ የት ነው?"},
    "orders_title": {"en": "📦 <b>Your orders</b>", "am": "📦 <b>ትዕዛዞችዎ</b>"},
    "orders_none": {"en": "No orders yet.", "am": "እስካሁን ትዕዛዝ የለም።"},
    "cancel_q": {"en": "Cancel order #{code}?", "am": "ትዕዛዝ #{code} ይሰረዝ?"},
    "cancel_late": {"en": "The shop already accepted this order. Use “Report a problem”.",
                    "am": "ሱቁ ትዕዛዙን ተቀብሏል። “ችግር አሳውቅ” ይጠቀሙ።"},
    "cancelled_by_you": {"en": "Cancelled by you", "am": "በእርስዎ ተሰርዟል"},
    "reorder_done": {"en": "🔁 Items added to your cart (unavailable ones skipped).", "am": "🔁 እቃዎች ወደ ጋሪዎ ተጨምረዋል (የሌሉ ተዘለዋል)።"},
    "remind_set": {"en": "🔔 We'll remind you around this date next year!", "am": "🔔 በሚቀጥለው ዓመት በዚህ ቀን አካባቢ እናስታውስዎታለን!"},
    "rate_shop": {"en": "⭐ How was <b>{shop}</b>?", "am": "⭐ <b>{shop}</b> እንዴት ነበር?"},
    "rate_rider": {"en": "🛵 How was your rider?", "am": "🛵 አሽከርካሪው እንዴት ነበር?"},
    "rate_comment": {"en": "Thanks! Add a short comment, or skip.", "am": "አመሰግናለሁ! አጭር አስተያየት ይጻፉ ወይም ይዝለሉ።"},
    "rate_thanks": {"en": "🙏 Thank you for your feedback!", "am": "🙏 ለአስተያየትዎ እናመሰግናለን!"},
    "chat_on": {"en": "💬 Chat with {who} is on. Type your message. Tap Stop to end.",
                "am": "💬 ከ{who} ጋር ውይይት ተጀምሯል። መልዕክትዎን ይጻፉ። ለማቆም Stop ይንኩ።"},
    "chat_off": {"en": "Chat ended.", "am": "ውይይቱ ተጠናቅቋል።"},
    "chat_from": {"en": "💬 <b>{who}</b> (order #{code}):\n{text}", "am": "💬 <b>{who}</b> (ትዕዛዝ #{code})፦\n{text}"},
    "chat_sent": {"en": "✓ Sent", "am": "✓ ተልኳል"},
    "chat_none": {"en": "No one to chat with yet.", "am": "ለመወያየት ገና ማንም የለም።"},
    "who_rider": {"en": "your rider", "am": "አሽከርካሪዎ"},
    "who_customer": {"en": "customer", "am": "ደንበኛ"},
    "btn_stop": {"en": "⏹ Stop", "am": "⏹ አቁም"},
    "wallet_title": {
        "en": "💰 <b>Wallet</b>\nCredit: <b>{bal}</b>\nPoints: <b>{pts}</b> (= {pv})\n\n🎁 <b>Invite friends</b>: you both get credit after their first delivered order.\nYour link:\n{url}",
        "am": "💰 <b>ቦርሳ</b>\nቀሪ ሂሳብ፦ <b>{bal}</b>\nነጥብ፦ <b>{pts}</b> (= {pv})\n\n🎁 <b>ጓደኞችን ይጋብዙ</b>፦ የመጀመሪያ ትዕዛዛቸው ሲደርስ ሁለታችሁም ክሬዲት ታገኛላችሁ።\nአገናኝዎ፦\n{url}"},
    "btn_invite": {"en": "📤 Invite friends", "am": "📤 ጓደኞችን ጋብዝ"},
    "btn_history": {"en": "🧾 History", "am": "🧾 ታሪክ"},
    "invite_text": {"en": "Order food & more with {brand} 🍽 Use my link and get a gift:", "am": "በ{brand} ምግብና ሌሎችንም ይዘዙ 🍽 የእኔን አገናኝ ተጠቅመው ስጦታ ያግኙ፦"},
    "wallet_hist_none": {"en": "No wallet activity yet.", "am": "እስካሁን የቦርሳ እንቅስቃሴ የለም።"},
    "prob_pick": {"en": "What went wrong?", "am": "ምን ችግር ተፈጠረ?"},
    "prob_late": {"en": "⏰ Late", "am": "⏰ ዘገየ"},
    "prob_wrong": {"en": "❌ Wrong / missing item", "am": "❌ የተሳሳተ / የጎደለ እቃ"},
    "prob_quality": {"en": "👎 Quality issue", "am": "👎 የጥራት ችግር"},
    "prob_rider": {"en": "🛵 Rider issue", "am": "🛵 የአሽከርካሪ ችግር"},
    "prob_other": {"en": "❓ Other", "am": "❓ ሌላ"},
    "prob_text": {"en": "Describe the problem (you can attach a photo too). /cancel to stop.",
                  "am": "ችግሩን ይግለጹ (ፎቶም ማያያዝ ይችላሉ)። ለማቆም /cancel"},
    "prob_done": {"en": "🙏 We received your report (#{id}). Support will contact you soon.",
                  "am": "🙏 ሪፖርትዎ ደርሶናል (#{id})። ድጋፍ በቅርቡ ያገኝዎታል።"},
    "sup_home": {"en": "🆘 <b>Help</b>\n{text}", "am": "🆘 <b>እርዳታ</b>\n{text}"},
    "btn_my_problems": {"en": "⚠️ Report an order problem", "am": "⚠️ የትዕዛዝ ችግር አሳውቅ"},
    "sup_pick_order": {"en": "Which order?", "am": "የትኛው ትዕዛዝ?"},
})

PROMO_ERR = {"invalid", "expired", "used", "min", "first", "shop", "limit"}


# ----------------------------------------------------------------------------
# Checkout
# ----------------------------------------------------------------------------
def _sd_defaults():
    return {"lat": None, "lng": None, "landmark": "", "phone": "", "scheduled_for": 0, "promo": "",
            "use_wallet": False, "use_points": False, "tip": 0}


@cb("co")
def cb_checkout(ctx, act, args):
    fn = {"start": co_start, "addr": co_addr, "when": co_when, "slots": co_slots, "slot": co_slot,
          "sum": co_summary, "wal": co_wallet, "pts": co_points, "tipm": co_tipmenu, "tip": co_tip,
          "promo": co_promo, "unpromo": co_unpromo, "go": co_go, "skip": co_skip, "phone": co_phone_saved}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def co_start(ctx, args):
    cs = cart.summary(ctx.uid)
    if not cs["lines"]:
        ctx.show(ctx.t("co_empty"), kb(back_home(ctx.lang)))
        return
    ctx.set_state("co_loc", **_sd_defaults())
    addrs = db.q("SELECT * FROM addresses WHERE user_id=? ORDER BY id DESC LIMIT 3", (ctx.uid,))
    rows = [[btn(f"🏠 {a['label'] or a['landmark'] or 'Saved'}", f"co:addr:{a['id']}")] for a in addrs]
    rows.append([btn(ctx.t("btn_cancel"), "k:view")])
    ctx.show(ctx.t("co_ask_loc"), kb(*rows))
    ctx.send("👇", reply_kb([[loc_btn(ctx.t("btn_send_loc"))]], placeholder=ctx.t("btn_send_loc")))


def _after_location(ctx, lat, lng, landmark=""):
    cs = cart.summary(ctx.uid)
    if not cs["lines"]:
        ctx.send(ctx.t("co_empty"), REMOVE)
        return
    from ..services import fees
    dist = fees.distance_km(cs["shop"], lat, lng)
    if not fees.in_range(dist):
        ctx.send(ctx.t("co_too_far", km=db.setting("max_delivery_km")), reply_kb([[loc_btn(ctx.t("btn_send_loc"))]]))
        return
    ctx.merge_state(lat=lat, lng=lng)
    if landmark:
        ctx.merge_state(landmark=landmark)
        _ask_phone(ctx)
    else:
        ctx.set_state("co_land", **{**ctx.sd, "lat": lat, "lng": lng})
        ctx.send(ctx.t("co_ask_landmark"), REMOVE)
        ctx.send("👇", kb([btn(ctx.t("btn_skip"), "co:skip")]))


@hook("location")
def loc_hook(ctx, m):
    # rider panel registers its own location handling via rider module (see rider.py); this is the customer path
    from ..core import HOOKS
    r = rider_of(ctx.uid)
    if r and r["status"] == "active" and HOOKS.get("rider_location"):
        return HOOKS["rider_location"](ctx, m)
    ctx.send(ctx.t("welcome", brand=esc(config.BRAND)), REMOVE)
    show_home(ctx, fresh=True)


@state("co_loc")
def st_co_loc(ctx, m):
    loc = ctx.location
    if not loc:
        ctx.send(ctx.t("co_ask_loc"), reply_kb([[loc_btn(ctx.t("btn_send_loc"))]]))
        return
    _after_location(ctx, loc["latitude"], loc["longitude"])


def co_addr(ctx, args):
    a = db.get("addresses", int(args[0]))
    if not a or a["user_id"] != ctx.uid:
        ctx.toast()
        return
    ctx.send("✔", REMOVE)
    _after_location(ctx, a["lat"], a["lng"], a["landmark"] or a["label"] or "")


@state("co_land")
def st_co_land(ctx, m):
    if not ctx.text:
        return
    ctx.merge_state(landmark=ctx.text[:150])
    _ask_phone(ctx)


def co_skip(ctx, args):
    if ctx.state_name == "co_land":
        _ask_phone(ctx)
    else:
        ctx.toast()


def _ask_phone(ctx):
    sd = ctx.sd
    ctx.set_state("co_phone", **sd)
    rows = []
    saved = ctx.user.get("phone")
    if saved:
        rows.append([btn(f"📱 {saved}", "co:phone")])
    ctx.send(ctx.t("co_ask_phone"), reply_kb([[contact_btn(ctx.t("btn_send_phone"))]]))
    if rows:
        ctx.send("👇", kb(*rows))


def _norm_phone(text):
    d = "".join(c for c in text if c.isdigit() or c == "+")
    digits = d.lstrip("+")
    if digits.startswith("251") and len(digits) == 12:
        digits = "0" + digits[3:]
    if len(digits) == 10 and digits[0] == "0" and digits[1] in "79":
        return digits
    return ""


@state("co_phone")
def st_co_phone(ctx, m):
    raw = (ctx.contact or {}).get("phone_number") or ctx.text
    p = _norm_phone(raw or "")
    if not p:
        ctx.send(ctx.t("co_bad_phone"))
        return
    _set_phone(ctx, p)


def co_phone_saved(ctx, args):
    _set_phone(ctx, ctx.user["phone"])


def _set_phone(ctx, phone):
    db.update("users", "id", ctx.uid, phone=phone)
    ctx.reload()
    ctx.merge_state(phone=phone)
    ctx.set_state("co_sum", **ctx.sd)
    ctx.send("✔", REMOVE)
    cs = cart.summary(ctx.uid)
    if not cs["lines"]:
        ctx.show(ctx.t("co_empty"), kb(back_home(ctx.lang)))
        return
    if osvc.needs_schedule(cs):
        ctx.send(ctx.t("co_needs_schedule"))
        co_slots(ctx, ["0"])
        return
    rows = [[btn(ctx.t("btn_asap"), "co:when:asap")]]
    if cs["shop"]["scheduling_enabled"]:
        rows.append([btn(ctx.t("btn_schedule"), "co:slots:0")])
    ctx.send(ctx.t("co_when"), kb(*rows))


def co_when(ctx, args):
    cs = cart.summary(ctx.uid)
    ok, reason = stock.shop_state(cs["shop"], scheduled=False) if cs["lines"] else (False, "gone")
    if not ok:
        ctx.toast(ctx.t("co_err_shop"), True)
        return
    ctx.merge_state(scheduled_for=0)
    co_summary(ctx, [])


def _slot_label(ts, lang):
    return fmt_dt(ts, lang)


def co_slots(ctx, args):
    page = int(args[0]) if args else 0
    cs = cart.summary(ctx.uid)
    slots = osvc.slots(cs)
    if not slots:
        ctx.show(ctx.t("co_no_slots"), kb(back_home(ctx.lang, "k:view")))
        return
    chunk, hp, hn = paginate(slots, page, 8)
    rows = [[btn(_slot_label(ts, ctx.lang), f"co:slot:{ts}")] for ts in chunk]
    rows.append(nav_row(ctx.lang, page, hp, hn, "co:slots:{p}"))
    ctx.show(ctx.t("co_pick_slot"), kb(*rows))


def co_slot(ctx, args):
    ctx.merge_state(scheduled_for=int(args[0]))
    co_summary(ctx, [])


def _quote(ctx):
    sd = ctx.sd
    cs = cart.summary(ctx.uid)
    q = osvc.quote(ctx.uid, cs, sd["lat"], sd["lng"], sd.get("promo", ""), sd.get("use_wallet"),
                   sd.get("use_points"), sd.get("tip", 0))
    return cs, q, sd


def co_summary(ctx, args):
    if ctx.sd.get("lat") is None or ctx.sd.get("lng") is None:
        return co_start(ctx, [])
    if ctx.state_name != "co_sum":
        ctx.set_state("co_sum", **ctx.sd)
    cs, q, sd = _quote(ctx)
    if not cs["lines"]:
        ctx.show(ctx.t("co_empty"), kb(back_home(ctx.lang)))
        return
    t, lang = ctx.t, ctx.lang
    lines = [t("co_summary", shop=esc(cs["shop"]["name"])), ""]
    for l in cs["lines"]:
        v = f" ({esc(l['variant_name'])})" if l["variant_name"] else ""
        lines.append(f"• {l['qty']}× {esc(l['name'])}{v} — {l['line_total']}")
    lines.append("")
    lines.append(t("co_dist", km=f"{q['distance_km']:.1f}"))
    lines.append(f"{t('l_subtotal')}: {money(q['subtotal'], lang)}")
    lines.append(f"{t('l_delivery')}: {money(q['fee'], lang)}")
    if q["discount"]:
        lines.append(f"{t('l_discount')}: −{money(q['discount'], lang)}")
        lines.append(t("co_promo_ok", code=q["promo_code"]) if q["promo_code"] else t("co_first"))
    if q["tip"]:
        lines.append(f"{t('l_tip')}: {money(q['tip'], lang)}")
    if q["wallet_used"]:
        lines.append(f"{t('l_wallet')}: −{money(q['wallet_used'], lang)}")
    if q["points_used"]:
        lines.append(f"{t('l_points')}: −{wallet.points_value_birr(q['points_used'])}")
    lines.append(f"<b>{t('l_total')}: {money(q['total'], lang)}</b>")
    if q["balance"] and q["deposit"] != q["total"]:
        lines.append(t("l_deposit_split", dep=money(q["deposit"], lang), bal=money(q["balance"], lang)))
    if sd.get("scheduled_for"):
        lines.append(f"🗓 {t('l_scheduled')}: {fmt_dt(sd['scheduled_for'], lang)}")
    if q.get("promo_error"):
        lines.append(t("co_promo_bad", why=t(q["promo_error"])))
    rows = [[btn(t("btn_promo"), "co:promo"), btn(t("btn_tip"), "co:tipm")]]
    extra = []
    if wallet.balance(ctx.uid) > 0:
        extra.append(btn(("✅ " if sd.get("use_wallet") else "") + t("btn_use_wallet", n=wallet.balance(ctx.uid)), "co:wal"))
    if wallet.points_value_birr(wallet.points(ctx.uid)) > 0:
        extra.append(btn(("✅ " if sd.get("use_points") else "") + t("btn_use_points", n=wallet.points(ctx.uid)), "co:pts"))
    if extra:
        rows.append(extra)
    if q["promo_code"]:
        rows.append([btn("✖ " + q["promo_code"], "co:unpromo")])
    rows.append([btn(t("btn_place"), "co:go")])
    rows.append([btn(t("btn_cancel"), "k:view")])
    ctx.show("\n".join(lines), kb(*rows))


def co_wallet(ctx, args):
    ctx.merge_state(use_wallet=not ctx.sd.get("use_wallet"))
    co_summary(ctx, [])


def co_points(ctx, args):
    ctx.merge_state(use_points=not ctx.sd.get("use_points"))
    co_summary(ctx, [])


def co_tipmenu(ctx, args):
    opts = [int(x) for x in str(db.setting("tip_options")).split(",") if x.strip().isdigit()]
    rows = [[btn(money(o, ctx.lang), f"co:tip:{o}") for o in opts], [btn("0", "co:tip:0")]]
    ctx.show(ctx.t("co_tip_pick"), kb(*rows))


def co_tip(ctx, args):
    ctx.merge_state(tip=int(args[0]))
    co_summary(ctx, [])


def co_promo(ctx, args):
    ctx.set_state("co_promo", **ctx.sd)
    ctx.show(ctx.t("co_ask_promo"), kb([btn(ctx.t("btn_cancel"), "co:sum")]))


@state("co_promo")
def st_co_promo(ctx, m):
    if not ctx.text:
        return
    ctx.merge_state(promo=ctx.text.strip().upper())
    ctx.set_state("co_sum", **ctx.sd)
    co_summary(ctx, [])


def co_unpromo(ctx, args):
    ctx.merge_state(promo="")
    co_summary(ctx, [])


def co_go(ctx, args):
    sd = ctx.sd
    if sd.get("lat") is None:
        ctx.toast(ctx.t("error_generic"), True)
        return
    code, payload = osvc.create_order(ctx.uid, sd)
    if code != "ok":
        msg = {"unavailable": ctx.t("co_err_unavail"), "min_order": ctx.t("co_err_min", n=money(payload or 0, ctx.lang)),
               "slot_gone": ctx.t("co_err_slot"), "needs_schedule": ctx.t("co_needs_schedule"),
               "too_far": ctx.t("co_too_far", km=db.setting("max_delivery_km")),
               "empty": ctx.t("co_empty")}.get(code, ctx.t("co_err_shop"))
        ctx.toast(msg, True)
        if code in ("slot_gone", "needs_schedule"):
            co_slots(ctx, ["0"])
        return
    order = payload
    ctx.clear_state()
    if order["status"] == "awaiting_shop":
        ctx.show(ctx.t("n_payment_ok", code=order["code"]), kb([btn(ctx.t("btn_track"), f"o:view:{order['id']}")],
                                                             back_home(ctx.lang)))
        return
    send_pay_instructions(ctx, order)


def send_pay_instructions(ctx, order, kind="order"):
    amount = payments.expected_amount(order, kind)
    key = "pay_instr" if kind == "order" else "pay_instr_bal"
    text = ctx.t(key, code=order["code"], amount=money(amount, ctx.lang), info=db.setting("payment_info"),
                 mins=db.setting("pay_timeout_min"))
    markup = kb([btn(ctx.t("btn_send_screenshot"), f"pay:go:{order['id']}:{kind}")],
                [btn(ctx.t("btn_cancel_order"), f"o:cancelq:{order['id']}")] if kind == "order" else [],
                [btn(ctx.t("btn_orders"), "o:list:0")])
    if ctx.is_cb:
        ctx.show(text, markup)
    else:
        ctx.send(text, markup)


# ----------------------------------------------------------------------------
# Payment screenshots
# ----------------------------------------------------------------------------
@cb("pay")
def cb_pay(ctx, act, args):
    order = db.get("orders", int(args[0])) if args else None
    if not order or order["customer_id"] != ctx.uid:
        ctx.toast()
        return
    kind = args[1] if len(args) > 1 else "order"
    if act == "bal":
        kind = "balance"
        if order["status"] != "awaiting_balance":
            ctx.toast(ctx.t("pay_nothing"), True)
            return
        send_pay_instructions(ctx, order, "balance")
        return
    if act == "go":
        if payments.expected_amount(order, kind) <= 0 or order["status"] in ("cancelled", "delivered"):
            ctx.toast(ctx.t("pay_nothing"), True)
            return
        ctx.set_state("paysc", order=order["id"], kind=kind)
        ctx.send(ctx.t("pay_send_now"))
        ctx.toast()


@state("paysc")
def st_paysc(ctx, m):
    ph = ctx.photo
    if not ph:
        # allow screenshots sent as files (documents)
        doc = ctx.msg.get("document")
        if doc and (doc.get("mime_type") or "").startswith("image/"):
            ph = doc
        else:
            ctx.send(ctx.t("pay_need_photo"))
            return
    sd = ctx.sd
    order = db.get("orders", sd["order"])
    ctx.clear_state()
    if not order or order["customer_id"] != ctx.uid or order["status"] in ("cancelled", "delivered"):
        ctx.send(ctx.t("pay_nothing"))
        return
    payments.submit(order, ctx.uid, ph["file_id"], ph.get("file_unique_id", ""), sd.get("kind", "order"))
    ctx.send(ctx.t("pay_got"), kb([btn(ctx.t("btn_track"), f"o:view:{order['id']}")], back_home(ctx.lang)))


@hook("photo")
def photo_hook(ctx, m):
    """Customer sent a photo without being in a state: treat as payment screenshot if one is due."""
    o = db.one("SELECT * FROM orders WHERE customer_id=? AND status='awaiting_payment' ORDER BY id DESC LIMIT 1",
               (ctx.uid,))
    kind = "order"
    if not o:
        o = db.one("SELECT * FROM orders WHERE customer_id=? AND status='awaiting_balance' ORDER BY id DESC LIMIT 1",
                   (ctx.uid,))
        kind = "balance"
    if not o:
        show_home(ctx, fresh=True)
        return
    ph = ctx.photo
    payments.submit(o, ctx.uid, ph["file_id"], ph.get("file_unique_id", ""), kind)
    ctx.send(ctx.t("pay_got"), kb([btn(ctx.t("btn_track"), f"o:view:{o['id']}")], back_home(ctx.lang)))


# ----------------------------------------------------------------------------
# Orders
# ----------------------------------------------------------------------------
@cb("o")
def cb_orders(ctx, act, args):
    fn = {"list": o_list, "view": o_view, "cancelq": o_cancelq, "cancel": o_cancel, "reorder": o_reorder,
          "remind": o_remind, "where": o_where}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def _mine(ctx, oid):
    o = db.get("orders", int(oid))
    if not o or o["customer_id"] != ctx.uid:
        return None
    return o


def o_list(ctx, args):
    page = int(args[0]) if args else 0
    rows_all = db.q("SELECT o.*, s.name AS shop_name FROM orders o JOIN shops s ON s.id=o.shop_id "
                    "WHERE o.customer_id=? ORDER BY (o.status IN ('delivered','cancelled')), o.id DESC", (ctx.uid,))
    chunk, hp, hn = paginate(rows_all, page, 6)
    rows = [[btn(f"#{o['code']} · {o['shop_name']} · {osvc.status_label(o['status'], ctx.lang)}", f"o:view:{o['id']}")]
            for o in chunk]
    rows.append(nav_row(ctx.lang, page, hp, hn, "o:list:{p}"))
    rows.append(back_home(ctx.lang))
    ctx.show(ctx.t("orders_title") if rows_all else ctx.t("orders_none"), kb(*rows))


def o_view(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        ctx.toast()
        return
    rows = []
    if o["status"] in ("awaiting_payment",):
        rows.append([btn(ctx.t("btn_send_screenshot"), f"pay:go:{o['id']}:order")])
    if o["status"] == "awaiting_balance":
        rows.append([btn(ctx.t("btn_pay_balance"), f"pay:bal:{o['id']}")])
    if o["status"] == "picked_up":
        rows.append([btn(ctx.t("btn_rider_where"), f"o:where:{o['id']}")])
    if o["rider_id"] and o["status"] in ("preparing", "ready", "awaiting_balance", "picked_up"):
        rows.append([btn(ctx.t("btn_msg_rider"), f"ch:start:{o['id']}")])
    if o["status"] in ("awaiting_payment", "payment_review", "awaiting_shop"):
        rows.append([btn(ctx.t("btn_cancel_order"), f"o:cancelq:{o['id']}")])
    if o["status"] == "delivered":
        if not ratings.has(o["id"], "shop"):
            rows.append([btn(ctx.t("btn_rate"), f"rt:start:{o['id']}")])
        rows.append([btn(ctx.t("btn_reorder"), f"o:reorder:{o['id']}"), btn(ctx.t("btn_remind"), f"o:remind:{o['id']}")])
    if o["status"] not in ("awaiting_payment", "cancelled"):
        rows.append([btn(ctx.t("btn_problem"), f"pr:start:{o['id']}")])
    rows.append(back_home(ctx.lang, "o:list:0"))
    ctx.show(osvc.customer_text(o, ctx.lang), kb(*rows))


def o_cancelq(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        return
    if o["status"] not in ("awaiting_payment", "payment_review", "awaiting_shop"):
        ctx.toast(ctx.t("cancel_late"), True)
        return
    ctx.show(ctx.t("cancel_q", code=o["code"]),
             kb([btn(ctx.t("btn_yes"), f"o:cancel:{o['id']}"), btn(ctx.t("btn_no"), f"o:view:{o['id']}")]))


def o_cancel(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        return
    if o["status"] not in ("awaiting_payment", "payment_review", "awaiting_shop"):
        ctx.toast(ctx.t("cancel_late"), True)
        return
    osvc.cancel(o["id"], ctx.t("cancelled_by_you"), by="customer", customer_initiated=True)


def o_reorder(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        return
    cart.clear(ctx.uid)
    for r in db.q("SELECT * FROM order_items WHERE order_id=?", (o["id"],)):
        var = db.one("SELECT id FROM item_variants WHERE item_id=? AND name=? AND deleted=0",
                     (r["item_id"], r["variant_name"])) if r["variant_name"] else None
        cart.add(ctx.uid, r["item_id"], var["id"] if var else 0, r["qty"], r["note"] or "")
    ctx.toast(ctx.t("reorder_done"))
    text, markup = cart_text_and_kb(ctx)
    ctx.send(text, markup)


def o_remind(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        return
    d = eat_dt(o["delivered_at"] or now())
    when = f"{d.month:02d}-{d.day:02d}"
    db.insert("reminders", user_id=ctx.uid, shop_id=o["shop_id"], order_id=o["id"], remind_on=when)
    ctx.toast(ctx.t("remind_set"), True)


def o_where(ctx, args):
    o = _mine(ctx, args[0])
    if not o:
        return
    from ..services import tracking
    pos = tracking.where_is(o["id"])
    if pos:
        try:
            ctx.tg.send_location(ctx.chat_id, pos[0], pos[1])
        except Exception:
            pass
        ctx.toast()
    else:
        ctx.toast("No recent location yet" if ctx.lang != "am" else "እስካሁን የቅርብ ጊዜ አካባቢ የለም", True)


# ----------------------------------------------------------------------------
# Ratings
# ----------------------------------------------------------------------------
@cb("rt")
def cb_rate(ctx, act, args):
    o = _mine(ctx, args[0]) if args else None
    if not o or o["status"] != "delivered":
        ctx.toast()
        return
    if act == "start":
        shop = db.get("shops", o["shop_id"])
        ctx.show(ctx.t("rate_shop", shop=esc(shop["name"])), kb(stars_row(f"rt:s:{o['id']}")))
    elif act == "s":
        ratings.submit(o["id"], "shop", ctx.uid, int(args[1]))
        if o["rider_id"] and not ratings.has(o["id"], "rider"):
            ctx.show(ctx.t("rate_rider"), kb(stars_row(f"rt:r:{o['id']}")))
        else:
            _ask_comment(ctx, o["id"], "shop")
    elif act == "r":
        ratings.submit(o["id"], "rider", ctx.uid, int(args[1]))
        _ask_comment(ctx, o["id"], "shop")
    elif act == "skip":
        ctx.clear_state()
        ctx.show(ctx.t("rate_thanks"), kb(back_home(ctx.lang)))


def _ask_comment(ctx, oid, kind):
    ctx.set_state("rcomment", order=oid, kind=kind)
    ctx.show(ctx.t("rate_comment"), kb([btn(ctx.t("btn_skip"), f"rt:skip:{oid}")]))


@state("rcomment")
def st_rcomment(ctx, m):
    if not ctx.text:
        return
    sd = ctx.sd
    ratings.set_comment(sd["order"], sd["kind"], ctx.text)
    ctx.clear_state()
    ctx.send(ctx.t("rate_thanks"), kb(back_home(ctx.lang)))
    o = db.get("orders", sd["order"])
    r = db.one("SELECT * FROM ratings WHERE order_id=? AND kind='shop'", (sd["order"],))
    if r and r["stars"] <= 2:
        notify.shop(o["shop_id"], f"⚠️ Low rating ({r['stars']}★) for order #{o['code']}: {esc(ctx.text)}")


# ----------------------------------------------------------------------------
# Chat relay (customer <-> rider)
# ----------------------------------------------------------------------------
def chat_peer(order, uid):
    if uid == order["customer_id"]:
        return order["rider_id"] or 0, "who_rider"
    if uid == order["rider_id"]:
        return order["customer_id"], "who_customer"
    return 0, ""


@cb("ch")
def cb_chat(ctx, act, args):
    if act == "start":
        o = db.get("orders", int(args[0]))
        if not o:
            return
        peer, who = chat_peer(o, ctx.uid)
        if not peer or o["status"] in ("delivered", "cancelled", "awaiting_payment", "payment_review", "awaiting_shop"):
            ctx.toast(ctx.t("chat_none"), True)
            return
        ctx.set_state("chat", order=o["id"])
        ctx.send(ctx.t("chat_on", who=ctx.t(who)), kb([btn(ctx.t("btn_stop"), "ch:stop")]))
        ctx.toast()
    elif act == "stop":
        ctx.clear_state()
        ctx.show(ctx.t("chat_off"), kb(back_home(ctx.lang)))
    elif act == "reply":
        cb_chat(ctx, "start", args)


@state("chat")
def st_chat(ctx, m):
    if not ctx.text:
        return
    o = db.get("orders", ctx.sd.get("order", 0))
    if not o:
        ctx.clear_state()
        return
    peer, _ = chat_peer(o, ctx.uid)
    if not peer or o["status"] in ("delivered", "cancelled"):
        ctx.clear_state()
        ctx.send(ctx.t("chat_off"))
        return
    db.insert("chat_log", order_id=o["id"], from_id=ctx.uid, to_id=peer, text=ctx.text[:500], created_at=now())
    lang = notify.lang_of(peer)
    who = ctx.user.get("name") or "User"
    notify.push(peer, i18n.t(lang, "chat_from", who=esc(who), code=o["code"], text=esc(ctx.text[:500])),
                   kb([btn("↩️ Reply", f"ch:reply:{o['id']}")]))
    ctx.send(ctx.t("chat_sent"), kb([btn(ctx.t("btn_stop"), "ch:stop")]))


# ----------------------------------------------------------------------------
# Wallet & referral
# ----------------------------------------------------------------------------
@cb("w")
def cb_wallet(ctx, act, args):
    if act == "home":
        url = f"https://t.me/{config.BOT_USERNAME}?start=ref_{ctx.user['ref_code']}"
        text = ctx.t("wallet_title", bal=money(wallet.balance(ctx.uid), ctx.lang), pts=wallet.points(ctx.uid),
                     pv=money(wallet.points_value_birr(wallet.points(ctx.uid)), ctx.lang), url=url)
        share = ("https://t.me/share/url?url=" + url + "&text="
                 + ctx.t("invite_text", brand=config.BRAND).replace(" ", "%20"))
        ctx.show(text, kb([link(ctx.t("btn_invite"), share)], [btn(ctx.t("btn_history"), "w:hist")], back_home(ctx.lang)))
    elif act == "hist":
        rows = wallet.history(ctx.uid, 12)
        if not rows:
            text = ctx.t("wallet_hist_none")
        else:
            text = "\n".join(f"{fmt_date(r['created_at'], ctx.lang)} · {r['kind']} · {r['amount']:+d} {r['unit']}" for r in rows)
        ctx.show(text, kb(back_home(ctx.lang, "w:home")))


# ----------------------------------------------------------------------------
# Support & problem reports
# ----------------------------------------------------------------------------
@cb("sup")
def cb_support(ctx, act, args):
    ctx.show(ctx.t("sup_home", text=db.setting("support_text")),
             kb([btn(ctx.t("btn_my_problems"), "pr:pick")], back_home(ctx.lang)))


@cb("pr")
def cb_problem(ctx, act, args):
    if act == "pick":
        orders = db.q("SELECT * FROM orders WHERE customer_id=? AND status NOT IN ('awaiting_payment') ORDER BY id DESC LIMIT 5",
                      (ctx.uid,))
        rows = [[btn(f"#{o['code']} · {osvc.status_label(o['status'], ctx.lang)}", f"pr:start:{o['id']}")] for o in orders]
        rows.append(back_home(ctx.lang, "sup:home"))
        ctx.show(ctx.t("sup_pick_order") if orders else ctx.t("orders_none"), kb(*rows))
    elif act == "start":
        o = _mine(ctx, args[0])
        if not o:
            return
        ctx.show(ctx.t("prob_pick"), kb(
            [btn(ctx.t("prob_late"), f"pr:k:{o['id']}:late"), btn(ctx.t("prob_wrong"), f"pr:k:{o['id']}:wrong")],
            [btn(ctx.t("prob_quality"), f"pr:k:{o['id']}:quality"), btn(ctx.t("prob_rider"), f"pr:k:{o['id']}:rider")],
            [btn(ctx.t("prob_other"), f"pr:k:{o['id']}:other")],
            back_home(ctx.lang, f"o:view:{o['id']}")))
    elif act == "k":
        o = _mine(ctx, args[0])
        if not o:
            return
        ctx.set_state("prob", order=o["id"], kind=args[1])
        ctx.show(ctx.t("prob_text"), kb([btn(ctx.t("btn_cancel"), f"o:view:{o['id']}")]))


@state("prob")
def st_prob(ctx, m):
    text = ctx.text or (ctx.msg.get("caption") or "")
    ph = ctx.photo
    if not text and not ph:
        return
    sd = ctx.sd
    ctx.clear_state()
    tid = db.insert("tickets", user_id=ctx.uid, order_id=sd["order"], kind=sd["kind"], text=text[:1000],
                    photo_file_id=ph["file_id"] if ph else "", created_at=now())
    o = db.get("orders", sd["order"])
    ctx.send(ctx.t("prob_done", id=tid), kb(back_home(ctx.lang)))
    cap = (f"🎫 <b>Ticket #{tid}</b> · order #{o['code']} · {sd['kind']}\n👤 {esc(ctx.user['name'])} (id {ctx.uid})\n"
           f"{esc(text)}")
    markup = kb([btn("🛠 Open ticket", f"ad:tk:{tid}")])
    if ph:
        notify.admin_photo(ph["file_id"], cap, markup)
    else:
        notify.admins(cap, markup)
