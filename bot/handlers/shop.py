"""Shop owner / staff panel: orders, menu management, settings, staff, reports (English)."""
from .. import config, db
from ..core import cb, state, hook, shops_of, shop_role, Denied
from ..kb import btn, kb, link, back_home, nav_row
from ..services import orders as osvc, notify, reports, stock, ledger
from ..util import esc, money, now, fmt_dt, paginate, valid_hm, to_int, gen_code
from .customer_browse import show_home

PREP_OPTIONS = [10, 15, 20, 30, 45, 60]
REJECT_OPTIONS = ["Item sold out", "Too busy right now", "Closing soon", "Cannot make this order"]


def _auth(ctx, shop_id, owner_only=False):
    role = shop_role(ctx.uid, int(shop_id))
    if not role and not ctx.is_admin:
        raise Denied("shop")
    if owner_only and role != "owner" and not ctx.is_admin:
        raise Denied("owner")
    return db.get("shops", int(shop_id))


def _H(ctx, fn):  # tiny helper to register simple handlers
    return fn


# ----------------------------------------------------------------------------
# Panel
# ----------------------------------------------------------------------------
@cb("sh")
def cb_shop(ctx, act, args):
    fn = {"home": sh_home, "p": sh_panel, "ords": sh_orders, "o": sh_order, "acc": sh_accept, "prep": sh_prep,
          "rej": sh_reject, "rejr": sh_rejr, "ready": sh_ready, "tog": sh_toggle, "busy": sh_busy,
          "busyset": sh_busyset, "rep": sh_report, "set": sh_settings, "ed": sh_edit, "staff": sh_staff,
          "inv": sh_invite, "rm": sh_rm_staff, "done": sh_done}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def sh_home(ctx, args):
    shops = shops_of(ctx.uid)
    if not shops:
        ctx.toast("No shop linked to your account", True)
        return
    if len(shops) == 1:
        sh_panel(ctx, [shops[0]["id"]])
        return
    rows = [[btn(s["name"], f"sh:p:{s['id']}")] for s in shops]
    rows.append(back_home(ctx.lang))
    ctx.show("🏪 Choose a shop:", kb(*rows))


def sh_panel(ctx, args):
    shop = _auth(ctx, args[0])
    sid = shop["id"]
    pending = db.val("SELECT COUNT(*) FROM orders WHERE shop_id=? AND status='awaiting_shop'", (sid,), default=0)
    active = db.val("SELECT COUNT(*) FROM orders WHERE shop_id=? AND status IN ('preparing','awaiting_balance','ready','picked_up')",
                    (sid,), default=0)
    ok, reason = stock.shop_state(shop)
    status = "🟢 Open for orders" if ok else f"🔴 {stock.SHOP_REASON_EN.get(reason, reason)}"
    if shop["status"] != "active":
        status = f"⏳ Status: {shop['status']} (waiting for admin approval)"
    from ..util import day_bounds, eat_date
    d0, d1 = day_bounds(eat_date())
    done = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal-commission_amt),0) AS earn FROM orders "
                  "WHERE shop_id=? AND status='delivered' AND delivered_at>=? AND delivered_at<?", (sid, d0, d1))
    owed = ledger.owed("shop", sid)
    alert = f"\n🔔 <b>{pending} NEW order(s) waiting for you!</b>" if pending else ""
    text = (f"🏪 <b>{esc(shop['name'])}</b>\n{status}{alert}\n━━━━━━━━━━━━\n"
            f"📦 In progress: <b>{active}</b>\n"
            f"✅ Delivered today: <b>{done['n']}</b> · earned <b>{done['earn']}</b> birr\n"
            f"🕒 Hours {shop['open_time']}–{shop['close_time']} · orders today {stock.orders_today(sid)}"
            + (f" / {shop['daily_limit']}" if shop["daily_limit"] else "") +
            f"\n💸 We owe you (next settlement): <b>{owed}</b> birr")
    role = shop_role(ctx.uid, sid)
    rows = [[btn(f"📋 Orders ({pending + active})", f"sh:ords:{sid}"), btn("🍽 Menu", f"mn:home:{sid}")],
            [btn("🔴 Close shop" if shop["is_open"] else "🟢 Open shop", f"sh:tog:{sid}"), btn("🔥 Busy mode", f"sh:busy:{sid}")],
            [btn("📊 Reports", f"sh:rep:{sid}:1"), btn("⚙️ Settings", f"sh:set:{sid}")]]
    if role == "owner" or ctx.is_admin:
        rows.append([btn("👥 Staff", f"sh:staff:{sid}")])
    rows.append(back_home(ctx.lang))
    ctx.show(text, kb(*rows))


