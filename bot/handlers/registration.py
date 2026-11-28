"""Shop and rider self-registration plus invite links (English)."""
from .. import config, db
from ..core import cb, state, HOOKS, rider_of, shops_of
from ..kb import btn, kb, webapp, back_home, reply_kb, contact_btn, loc_btn, REMOVE
from ..services import applications, notify
from ..util import esc, now, to_int
from .customer_browse import show_home
from .customer_order import _norm_phone


@cb("rg")
def cb_reg(ctx, act, args):
    if act in ("shop", "rider"):  # the full application (documents, payout, rules) lives in the app
        word = "shop" if act == "shop" else "rider"
        ctx.show(f"{'🏪' if act == 'shop' else '🛵'} <b>Apply as a {word}</b>\nThe application asks for your details and a few photos (ID, selfie{', shop photo' if act == 'shop' else ''}). Tap the button to start.",
                 kb([webapp("📝 Start application", f"{config.BASE_URL}/app?apply={word}")], [btn("✖️ Cancel", "m:home")]))
    elif act == "shop_chat":  # plain chat version, kept as a fallback
        ctx.set_state("rg_shop", step="name")
        ctx.show("🏪 <b>Register your shop</b>\nSend your shop name:", kb([btn("✖️ Cancel", "m:home")]))
    elif act == "rider_chat":
        ctx.set_state("rg_rider", step="name")
        ctx.show("🛵 <b>Become a rider</b>\nSend your full name:", kb([btn("✖️ Cancel", "m:home")]))
    elif act == "cat":
        ctx.merge_state(category=int(args[0]), step="phone")
        ctx.show("📞 Shop phone number:")
    elif act == "veh":
        ctx.merge_state(vehicle=args[0])
        _finish_rider(ctx)
    elif act == "skiplic":
        _finish_shop(ctx, "")


@state("rg_shop")
def st_rg_shop(ctx, m):
    sd = ctx.sd
    step = sd.get("step")
    if step == "name" and ctx.text:
        ctx.merge_state(name=ctx.text[:60], step="cat")
        cats = db.q("SELECT * FROM shop_categories ORDER BY sort")
        ctx.send("Pick a category:", kb(*[[btn(c["name_en"], f"rg:cat:{c['id']}")] for c in cats]))
    elif step == "phone" and ctx.text:
        p = _norm_phone(ctx.text)
        if not p:
            ctx.send("Send a valid phone number, e.g. 0911223344.")
            return
        ctx.merge_state(phone=p, step="loc")
        ctx.send("📍 Send your shop location (📎 → Location, or tap the button):",
                 reply_kb([[loc_btn("📍 Send shop location")]]))
    elif step == "loc" and ctx.location:
        ctx.merge_state(lat=ctx.location["latitude"], lng=ctx.location["longitude"], step="desc")
        ctx.send("Short description of your shop:", REMOVE)
    elif step == "desc" and ctx.text:
        ctx.merge_state(desc=ctx.text[:200], step="lic")
        ctx.send("Send a photo of your business license (optional):", kb([btn("Skip ➡️", "rg:skiplic")]))
    elif step == "lic" and ctx.photo:
        _finish_shop(ctx, ctx.photo["file_id"])
    else:
        ctx.send("Please follow the question above, or /cancel.")


def _finish_shop(ctx, license_id):
    sd = ctx.sd
    if not sd.get("name") or not sd.get("phone") or sd.get("lat") is None:
        ctx.clear_state()
        ctx.send(ctx.t("error_generic"))
        return
    pre = bool(sd.get("invite"))
    sid = db.insert("shops", name=sd["name"], category_id=sd.get("category", 0), owner_id=ctx.uid, phone=sd["phone"],
                    lat=sd["lat"], lng=sd["lng"], description=sd.get("desc", ""), license_file_id=license_id,
                    status="active" if pre else "pending", created_at=now(),
                    waitlisted_at=0 if pre else applications.stamp("shop"))
    if pre:
        db.run("UPDATE invites SET used=1 WHERE code=?", (sd["invite"],))
    ctx.clear_state()
    if pre:
        ctx.send("🎉 Your shop is created and active! Open the shop panel to add your menu.",
                 kb([btn("🏪 Shop panel", f"sh:p:{sid}")]))
        return
    if db.get("shops", sid)["waitlisted_at"]:
        ctx.send(f"⏳ We are not accepting new shops right now. You are #{applications.position('shop', sid)} on the waiting list. We will message you when a spot opens.", kb(back_home(ctx.lang)))
        return
    ctx.send("✅ Application sent. We will review it and message you here.", kb(back_home(ctx.lang)))
    cap = (f"🆕 <b>Shop application</b>\n🏪 {esc(sd['name'])}\n📞 {sd['phone']}\n👤 {esc(ctx.user['name'])} (id {ctx.uid})\n"
           f"{esc(sd.get('desc', ''))}")
    markup = kb([btn("✅ Approve", f"ad:shok:{sid}"), btn("❌ Reject", f"ad:shno:{sid}")])
    if license_id:
        notify.admin_photo(license_id, cap, markup)
    else:
        notify.admins(cap, markup)