def sh_toggle(ctx, args):
    shop = _auth(ctx, args[0])
    db.update("shops", "id", shop["id"], is_open=0 if shop["is_open"] else 1)
    sh_panel(ctx, [shop["id"]])


def sh_busy(ctx, args):
    shop = _auth(ctx, args[0])
    sid = shop["id"]
    cur = f"currently +{shop['busy_extra_min']} min" if shop["busy_extra_min"] else "off"
    paused = " · ⏸ paused" if shop["busy_until"] > now() else ""
    ctx.show(f"🔥 <b>Busy mode</b> ({cur}{paused})\nAdd extra prep time to every order, or pause new orders for a while.",
             kb([btn("+10 min", f"sh:busyset:{sid}:x10"), btn("+20 min", f"sh:busyset:{sid}:x20"),
                 btn("Off", f"sh:busyset:{sid}:x0")],
                [btn("⏸ Pause 30 min", f"sh:busyset:{sid}:p30"), btn("⏸ Pause 1 h", f"sh:busyset:{sid}:p60"),
                 btn("▶️ Resume", f"sh:busyset:{sid}:p0")],
                back_home(ctx.lang, f"sh:p:{sid}")))


def sh_busyset(ctx, args):
    shop = _auth(ctx, args[0])
    kind, n = args[1][0], int(args[1][1:])
    if kind == "x":
        db.update("shops", "id", shop["id"], busy_extra_min=n)
    else:
        db.update("shops", "id", shop["id"], busy_until=now() + n * 60 if n else 0)
    sh_busy(ctx, [shop["id"]])


# ----------------------------------------------------------------------------
# Orders
# ----------------------------------------------------------------------------
def sh_orders(ctx, args):
    shop = _auth(ctx, args[0])
    sid = shop["id"]
    rows_db = db.q("SELECT * FROM orders WHERE shop_id=? AND status IN "
                   "('awaiting_shop','preparing','awaiting_balance','ready','picked_up') ORDER BY id", (sid,))
    icon = {"awaiting_shop": "🔔", "preparing": "👨‍🍳", "awaiting_balance": "💳", "ready": "✅", "picked_up": "🛵"}
    rows = [[btn(f"{icon.get(o['status'], '•')} #{o['code']} · {o['subtotal']} birr · {osvc.status_label(o['status'], 'en')}"[:60],
                 f"sh:o:{o['id']}")] for o in rows_db]
    rows.append([btn("🔄 Refresh", f"sh:ords:{sid}")])
    rows.append(back_home(ctx.lang, f"sh:p:{sid}"))
    new = sum(1 for o in rows_db if o["status"] == "awaiting_shop")
    head = "📋 <b>Active orders</b>\n━━━━━━━━━━━━\n" + (f"🔔 {new} waiting for your answer\n" if new else "") \
        + "Tap an order to manage it." if rows_db else "📋 <b>No active orders right now.</b>\nNew orders appear here instantly."
    ctx.show(head, kb(*rows))


def _order_actions(o):
    oid = o["id"]
    rows = []
    if o["status"] == "awaiting_shop":
        rows.append([btn("✅ Accept", f"sh:acc:{oid}"), btn("❌ Reject", f"sh:rej:{oid}")])
    elif o["status"] == "preparing":
        rows.append([btn("🍽 Mark READY", f"sh:ready:{oid}")])
    rows.append([btn("🔄 Refresh", f"sh:o:{oid}"), btn("⬅️ Orders", f"sh:ords:{o['shop_id']}")])
    return rows


def _shop_order_text(o):
    txt = osvc.shop_text(o).replace("🔔 <b>New order", "🧾 <b>Order")
    prog = osvc.progress_text(o, "en")
    txt += f"\n━━━━━━━━━━━━\n{prog}" if prog else f"\n\nStatus: {osvc.status_label(o['status'], 'en')}"
    if o["rider_id"]:
        r = db.get("riders", o["rider_id"], key="user_id")
        txt += f"\n🛵 Rider: {esc(r['name'])} {esc(r['phone'] or '')}"
    if o["status"] == "preparing" and o["promised_at"]:
        txt += f"\n⏱ Prep time set: {o['prep_minutes']} min"
    return txt


def sh_order(ctx, args):
    o = db.get("orders", int(args[0]))
    if not o:
        return
    _auth(ctx, o["shop_id"])
    ctx.show(_shop_order_text(o), kb(*_order_actions(o)))


def sh_accept(ctx, args):
    o = db.get("orders", int(args[0]))
    _auth(ctx, o["shop_id"])
    if o["status"] != "awaiting_shop":
        ctx.toast("Already handled", True)
        ctx.show(_shop_order_text(o), kb(*_order_actions(o)))
        return
    rows = [[btn(f"{m} min", f"sh:prep:{o['id']}:{m}") for m in PREP_OPTIONS[:3]],
            [btn(f"{m} min", f"sh:prep:{o['id']}:{m}") for m in PREP_OPTIONS[3:]],
            [btn("⬅️ Back", f"sh:o:{o['id']}")]]
    ctx.show(f"⏱ How long to prepare order #{o['code']}?", kb(*rows))


def sh_prep(ctx, args):
    o = db.get("orders", int(args[0]))
    _auth(ctx, o["shop_id"])
    if osvc.shop_accept(o["id"], int(args[1]), ctx.uid):
        o = db.get("orders", o["id"])
        ctx.show(_shop_order_text(o), kb(*_order_actions(o)))
    else:
        ctx.toast("Already handled", True)


def sh_reject(ctx, args):
    o = db.get("orders", int(args[0]))
    _auth(ctx, o["shop_id"])
    rows = [[btn(r, f"sh:rejr:{o['id']}:{i}")] for i, r in enumerate(REJECT_OPTIONS)]
    rows.append([btn("⬅️ Back", f"sh:o:{o['id']}")])
    ctx.show(f"Reject order #{o['code']}? Pick a reason (customer is refunded automatically):", kb(*rows))


def sh_rejr(ctx, args):
    o = db.get("orders", int(args[0]))
    _auth(ctx, o["shop_id"])
    if osvc.shop_reject(o["id"], REJECT_OPTIONS[int(args[1])], ctx.uid):
        ctx.show(f"❌ Order #{o['code']} rejected.", kb([btn("⬅️ Orders", f"sh:ords:{o['shop_id']}")]))
    else:
        ctx.toast("Already handled", True)


def sh_ready(ctx, args):
    o = db.get("orders", int(args[0]))
    _auth(ctx, o["shop_id"])
    if osvc.shop_ready(o["id"], ctx.uid):
        ctx.toast("Marked ready ✅")
        o = db.get("orders", o["id"])
        ctx.show(_shop_order_text(o), kb(*_order_actions(o)))
    else:
        ctx.toast("Cannot mark ready now", True)


def sh_done(ctx, args):
    ctx.clear_state()
    sh_panel(ctx, args)


def sh_report(ctx, args):
    shop = _auth(ctx, args[0])
    days = int(args[1]) if len(args) > 1 else 1
    ctx.show(reports.shop_report(shop["id"], days),
             kb([btn("Today", f"sh:rep:{shop['id']}:1"), btn("7 days", f"sh:rep:{shop['id']}:7"),
                 btn("30 days", f"sh:rep:{shop['id']}:30")], back_home(ctx.lang, f"sh:p:{shop['id']}")))


# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------
SHOP_FIELDS = {
    "name": ("Name", "text"), "description": ("Description", "text"), "phone": ("Phone", "text"),
    "hours": ("Opening hours", "hours"), "min_order": ("Minimum order (birr)", "int"),
    "daily_limit": ("Daily order limit (0 = none)", "int"), "payout_info": ("Payout info (Telebirr/bank)", "text"),
    "logo": ("Logo photo", "photo"), "loc": ("Shop location", "loc"),
    "deposit": ("Custom orders: deposit", "toggle"), "sched": ("Scheduled orders", "toggle"),
}