@state("rg_rider")
def st_rg_rider(ctx, m):
    sd = ctx.sd
    step = sd.get("step")
    if step == "name" and ctx.text:
        ctx.merge_state(name=ctx.text[:60], step="phone")
        ctx.send("📱 Share your phone number:", reply_kb([[contact_btn("📱 Share my number")]]))
    elif step == "phone":
        p = _norm_phone((ctx.contact or {}).get("phone_number") or ctx.text or "")
        if not p:
            ctx.send("Send a valid phone number, e.g. 0911223344.")
            return
        ctx.merge_state(phone=p, step="veh")
        ctx.send("Your vehicle?", REMOVE)
        ctx.send("👇", kb([btn("🏍 Motorbike", "rg:veh:Motorbike"), btn("🚲 Bicycle", "rg:veh:Bicycle")],
                          [btn("🚗 Car", "rg:veh:Car"), btn("🛺 Bajaj", "rg:veh:Bajaj")]))
    else:
        ctx.send("Please follow the question above, or /cancel.")


def _finish_rider(ctx):
    sd = ctx.sd
    pre = bool(sd.get("invite"))
    wl = 0 if pre else applications.stamp("rider")
    db.run("INSERT OR REPLACE INTO riders(user_id, name, phone, vehicle, status, created_at, waitlisted_at) VALUES(?,?,?,?,?,?,?)",
           (ctx.uid, sd["name"], sd["phone"], sd.get("vehicle", ""), "active" if pre else "pending", now(), wl))
    if pre:
        db.run("UPDATE invites SET used=1 WHERE code=?", (sd["invite"],))
    ctx.clear_state()
    if wl:
        ctx.send(f"⏳ We are not accepting new riders right now. You are #{applications.position('rider', ctx.uid)} on the waiting list. We will message you when a spot opens.", kb(back_home(ctx.lang)))
        return
    if pre:
        ctx.send("🎉 You are a rider now! Open the rider panel and go online.", kb([btn("🛵 Rider panel", "rd:home")]))
        return
    ctx.send("✅ Application sent. We will review it and message you here.", kb(back_home(ctx.lang)))
    notify.admins(f"🆕 <b>Rider application</b>\n{esc(sd['name'])} · {sd['phone']} · {sd.get('vehicle', '')}\n"
                  f"id {ctx.uid}", kb([btn("✅ Approve", f"ad:rdok:{ctx.uid}"), btn("❌ Reject", f"ad:rdno:{ctx.uid}")]))


# ---- invites ----------------------------------------------------------------
def handle_invite(ctx, code):
    inv = db.get("invites", code, key="code")
    if not inv or inv["used"]:
        ctx.send("This invite link is invalid or already used.", kb(back_home(ctx.lang)))
        return
    if inv["kind"] == "staff":
        shop = db.get("shops", inv["shop_id"])
        db.run("INSERT OR IGNORE INTO shop_staff(shop_id, user_id) VALUES(?,?)", (inv["shop_id"], ctx.uid))
        db.run("UPDATE invites SET used=1 WHERE code=?", (code,))
        ctx.send(f"✅ You are now staff at <b>{esc(shop['name'])}</b>.", kb([btn("🏪 Shop panel", f"sh:p:{shop['id']}")]))
        notify.shop(shop["id"], f"👥 {esc(ctx.user['name'])} joined as staff.", owner_only=True)
    elif inv["kind"] == "shop":
        ctx.set_state("rg_shop", step="name", invite=code)
        ctx.send("🏪 Welcome! Let's set up your shop (pre-approved). Send your shop name:")
    elif inv["kind"] == "rider":
        ctx.set_state("rg_rider", step="name", invite=code)
        ctx.send("🛵 Welcome rider! Send your full name:")


HOOKS["invite"] = handle_invite