def sh_settings(ctx, args):
    shop = _auth(ctx, args[0])
    sid = shop["id"]
    text = (f"⚙️ <b>Settings · {esc(shop['name'])}</b>\n"
            f"📞 {esc(shop['phone'] or '-')} · 🕒 {shop['open_time']}–{shop['close_time']}\n"
            f"Min order: {shop['min_order']} · Daily limit: {shop['daily_limit'] or 'none'}\n"
            f"Deposit orders: {'on' if shop['deposit_enabled'] else 'off'} · Scheduling: {'on' if shop['scheduling_enabled'] else 'off'}\n"
            f"Payout: {esc(shop['payout_info'] or '-')}\n"
            f"📍 Location: {'set' if shop['lat'] is not None else 'NOT SET'}")
    f = SHOP_FIELDS
    rows = [[btn("✏️ Name", f"sh:ed:{sid}:name"), btn("📝 Description", f"sh:ed:{sid}:description")],
            [btn("📞 Phone", f"sh:ed:{sid}:phone"), btn("🕒 Hours", f"sh:ed:{sid}:hours")],
            [btn("💵 Min order", f"sh:ed:{sid}:min_order"), btn("🔢 Daily limit", f"sh:ed:{sid}:daily_limit")],
            [btn("🏦 Payout info", f"sh:ed:{sid}:payout_info"), btn("🖼 Logo", f"sh:ed:{sid}:logo")],
            [btn("📍 Location", f"sh:ed:{sid}:loc")],
            [btn("💳 Deposit orders on/off", f"sh:ed:{sid}:deposit"), btn("🗓 Scheduling on/off", f"sh:ed:{sid}:sched")],
            back_home(ctx.lang, f"sh:p:{sid}")]
    ctx.show(text, kb(*rows))


def sh_edit(ctx, args):
    shop = _auth(ctx, args[0])
    field = args[1]
    sid = shop["id"]
    label, kind = SHOP_FIELDS[field]
    if kind == "toggle":
        col = {"deposit": "deposit_enabled", "sched": "scheduling_enabled"}[field]
        db.update("shops", "id", sid, **{col: 0 if shop[col] else 1})
        sh_settings(ctx, [sid])
        return
    prompts = {"text": f"Send the new <b>{label}</b>:", "int": f"Send a number for <b>{label}</b>:",
               "hours": "Send hours like <code>07:00-20:00</code>:", "photo": "Send the logo as a photo:",
               "loc": "Send the shop's location (📎 → Location):"}
    ctx.set_state("sh_edit", shop=sid, field=field)
    ctx.show(prompts[kind], kb([btn("✖️ Cancel", f"sh:set:{sid}")]))


@state("sh_edit")
def st_sh_edit(ctx, m):
    sd = ctx.sd
    shop = _auth(ctx, sd["shop"])
    field = sd["field"]
    kind = SHOP_FIELDS[field][1]
    val = None
    if kind == "text" and ctx.text:
        col = {"name": "name", "description": "description", "phone": "phone", "payout_info": "payout_info"}[field]
        val = {col: ctx.text[:200]}
    elif kind == "int" and ctx.text:
        n = to_int(ctx.text)
        if n is None or n < 0:
            ctx.send("Send a whole number, e.g. 150")
            return
        val = {field: n}
    elif kind == "hours" and ctx.text:
        parts = ctx.text.replace(" ", "").split("-")
        if len(parts) != 2 or not valid_hm(parts[0]) or not valid_hm(parts[1]):
            ctx.send("Use the format 07:00-20:00")
            return
        val = {"open_time": parts[0], "close_time": parts[1]}
    elif kind == "photo" and ctx.photo:
        val = {"logo_file_id": ctx.photo["file_id"]}
    elif kind == "loc" and ctx.location:
        val = {"lat": ctx.location["latitude"], "lng": ctx.location["longitude"]}
    if val is None:
        ctx.send("Please send the requested value, or tap Cancel.")
        return
    db.update("shops", "id", shop["id"], **val)
    ctx.clear_state()
    ctx.send("✅ Saved.")
    ctx.send("⚙️", kb([btn("⚙️ Back to settings", f"sh:set:{shop['id']}")]))


# ----------------------------------------------------------------------------
# Staff
# ----------------------------------------------------------------------------
def sh_staff(ctx, args):
    shop = _auth(ctx, args[0], owner_only=True)
    sid = shop["id"]
    staff = db.q("SELECT f.user_id, u.name FROM shop_staff f LEFT JOIN users u ON u.id=f.user_id WHERE f.shop_id=?", (sid,))
    rows = [[btn(f"❌ Remove {s['name'] or s['user_id']}", f"sh:rm:{sid}:{s['user_id']}")] for s in staff]
    rows.append([btn("➕ Invite staff member", f"sh:inv:{sid}")])
    rows.append(back_home(ctx.lang, f"sh:p:{sid}"))
    ctx.show("👥 <b>Staff</b>\nStaff can accept orders, mark ready and manage the menu." +
             ("" if staff else "\nNo staff yet."), kb(*rows))


def sh_invite(ctx, args):
    shop = _auth(ctx, args[0], owner_only=True)
    code = gen_code(8)
    db.insert("invites", code=code, kind="staff", shop_id=shop["id"], created_by=ctx.uid, created_at=now())
    url = f"https://t.me/{config.BOT_USERNAME}?start=inv_{code}"
    ctx.send(f"Send this one-time link to your staff member:\n{url}")
    ctx.toast()


def sh_rm_staff(ctx, args):
    shop = _auth(ctx, args[0], owner_only=True)
    db.run("DELETE FROM shop_staff WHERE shop_id=? AND user_id=?", (shop["id"], int(args[1])))
    sh_staff(ctx, [shop["id"]])


# ----------------------------------------------------------------------------
# Menu management
# ----------------------------------------------------------------------------
@cb("mn")
def cb_menu(ctx, act, args):
    fn = {"home": mn_home, "sec": mn_section, "item": mn_item, "addsec": mn_addsec, "delsec": mn_delsec,
          "rensec": mn_rensec, "additem": mn_additem, "ed": mn_edit, "tog": mn_toggle, "mode": mn_mode,
          "del": mn_del, "delok": mn_delok, "var": mn_var, "delvar": mn_delvar, "skip": mn_skip}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def mn_home(ctx, args):
    shop = _auth(ctx, args[0])
    sid = shop["id"]
    secs = db.q("SELECT * FROM menu_sections WHERE shop_id=? ORDER BY sort, id", (sid,))
    rows = [[btn(f"📂 {s['name']}", f"mn:sec:{sid}:{s['id']}:0")] for s in secs]
    rows.append([btn("📂 Items without section", f"mn:sec:{sid}:0:0")])
    rows.append([btn("➕ New section", f"mn:addsec:{sid}"), btn("➕ New item", f"mn:additem:{sid}:0")])
    rows.append(back_home(ctx.lang, f"sh:p:{sid}"))
    ctx.show("🍽 <b>Menu</b>\nOrganize items into sections (e.g. Breakfast, Pizza, Drinks).", kb(*rows))


def mn_section(ctx, args):
    shop = _auth(ctx, args[0])
    sid, sec, page = shop["id"], int(args[1]), int(args[2])
    items = db.q("SELECT * FROM items WHERE shop_id=? AND section_id=? AND deleted=0 ORDER BY id", (sid, sec))
    chunk, hp, hn = paginate(items, page, 8)
    rows = []
    for i in chunk:
        ok, _ = stock.item_state(i)
        rem = stock.remaining(i)
        chip = f" · {rem} left" if rem is not None else ""
        rows.append([btn(f"{'✅' if ok else '⛔'} {i['name'][:24]} — {i['price']}{chip}", f"mn:item:{i['id']}")])
    rows.append(nav_row(ctx.lang, page, hp, hn, f"mn:sec:{sid}:{sec}:" + "{p}"))
    rows.append([btn("➕ Add item here", f"mn:additem:{sid}:{sec}")])
    if sec:
        rows.append([btn("✏️ Rename section", f"mn:rensec:{sid}:{sec}"), btn("🗑 Delete section", f"mn:delsec:{sid}:{sec}")])
    rows.append(back_home(ctx.lang, f"mn:home:{sid}"))
    name = (db.get("menu_sections", sec) or {}).get("name", "Items") if sec else "Items without section"
    ctx.show(f"📂 <b>{esc(name)}</b> ({len(items)})", kb(*rows))


def mn_addsec(ctx, args):
    shop = _auth(ctx, args[0])
    ctx.set_state("mn_sec", shop=shop["id"])
    ctx.show("Send the section name (e.g. <b>Pizza</b>):", kb([btn("✖️ Cancel", f"mn:home:{shop['id']}")]))


@state("mn_sec")
def st_mn_sec(ctx, m):
    if not ctx.text:
        return
    sd = ctx.sd
    shop = _auth(ctx, sd["shop"])
    ctx.clear_state()
    if sd.get("rename"):
        db.update("menu_sections", "id", sd["rename"], name=ctx.text[:40])
    else:
        db.insert("menu_sections", shop_id=shop["id"], name=ctx.text[:40],
                  sort=db.val("SELECT COALESCE(MAX(sort),0)+1 FROM menu_sections WHERE shop_id=?", (shop["id"],), default=1))
    ctx.send("✅ Saved.", kb([btn("🍽 Menu", f"mn:home:{shop['id']}")]))


def mn_rensec(ctx, args):
    shop = _auth(ctx, args[0])
    ctx.set_state("mn_sec", shop=shop["id"], rename=int(args[1]))
    ctx.show("Send the new section name:", kb([btn("✖️ Cancel", f"mn:sec:{shop['id']}:{args[1]}:0")]))


def mn_delsec(ctx, args):
    shop = _auth(ctx, args[0])
    sec = int(args[1])
    db.run("UPDATE items SET section_id=0 WHERE section_id=?", (sec,))
    db.run("DELETE FROM menu_sections WHERE id=? AND shop_id=?", (sec, shop["id"]))
    mn_home(ctx, [shop["id"]])


# --- add item wizard -----------------------------------------------------
def mn_additem(ctx, args):
    shop = _auth(ctx, args[0])
    ctx.set_state("mn_new", shop=shop["id"], sec=int(args[1]), step="name")
    ctx.show("➕ <b>New item</b>\nSend the item name:", kb([btn("✖️ Cancel", f"mn:home:{shop['id']}")]))


@state("mn_new")
def st_mn_new(ctx, m):
    sd = ctx.sd
    shop = _auth(ctx, sd["shop"])
    step = sd["step"]
    if step == "name":
        if not ctx.text:
            return
        ctx.merge_state(name=ctx.text[:60], step="price")
        ctx.send("Price in birr (number):")
    elif step == "price":
        n = to_int(ctx.text or "")
        if not n or n <= 0:
            ctx.send("Send the price as a number, e.g. 250")
            return
        ctx.merge_state(price=n, step="desc")
        ctx.send("Short description (or tap Skip):", kb([btn("Skip ➡️", "mn:skip:desc")]))
    elif step == "desc":
        if not ctx.text:
            return
        ctx.merge_state(desc=ctx.text[:200], step="photo")
        ctx.send("Send a photo of the item (or tap Skip):", kb([btn("Skip ➡️", "mn:skip:photo")]))
    elif step == "photo":
        if ctx.photo:
            _finish_item(ctx, ctx.photo["file_id"])
        else:
            ctx.send("Send a photo, or tap Skip.", kb([btn("Skip ➡️", "mn:skip:photo")]))


def mn_skip(ctx, args):
    if ctx.state_name != "mn_new":
        ctx.toast()
        return
    if args[0] == "desc":
        ctx.merge_state(desc="", step="photo")
        ctx.send("Send a photo of the item (or tap Skip):", kb([btn("Skip ➡️", "mn:skip:photo")]))
    else:
        _finish_item(ctx, "")


def _finish_item(ctx, photo):
    sd = ctx.sd
    iid = db.insert("items", shop_id=sd["shop"], section_id=sd["sec"], name=sd["name"], description=sd.get("desc", ""),
                    price=sd["price"], photo_file_id=photo, created_at=now())
    ctx.clear_state()
    ctx.send(f"✅ <b>{esc(sd['name'])}</b> added. Set stock, fasting flag, variants and more below.")
    _show_item_panel(ctx, iid, fresh=True)


# --- item panel -------------------------------------------------------------
def _item_panel_text(i):
    variants = db.q("SELECT * FROM item_variants WHERE item_id=? AND deleted=0", (i["id"],))
    rem = stock.remaining(i)
    lines = [f"🍴 <b>{esc(i['name'])}</b> — {i['price']} birr", esc(i["description"] or "(no description)"),
             f"Available: {'yes' if i['is_available'] else 'NO (hidden from ordering)'} · Fasting: {'yes' if i['is_fasting'] else 'no'}",
             f"Stock mode: <b>{i['stock_mode']}</b>" + (f" · remaining {rem}" if rem is not None else ""),
             f"Hours: {i['avail_from'] + '–' + i['avail_to'] if i['avail_from'] else 'always'}",
             f"Deposit: {i['deposit_pct']}% · Lead time: {i['lead_hours']} h"
             + (f" · Sale: was {i['old_price']}" if i["old_price"] > i["price"] else "")]
    if variants:
        lines.append("Variants: " + ", ".join(f"{esc(v['name'])} ({v['price_delta']:+d})" for v in variants))
    return "\n".join(lines)


def _show_item_panel(ctx, iid, fresh=False):
    i = db.get("items", iid)
    if not i or i["deleted"]:
        ctx.toast("Item not found", True)
        return
    _auth(ctx, i["shop_id"])
    rows = [[btn("🔄 Hide" if i["is_available"] else "🔄 Show", f"mn:tog:{iid}:is_available"),
             btn("🥣 Fasting on/off", f"mn:tog:{iid}:is_fasting")],
            [btn("✏️ Name", f"mn:ed:{iid}:name"), btn("💵 Price", f"mn:ed:{iid}:price")],
            [btn("📝 Description", f"mn:ed:{iid}:description"), btn("🖼 Photo", f"mn:ed:{iid}:photo")],
            [btn("📦 Stock mode", f"mn:ed:{iid}:mode"), btn("🔢 Stock/limit", f"mn:ed:{iid}:qty")],
            [btn("🕒 Hours", f"mn:ed:{iid}:hours"), btn("⏳ Lead time", f"mn:ed:{iid}:lead_hours")],
            [btn("💳 Deposit %", f"mn:ed:{iid}:deposit_pct"), btn("➕ Variant", f"mn:var:{iid}")],
            [btn("🏷 Old price (sale)", f"mn:ed:{iid}:old_price")],
            [btn("🗑 Delete", f"mn:del:{iid}")],
            back_home(ctx.lang, f"mn:sec:{i['shop_id']}:{i['section_id']}:0")]
    if fresh:
        ctx.send(_item_panel_text(i), kb(*rows))
    else:
        ctx.show(_item_panel_text(i), kb(*rows))


def mn_item(ctx, args):
    _show_item_panel(ctx, int(args[0]))


def mn_toggle(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    col = args[1]
    if col in ("is_available", "is_fasting"):
        db.update("items", "id", i["id"], **{col: 0 if i[col] else 1})
    _show_item_panel(ctx, i["id"])


def mn_mode(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    db.update("items", "id", i["id"], stock_mode=args[1])
    _show_item_panel(ctx, i["id"])


ITEM_PROMPTS = {
    "name": "Send the new name:", "price": "Send the new price (birr):", "description": "Send the new description:",
    "photo": "Send a new photo:", "qty": None, "hours": "Send hours like <code>09:00-17:00</code> (or <code>-</code> for always):",
    "lead_hours": "Hours of advance notice needed (0 = none):",
    "deposit_pct": "Deposit percent for custom orders (0 = pay in full, max 100):",
    "old_price": "Old price to show crossed out next to the new price (0 = no sale). Must be higher than the current price:",
}


def mn_edit(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    field = args[1]
    iid = i["id"]
    if field == "mode":
        ctx.show("📦 Stock mode:\n• none — unlimited\n• count — fixed units, decreases per order\n• daily — limit per day, resets each day",
                 kb([btn("none", f"mn:mode:{iid}:none"), btn("count", f"mn:mode:{iid}:count"),
                     btn("daily", f"mn:mode:{iid}:daily")], back_home(ctx.lang, f"mn:item:{iid}")))
        return
    if field == "qty":
        prompt = ("Send the number of units in stock now:" if i["stock_mode"] == "count"
                  else "Send the daily limit (units per day):" if i["stock_mode"] == "daily"
                  else "Set stock mode to count or daily first.")
        if i["stock_mode"] == "none":
            ctx.toast(prompt, True)
            return
    else:
        prompt = ITEM_PROMPTS[field]
    ctx.set_state("mn_ed", item=iid, field=field)
    ctx.show(prompt, kb([btn("✖️ Cancel", f"mn:item:{iid}")]))


@state("mn_ed")
def st_mn_ed(ctx, m):
    sd = ctx.sd
    i = db.get("items", sd["item"])
    _auth(ctx, i["shop_id"])
    f = sd["field"]
    val = None
    if f in ("name", "description") and ctx.text:
        val = {f: ctx.text[:120 if f == "name" else 300]}
    elif f in ("price", "lead_hours", "deposit_pct", "qty", "old_price") and ctx.text:
        n = to_int(ctx.text)
        if n is None or n < 0 or (f == "deposit_pct" and n > 100):
            ctx.send("Send a valid number.")
            return
        col = {"qty": "stock_qty" if i["stock_mode"] == "count" else "daily_limit"}.get(f, f)
        val = {col: n}
    elif f == "hours" and ctx.text:
        if ctx.text.strip() == "-":
            val = {"avail_from": "", "avail_to": ""}
        else:
            parts = ctx.text.replace(" ", "").split("-")
            if len(parts) != 2 or not valid_hm(parts[0]) or not valid_hm(parts[1]):
                ctx.send("Use the format 09:00-17:00 or - for always.")
                return
            val = {"avail_from": parts[0], "avail_to": parts[1]}
    elif f == "photo" and ctx.photo:
        val = {"photo_file_id": ctx.photo["file_id"]}
    if val is None:
        ctx.send("Please send the requested value, or tap Cancel.")
        return
    db.update("items", "id", i["id"], **val)
    ctx.clear_state()
    ctx.send("✅ Saved.")
    _show_item_panel(ctx, i["id"], fresh=True)


def mn_del(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    ctx.show(f"Delete <b>{esc(i['name'])}</b>?", kb([btn("🗑 Yes, delete", f"mn:delok:{i['id']}"),
                                                    btn("No", f"mn:item:{i['id']}")]))


def mn_delok(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    db.update("items", "id", i["id"], deleted=1)
    db.run("DELETE FROM cart_items WHERE item_id=?", (i["id"],))
    mn_section(ctx, [i["shop_id"], i["section_id"], 0])


def mn_var(ctx, args):
    i = db.get("items", int(args[0]))
    _auth(ctx, i["shop_id"])
    variants = db.q("SELECT * FROM item_variants WHERE item_id=? AND deleted=0", (i["id"],))
    ctx.set_state("mn_var", item=i["id"])
    rows = [[btn(f"❌ {v['name']} ({v['price_delta']:+d})", f"mn:delvar:{v['id']}")] for v in variants]
    rows.append([btn("⬅️ Done", f"mn:item:{i['id']}")])
    ctx.show("➕ <b>Add a variant</b> (size, flavor…)\nSend: <code>name, extra price</code>\nExample: <code>Large, 100</code> "
             "(use 0 or leave empty for no change; negative allowed)", kb(*rows))


@state("mn_var")
def st_mn_var(ctx, m):
    if not ctx.text:
        return
    i = db.get("items", ctx.sd["item"])
    _auth(ctx, i["shop_id"])
    name, _, delta = ctx.text.partition(",")
    d = to_int(delta.strip() or "0", None)
    if not name.strip() or d is None:
        ctx.send("Format: <code>Large, 100</code>")
        return
    db.insert("item_variants", item_id=i["id"], name=name.strip()[:30], price_delta=d)
    ctx.clear_state()
    ctx.send("✅ Variant added.")
    _show_item_panel(ctx, i["id"], fresh=True)


def mn_delvar(ctx, args):
    v = db.get("item_variants", int(args[0]))
    i = db.get("items", v["item_id"])
    _auth(ctx, i["shop_id"])
    db.update("item_variants", "id", v["id"], deleted=1)
    ctx.clear_state()
    _show_item_panel(ctx, i["id"])
