"""Customer: start, language, home, browsing shops/menus, cart, search, favorites."""
from .. import config, db, i18n
from ..core import cb, command, state, hook, shops_of, rider_of
from ..kb import btn, kb, link, back_home, nav_row, webapp
from ..services import cart, stock, wallet
from ..util import esc, money, paginate, stars, avg, fmt_dt, in_window
from ..services import notify

i18n.add({
    "pick_lang_done": {"en": "Language set to English 🇬🇧", "am": "ቋንቋ ወደ አማርኛ ተቀይሯል 🇪🇹"},
    "choose_category": {"en": "What are you in the mood for?", "am": "ምን መዘዝ ይፈልጋሉ?"},
    "all_shops": {"en": "🛍 All shops", "am": "🛍 ሁሉም ሱቆች"},
    "no_shops": {"en": "No shops here yet. Check back soon!", "am": "እስካሁን ሱቅ የለም። በቅርቡ ይመለሱ!"},
    "shops_title": {"en": "<b>{cat}</b>\nChoose a shop:", "am": "<b>{cat}</b>\nሱቅ ይምረጡ፦"},
    "shop_card": {
        "en": "<b>{name}</b> {rating}\n{desc}\n🕒 {hours} · {status}\n{min}",
        "am": "<b>{name}</b> {rating}\n{desc}\n🕒 {hours} · {status}\n{min}"},
    "choose_section": {"en": "Pick a menu section:", "am": "ከምናሌው ክፍል ይምረጡ፦"},
    "no_menu": {"en": "This shop has no items yet.", "am": "ይህ ሱቅ እስካሁን ምንም እቃ የለውም።"},
    "menu_empty_fast": {"en": "No fasting items here. Turn off the fasting filter to see everything.",
                        "am": "እዚህ የጾም ምግብ የለም። ሁሉንም ለማየት ማጣሪያውን ያጥፉ።"},
    "item_in_cart": {"en": "In your cart: <b>{n}</b>", "am": "በጋሪዎ ውስጥ፦ <b>{n}</b>"},
    "low_stock": {"en": "⚠️ Only {n} left", "am": "⚠️ {n} ብቻ ቀርቷል"},
    "fasting_tag": {"en": "🥣 Fasting", "am": "🥣 ፆም"},
    "btn_add": {"en": "➕ Add to cart", "am": "➕ ወደ ጋሪ ጨምር"},
    "btn_note": {"en": "📝 Add a note / custom message", "am": "📝 ማስታወሻ / ልዩ መልዕክት ጨምር"},
    "btn_fav_add": {"en": "⭐ Add to favorites", "am": "⭐ ወደ ተወዳጆች ጨምር"},
    "btn_fav_del": {"en": "★ Remove favorite", "am": "★ ከተወዳጆች አስወጣ"},
    "btn_share_shop": {"en": "🔗 Share this shop", "am": "🔗 ሱቁን አጋራ"},
    "added": {"en": "Added to cart ✅", "am": "ወደ ጋሪ ተጨምሯል ✅"},
    "only_n_left": {"en": "Only {n} available", "am": "{n} ብቻ ይገኛል"},
    "item_sold_out": {"en": "Sorry, this item is sold out", "am": "ይቅርታ፣ ይህ እቃ አልቋል"},
    "item_unavailable": {"en": "This item is not available now", "am": "ይህ እቃ አሁን አይገኝም"},
    "item_hours": {"en": "This item is only available at certain hours", "am": "ይህ እቃ በተወሰነ ሰዓት ብቻ ይገኛል"},
    "item_gone": {"en": "This item is no longer available", "am": "ይህ እቃ ከአሁን በኋላ አይገኝም"},
    "reason_maintenance": {"en": "Service is being updated", "am": "አገልግሎቱ እየተሻሻለ ነው"},
    "reason_inactive": {"en": "This shop is not active", "am": "ይህ ሱቅ ንቁ አይደለም"},
    "reason_closed": {"en": "This shop is closed right now", "am": "ይህ ሱቅ አሁን ዝግ ነው"},
    "reason_hours": {"en": "This shop is outside its opening hours", "am": "ሱቁ ከስራ ሰዓቱ ውጭ ነው"},
    "reason_platform_hours": {"en": "Orders are closed for now", "am": "ትዕዛዝ ለጊዜው ዝግ ነው"},
    "reason_busy": {"en": "The shop is very busy. Try again soon", "am": "ሱቁ በጣም ተጠምዷል። ትንሽ ቆይተው ይሞክሩ"},
    "reason_daily_limit": {"en": "Sold out for today", "am": "ለዛሬ አልቋል"},
    "new_cart_q": {
        "en": "Your cart has items from another shop. Start a new cart with this item?",
        "am": "ጋሪዎ ከሌላ ሱቅ እቃዎች አሉት። በዚህ እቃ አዲስ ጋሪ ይጀምሩ?"},
    "cart_empty": {"en": "🛒 Your cart is empty.", "am": "🛒 ጋሪዎ ባዶ ነው።"},
    "cart_title": {"en": "🛒 <b>Your cart</b> · {shop}", "am": "🛒 <b>ጋሪዎ</b> · {shop}"},
    "cart_note": {"en": "📝 Note: {note}", "am": "📝 ማስታወሻ፦ {note}"},
    "cart_min_warn": {"en": "⚠️ Minimum order is {min}. Add {more} more.", "am": "⚠️ ዝቅተኛ ትዕዛዝ {min} ነው። ተጨማሪ {more} ይጨምሩ።"},
    "btn_checkout": {"en": "✅ Checkout", "am": "✅ ትዕዛዝ ጨርስ"},
    "btn_add_more": {"en": "➕ Add more", "am": "➕ ተጨማሪ ጨምር"},
    "btn_clear": {"en": "🗑 Clear", "am": "🗑 አጽዳ"},
    "btn_order_note": {"en": "📝 Order note", "am": "📝 የትዕዛዝ ማስታወሻ"},
    "ask_item_note": {
        "en": "Type your note for this item (for example the message on the cake). /cancel to stop.",
        "am": "ለዚህ እቃ ማስታወሻዎን ይጻፉ (ለምሳሌ በኬክ ላይ የሚጻፍ)። ለማቆም /cancel"},
    "ask_order_note": {"en": "Type a note for the whole order. /cancel to stop.", "am": "ለጠቅላላው ትዕዛዝ ማስታወሻ ይጻፉ። ለማቆም /cancel"},
    "search_prompt": {"en": "🔍 Type a shop or dish name:", "am": "🔍 የሱቅ ወይም የምግብ ስም ይጻፉ፦"},
    "search_none": {"en": "Nothing found. Try another word.", "am": "ምንም አልተገኘም። ሌላ ቃል ይሞክሩ።"},
    "search_results": {"en": "Results for <b>{q}</b>:", "am": "የ<b>{q}</b> ውጤቶች፦"},
    "favs_title": {"en": "⭐ <b>Your favorite shops</b>", "am": "⭐ <b>ተወዳጅ ሱቆችዎ</b>"},
    "favs_none": {"en": "No favorites yet. Open a shop and tap ⭐.", "am": "እስካሁን ተወዳጅ የለም። ሱቅ ከፍተው ⭐ ይንኩ።"},
    "share_shop_text": {"en": "Order from {name} on {brand}:", "am": "ከ{name} በ{brand} ይዘዙ፦"},
    "shop_link_msg": {"en": "Share this link with friends:\n{url}", "am": "ይህን አገናኝ ለጓደኞችዎ ያጋሩ፦\n{url}"},
})

PER_PAGE = 6


def lang_pick_kb():
    return kb([btn("🇪🇹 አማርኛ", "m:setlang:am"), btn("🇬🇧 English", "m:setlang:en")])


def _roles_rows(ctx):
    uid = ctx.uid
    rows, role = [], []
    if shops_of(uid):
        role.append(btn(ctx.t("btn_my_shop"), "sh:home"))
    r = rider_of(uid)
    if r and r["status"] in ("active", "suspended"):
        role.append(btn(ctx.t("btn_rider_panel"), "rd:home"))
    if ctx.is_admin:
        role.append(btn(ctx.t("btn_admin_panel"), "ad:home"))
    if role:
        rows.append(role)
    return rows, r


def _is_staff(ctx):
    r = rider_of(ctx.uid)
    return bool(shops_of(ctx.uid) or (r and r["status"] in ("active", "suspended")) or ctx.is_admin
                or db.val("SELECT is_admin FROM users WHERE id=?", (ctx.uid,), default=0))


def home_kb(ctx):
    """One clear button: the Mini App does everything. Staff get a second button straight into Manage."""
    t = ctx.t
    if not config.BASE_URL.startswith("https://"):  # no https site yet (tests/dev): old chat menu
        rows = [[btn(t("btn_order"), "s:cats")], [btn(t("btn_orders"), "o:list:0"), btn(t("btn_help"), "sup:home")], [btn(t("btn_more"), "m:more")]]
        role_rows, _ = _roles_rows(ctx)
        return kb(*(rows + role_rows))
    rows = [[webapp(t("btn_open_app"), config.BASE_URL + "/app")]]
    if _is_staff(ctx):
        rows.append([webapp(t("btn_manage"), config.BASE_URL + "/app?go=manage")])
    return kb(*rows)


def more_kb(ctx):
    uid, t = ctx.uid, ctx.t
    rows = []
    fid = db.setting("featured_shop_id")
    fshop = db.get("shops", fid) if fid else None
    if fshop and fshop["status"] == "active":
        rows.append([btn(t("btn_featured", name=fshop["name"]), f"s:shop:{fshop['id']}")])
    rows.append([btn(t("btn_order"), "s:cats"), btn(t("btn_cart", n=cart.count(uid)), "k:view")])
    rows.append([btn(t("btn_favs"), "s:favs"), btn(t("btn_search"), "s:search")])
    rows.append([btn(t("btn_wallet"), "w:home"), btn(t("btn_lang"), "m:lang")])
    rows.append([btn(t("btn_fast_on") if ctx.user.get("fasting") else t("btn_fast_off"), "m:fast")])
    reg = []
    if not shops_of(uid):
        reg.append(btn(t("btn_reg_shop"), "rg:shop"))
    if not rider_of(uid):
        reg.append(btn(t("btn_reg_rider"), "rg:rider"))
    if reg:
        rows.append(reg)
    rows.append([btn(t("btn_menu_back"), "m:home")])
    return kb(*rows)


def show_home(ctx, fresh=False):
    text = ctx.t("welcome", brand=esc(config.BRAND))
    if fresh or not ctx.is_cb:
        ctx.send(text, home_kb(ctx))
    else:
        ctx.show(text, home_kb(ctx))


# ----------------------------------------------------------------------------
# Commands
# ----------------------------------------------------------------------------
@command("/start")
def cmd_start(ctx, arg):
    ctx.clear_state()
    payload = arg.strip()
    new = ctx.user.get("_new") or not ctx.user.get("lang")
    if payload.startswith("ref_") and ctx.user.get("_new"):
        wallet.apply_referral(ctx.uid, payload[4:])
    if not ctx.user.get("lang"):
        ctx.set_state("lang", payload=payload)
        ctx.send(i18n.t("en", "choose_lang"), lang_pick_kb())
        return
    handle_payload(ctx, payload)


def handle_payload(ctx, payload):
    from ..core import HOOKS
    if payload.startswith("shop_") and payload[5:].isdigit():
        if config.BASE_URL.startswith("https://"):
            sh = db.get("shops", int(payload[5:]))
            if sh and sh["status"] == "active":
                ctx.send(ctx.t("open_shop_msg", name=esc(sh["name"])), kb([webapp(ctx.t("btn_open_app"), f"{config.BASE_URL}/app?shop={sh['id']}")]))
                return
        else:
            show_shop(ctx, int(payload[5:]), fresh=True)
            return
    if payload.startswith("inv_") and HOOKS.get("invite"):
        HOOKS["invite"](ctx, payload[4:])
        return
    show_home(ctx, fresh=True)


@command("/menu")
def cmd_menu(ctx, arg):
    ctx.clear_state()
    show_home(ctx, fresh=True)


@command("/cancel")
def cmd_cancel(ctx, arg):
    had = ctx.user.get("state")
    ctx.clear_state()
    ctx.send(ctx.t("cancelled"), __import__("bot.kb", fromlist=["REMOVE"]).REMOVE)
    show_home(ctx, fresh=True)


@command("/id")
def cmd_id(ctx, arg):
    ctx.send(ctx.t("id_text", id=ctx.uid))


@command("/lang")
def cmd_lang(ctx, arg):
    ctx.send(i18n.t(ctx.lang, "choose_lang"), lang_pick_kb())


@command("/help")
def cmd_help(ctx, arg):
    ctx.send(db.setting("support_text"), kb(back_home(ctx.lang)))


@hook("text")
def default_text(ctx, m):
    show_home(ctx, fresh=True)


# ----------------------------------------------------------------------------
# Main menu callbacks
# ----------------------------------------------------------------------------
@cb("m")
def cb_main(ctx, act, args):
    if act == "home":
        ctx.clear_state()
        show_home(ctx)
    elif act == "more":
        ctx.show(ctx.t("more_title"), more_kb(ctx))
    elif act == "lang":
        ctx.show(i18n.t(ctx.lang, "choose_lang"), lang_pick_kb())
    elif act == "setlang":
        db.update("users", "id", ctx.uid, lang=args[0])
        ctx.reload()
        payload = ctx.sd.get("payload", "") if ctx.state_name == "lang" else ""
        ctx.clear_state()
        ctx.toast(ctx.t("pick_lang_done"))
        if payload:
            handle_payload(ctx, payload)
        else:
            show_home(ctx)
    elif act == "fast":
        db.update("users", "id", ctx.uid, fasting=0 if ctx.user.get("fasting") else 1)
        ctx.reload()
        ctx.show(ctx.t("more_title"), more_kb(ctx))
    else:
        ctx.toast()


@state("lang")
def st_lang(ctx, m):
    ctx.send(i18n.t("en", "choose_lang"), lang_pick_kb())


# ----------------------------------------------------------------------------
# Browsing
# ----------------------------------------------------------------------------
def _shop_icon(shop):
    ok, _ = stock.shop_state(shop, scheduled=False)
    return "🟢" if ok else "🔴"


def _shop_btn_text(ctx, shop):
    r = stars(avg(shop["rating_sum"], shop["rating_count"]), shop["rating_count"], ctx.lang)
    feat = "🌟" if shop["featured"] else ""
    return f"{_shop_icon(shop)} {feat}{shop['name']} · {r}"


def _cat_name(ctx, c):
    return c["name_am"] if ctx.lang == "am" and c["name_am"] else c["name_en"]


@cb("s")
def cb_shops(ctx, act, args):
    fn = {"cats": s_cats, "list": s_list, "shop": s_shop, "m": s_menu, "i": s_item, "favs": s_favs,
          "fav": s_fav, "share": s_share, "search": s_search}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def s_cats(ctx, args):
    cats = db.q("SELECT c.*, COUNT(s.id) AS n FROM shop_categories c JOIN shops s ON s.category_id=c.id "
                "AND s.status='active' GROUP BY c.id ORDER BY c.sort")
    rows = [[btn(f"{_cat_name(ctx, c)} ({c['n']})", f"s:list:{c['id']}:0")] for c in cats]
    if cats:
        rows.append([btn(ctx.t("all_shops"), "s:list:0:0")])
    rows.append(back_home(ctx.lang))
    ctx.show(ctx.t("choose_category") if cats else ctx.t("no_shops"), kb(*rows))


def s_list(ctx, args):
    cid, page = int(args[0]), int(args[1]) if len(args) > 1 else 0
    shops = db.q("SELECT * FROM shops WHERE status='active'" + (" AND category_id=?" if cid else ""),
                 (cid,) if cid else ())
    shops.sort(key=lambda s: (-s["featured"], 0 if stock.shop_state(s)[0] else 1,
                              -avg(s["rating_sum"], s["rating_count"]), s["name"].lower()))
    chunk, hp, hn = paginate(shops, page, PER_PAGE)
    cat = db.get("shop_categories", cid) if cid else None
    title = _cat_name(ctx, cat) if cat else ctx.t("all_shops")
    rows = [[btn(_shop_btn_text(ctx, s), f"s:shop:{s['id']}")] for s in chunk]
    rows.append(nav_row(ctx.lang, page, hp, hn, f"s:list:{cid}:" + "{p}"))
    rows.append(back_home(ctx.lang, "s:cats"))
    body = ctx.t("shops_title", cat=esc(title)) if shops else ctx.t("no_shops")
    cards = []
    for s in chunk:
        ok, _ = stock.shop_state(s)
        desc = esc((s["description"] or "")[:60])
        cards.append(f"{'🟢' if ok else '🔴'} <b>{esc(s['name'])}</b> · "
                     f"{stars(avg(s['rating_sum'], s['rating_count']), s['rating_count'], ctx.lang)}\n"
                     f"     🕒 {s['open_time']}–{s['close_time']}" + (f" · {desc}" if desc else ""))
    if cards:
        body += "\n\n" + "\n\n".join(cards)
    ctx.show(body, kb(*rows))


def show_shop(ctx, shop_id, fresh=False):
    shop = db.get("shops", shop_id)
    if not shop or shop["status"] != "active":
        ctx.toast(ctx.t("reason_inactive"), True)
        if fresh:
            show_home(ctx, fresh=True)
        return
    ok, reason = stock.shop_state(shop, scheduled=False)
    status = ctx.t("open") if ok else (ctx.t(f"reason_{reason}") if reason else ctx.t("closed"))
    if not ok and shop["scheduling_enabled"] and reason in ("closed", "hours", "platform_hours", "busy"):
        status += " · " + ("🗓 " + ("ቀጠሮ ማስያዝ ይቻላል" if ctx.lang == "am" else "scheduling available"))
    text = ctx.t("shop_card", name=esc(shop["name"]),
                 rating=stars(avg(shop["rating_sum"], shop["rating_count"]), shop["rating_count"], ctx.lang),
                 desc=esc(shop["description"] or ""), hours=f"{shop['open_time']}–{shop['close_time']}",
                 status=("🟢 " if ok else "🔴 ") + status,
                 min=ctx.t("min_order_note", n=money(shop["min_order"], ctx.lang)) if shop["min_order"] else "")
    secs = _sections_with_items(ctx, shop_id)
    rows = []
    pop = db.q("SELECT i.* FROM items i JOIN order_items oi ON oi.item_id=i.id JOIN orders o ON o.id=oi.order_id "
               "WHERE i.shop_id=? AND i.deleted=0 AND i.is_available=1 AND o.status='delivered' "
               "GROUP BY i.id ORDER BY SUM(oi.qty) DESC LIMIT 3", (shop_id,))
    pop = [i for i in pop if stock.item_state(i)[0] and (not ctx.user.get("fasting") or i["is_fasting"])]
    if pop:
        text += "\n\n" + ctx.t("popular") + "\n" + "\n".join(f"  ▸ {esc(i['name'])} — {i['price']}" for i in pop)
        for i in pop:
            rows.append([btn(f"{i['name']} · {i['price']}", f"s:i:{i['id']}"), btn("➕", f"k:q:{i['id']}:{shop_id}:-1:0")])
    rows += [[btn(name, f"s:m:{shop_id}:{sid}:0")] for sid, name in secs]
    fav = db.one("SELECT 1 AS x FROM favorites WHERE user_id=? AND shop_id=?", (ctx.uid, shop_id))
    rows.append([btn(ctx.t("btn_fav_del") if fav else ctx.t("btn_fav_add"), f"s:fav:{shop_id}"),
                 btn(ctx.t("btn_share_shop"), f"s:share:{shop_id}")])
    rows.append([btn(ctx.t("btn_cart", n=cart.count(ctx.uid)), "k:view")])
    rows.append(back_home(ctx.lang, "s:cats"))
    if not secs:
        text += "\n\n" + ctx.t("menu_empty_fast" if ctx.user.get("fasting") else "no_menu")
    if shop["logo_file_id"]:
        ctx.show_photo(shop["logo_file_id"], text, kb(*rows))
    elif fresh:
        ctx.send(text, kb(*rows))
    else:
        ctx.show(text, kb(*rows))


def s_shop(ctx, args):
    show_shop(ctx, int(args[0]))


def _visible_items(ctx, shop_id, section_id=None):
    sql = "SELECT * FROM items WHERE shop_id=? AND deleted=0"
    params = [shop_id]
    if section_id is not None:
        sql += " AND section_id=?"
        params.append(section_id)
    if ctx.user.get("fasting"):
        sql += " AND is_fasting=1"
    return db.q(sql + " ORDER BY id", tuple(params))


def _sections_with_items(ctx, shop_id):
    out = []
    for sec in db.q("SELECT * FROM menu_sections WHERE shop_id=? ORDER BY sort, id", (shop_id,)):
        if _visible_items(ctx, shop_id, sec["id"]):
            out.append((sec["id"], sec["name"]))
    if _visible_items(ctx, shop_id, 0):
        out.append((0, "🍴 Menu" if out else "🍴 " + ("ምናሌ" if ctx.lang == "am" else "Menu")))
    return out


def s_menu(ctx, args):
    shop_id, sec, page = int(args[0]), int(args[1]), int(args[2]) if len(args) > 2 else 0
    items = _visible_items(ctx, shop_id, sec)
    items.sort(key=lambda i: (0 if stock.item_state(i)[0] else 1, i["id"]))
    chunk, hp, hn = paginate(items, page, PER_PAGE)
    rows, cards = [], []
    for i in chunk:
        ok, _ = stock.item_state(i)
        has_var = bool(db.val("SELECT COUNT(*) FROM item_variants WHERE item_id=? AND deleted=0", (i["id"],), default=0))
        tags = []
        if i["is_fasting"]:
            tags.append("🥣")
        rem = stock.remaining(i)
        if ok and rem is not None and rem <= max(i["low_stock"], 3):
            tags.append(ctx.t("low_stock", n=rem))
        if not ok:
            tags.append("❌ " + ctx.t("sold_out"))
        if i["photo_file_id"]:
            tags.append("📷")
        price = ("from " if has_var and ctx.lang != "am" else "") + money(i["price"], ctx.lang)
        desc = esc((i["description"] or "")[:70])
        cards.append(f"<b>{esc(i['name'])}</b> — {price} {' '.join(tags)}" + (f"\n<i>{desc}</i>" if desc else ""))
        row = [btn(f"{'' if ok else '❌ '}{i['name'][:22]} · {i['price']}", f"s:i:{i['id']}")]
        if ok:
            row.append(btn("➕", f"k:q:{i['id']}:{shop_id}:{sec}:{page}"))
        rows.append(row)
    rows.append(nav_row(ctx.lang, page, hp, hn, f"s:m:{shop_id}:{sec}:" + "{p}"))
    rows.append([btn(ctx.t("btn_cart", n=cart.count(ctx.uid)), "k:view")])
    rows.append(back_home(ctx.lang, f"s:shop:{shop_id}"))
    shop = db.get("shops", shop_id)
    name = "Menu"
    if sec:
        s_ = db.get("menu_sections", sec)
        name = s_["name"] if s_ else name
    head = f"<b>{esc(shop['name'])}</b> · {esc(name)}\n━━━━━━━━━━━━"
    ctx.show(head + "\n\n" + "\n\n".join(cards) + "\n\n👆 ➕ = " + ("quick add" if ctx.lang != "am" else "ወዲያውኑ ጨምር"), kb(*rows))


def _item_text(ctx, item, variants, in_cart):
    lines = [f"<b>{esc(item['name'])}</b>"]
    if item["description"]:
        lines.append(esc(item["description"]))
    if variants:
        lines.append("💵 " + " / ".join(f"{esc(v['name'])} {item['price'] + v['price_delta']}" for v in variants))
    else:
        lines.append("💵 " + money(item["price"], ctx.lang))
    tags = []
    if item["is_fasting"]:
        tags.append(ctx.t("fasting_tag"))
    rem = stock.remaining(item)
    if rem is not None and 0 < rem <= max(item["low_stock"], 3):
        tags.append(ctx.t("low_stock", n=rem))
    ok, reason = stock.item_state(item)
    if not ok:
        tags.append("❌ " + ctx.t({"sold_out": "item_sold_out", "hours": "item_hours"}.get(reason, "item_unavailable")))
    if tags:
        lines.append(" · ".join(tags))
    if item["deposit_pct"]:
        lines.append(f"💳 {item['deposit_pct']}% deposit" if ctx.lang != "am" else f"💳 {item['deposit_pct']}% ቅድመ ክፍያ")
    if item["lead_hours"]:
        lines.append(f"⏳ {item['lead_hours']}h notice" if ctx.lang != "am" else f"⏳ {item['lead_hours']} ሰዓት ቀድሞ ማዘዝ")
    if in_cart:
        lines.append(ctx.t("item_in_cart", n=in_cart))
    return "\n".join(lines)


def show_item(ctx, item_id):
    item = db.get("items", item_id)
    if not item or item["deleted"]:
        ctx.toast(ctx.t("item_gone"), True)
        return
    variants = db.q("SELECT * FROM item_variants WHERE item_id=? AND deleted=0 ORDER BY id", (item_id,))
    in_cart = db.val("SELECT COALESCE(SUM(qty),0) FROM cart_items WHERE user_id=? AND item_id=?",
                     (ctx.uid, item_id), default=0)
    ok, _ = stock.item_state(item)
    rows = []
    if ok:
        if variants:
            for v in variants:
                rows.append([btn(f"➕ {v['name']} — {item['price'] + v['price_delta']}", f"k:add:{item_id}:{v['id']}")])
        else:
            line = db.one("SELECT id, qty FROM cart_items WHERE user_id=? AND item_id=? AND variant_id=0 AND note=''",
                          (ctx.uid, item_id))
            if line:
                rows.append([btn("➖", f"k:dec:{line['id']}:{item_id}"), btn(f"{line['qty']}", "k:noop"),
                             btn("➕", f"k:inc:{line['id']}:{item_id}")])
            else:
                rows.append([btn(ctx.t("btn_add"), f"k:add:{item_id}:0")])
        rows.append([btn(ctx.t("btn_note"), f"k:inote:{item_id}:{variants[0]['id'] if variants else 0}")])
    rows.append([btn(ctx.t("btn_cart", n=cart.count(ctx.uid)), "k:view")])
    back = f"s:m:{item['shop_id']}:{item['section_id']}:0"
    rows.append(back_home(ctx.lang, back))
    text = _item_text(ctx, item, variants, in_cart)
    if item["photo_file_id"]:
        ctx.show_photo(item["photo_file_id"], text, kb(*rows))
    else:
        ctx.show(text, kb(*rows))


def s_item(ctx, args):
    show_item(ctx, int(args[0]))


def s_favs(ctx, args):
    shops = db.q("SELECT s.* FROM shops s JOIN favorites f ON f.shop_id=s.id WHERE f.user_id=? AND s.status='active'",
                 (ctx.uid,))
    rows = [[btn(_shop_btn_text(ctx, s), f"s:shop:{s['id']}")] for s in shops]
    rows.append(back_home(ctx.lang))
    ctx.show(ctx.t("favs_title") if shops else ctx.t("favs_none"), kb(*rows))


def s_fav(ctx, args):
    sid = int(args[0])
    row = db.one("SELECT 1 AS x FROM favorites WHERE user_id=? AND shop_id=?", (ctx.uid, sid))
    if row:
        db.run("DELETE FROM favorites WHERE user_id=? AND shop_id=?", (ctx.uid, sid))
    else:
        db.run("INSERT OR IGNORE INTO favorites(user_id, shop_id) VALUES(?,?)", (ctx.uid, sid))
    show_shop(ctx, sid)


def s_share(ctx, args):
    sid = int(args[0])
    shop = db.get("shops", sid)
    url = f"https://t.me/{config.BOT_USERNAME}?start=shop_{sid}"
    share = ("https://t.me/share/url?url=" + url + "&text="
             + ctx.t("share_shop_text", name=shop["name"], brand=config.BRAND).replace(" ", "%20"))
    ctx.send(ctx.t("shop_link_msg", url=url), kb([link(ctx.t("btn_share_shop"), share)]))
    ctx.toast()


def s_search(ctx, args):
    ctx.set_state("search")
    ctx.show(ctx.t("search_prompt"), kb([btn(ctx.t("btn_cancel"), "m:home")]))


@state("search")
def st_search(ctx, m):
    q = ctx.text
    if not q:
        return
    ctx.clear_state()
    like = f"%{q}%"
    shops = db.q("SELECT * FROM shops WHERE status='active' AND name LIKE ? LIMIT 5", (like,))
    items = db.q("SELECT i.*, s.name AS shop_name FROM items i JOIN shops s ON s.id=i.shop_id "
                 "WHERE i.deleted=0 AND s.status='active' AND i.name LIKE ? LIMIT 8", (like,))
    rows = [[btn(_shop_btn_text(ctx, s), f"s:shop:{s['id']}")] for s in shops]
    rows += [[btn(f"{i['name']} — {i['price']} · {i['shop_name']}", f"s:i:{i['id']}")] for i in items]
    rows.append(back_home(ctx.lang))
    ctx.send(ctx.t("search_results", q=esc(q)) if (shops or items) else ctx.t("search_none"), kb(*rows))


# ----------------------------------------------------------------------------
# Cart
# ----------------------------------------------------------------------------
@cb("k")
def cb_cart(ctx, act, args):
    fn = {"view": k_view, "q": k_quick, "add": k_add, "new": k_new, "inc": k_inc, "dec": k_dec, "noop": lambda c, a: c.toast(),
          "clear": k_clear, "inote": k_inote, "onote": k_onote}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def cart_text_and_kb(ctx):
    cs = cart.summary(ctx.uid)
    if not cs["lines"]:
        return ctx.t("cart_empty"), kb([btn(ctx.t("btn_order"), "s:cats")], back_home(ctx.lang))
    shop = cs["shop"]
    from ..services import orders as orders_svc
    lines = [ctx.t("cart_title", shop=esc(shop["name"])), ""]
    rows = []
    for l in cs["lines"]:
        v = f" ({esc(l['variant_name'])})" if l["variant_name"] else ""
        lines.append(f"• {l['qty']}× {esc(l['name'])}{v} — {l['line_total']}")
        if l["line_note"]:
            lines.append(f"   <i>📝 {esc(l['line_note'])}</i>")
        short = (l["name"][:14] + "…") if len(l["name"]) > 15 else l["name"]
        rows.append([btn("➖", f"k:dec:{l['line_id']}"), btn(f"{short} ×{l['qty']}", "k:noop"),
                     btn("➕", f"k:inc:{l['line_id']}")])
    lines.append("")
    lines.append(f"<b>{ctx.t('l_subtotal')}: {money(cs['subtotal'], ctx.lang)}</b>")
    if cs["note"]:
        lines.append(ctx.t("cart_note", note=esc(cs["note"])))
    if shop["min_order"] and cs["subtotal"] < shop["min_order"]:
        lines.append(ctx.t("cart_min_warn", min=money(shop["min_order"], ctx.lang),
                           more=money(shop["min_order"] - cs["subtotal"], ctx.lang)))
    rows.append([btn(ctx.t("btn_order_note"), "k:onote"), btn(ctx.t("btn_clear"), "k:clear")])
    rows.append([btn(ctx.t("btn_add_more"), f"s:shop:{shop['id']}")])
    rows.append([btn(ctx.t("btn_checkout"), "co:start")])
    rows.append(back_home(ctx.lang))
    return "\n".join(lines), kb(*rows)


def k_view(ctx, args):
    text, markup = cart_text_and_kb(ctx)
    ctx.show(text, markup)


def k_quick(ctx, args):
    """k:q:ITEM:SHOP:SECTION:PAGE  (section -1 = came from the shop page)"""
    item_id, shop_id, sec, page = int(args[0]), int(args[1]), int(args[2]), int(args[3])
    has_var = db.val("SELECT COUNT(*) FROM item_variants WHERE item_id=? AND deleted=0", (item_id,), default=0)
    if has_var:
        show_item(ctx, item_id)
        return
    code, detail = cart.add(ctx.uid, item_id, 0)
    if code == "other_shop":
        ctx.show(ctx.t("new_cart_q"), kb([btn(ctx.t("btn_yes"), f"k:new:{item_id}:0"), btn(ctx.t("btn_no"), f"s:shop:{shop_id}")]))
        return
    _add_result(ctx, code, detail)
    if sec >= 0:
        s_menu(ctx, [shop_id, sec, page])
    else:
        show_shop(ctx, shop_id)


def _add_result(ctx, code, detail):
    msgs = {"sold_out": "item_sold_out", "unavailable": "item_unavailable", "hours": "item_hours", "gone": "item_gone"}
    if code == "ok":
        ctx.toast(ctx.t("added"))
        return True
    if code == "limit":
        ctx.toast(ctx.t("only_n_left", n=detail if detail is not None else 0), True)
    elif code.startswith("shop_"):
        ctx.toast(ctx.t("reason_" + code[5:]), True)
    elif code in msgs:
        ctx.toast(ctx.t(msgs[code]), True)
    return False


def k_add(ctx, args):
    item_id, var = int(args[0]), int(args[1]) if len(args) > 1 else 0
    code, detail = cart.add(ctx.uid, item_id, var)
    if code == "other_shop":
        ctx.show(ctx.t("new_cart_q"), kb([btn(ctx.t("btn_yes"), f"k:new:{item_id}:{var}"),
                                          btn(ctx.t("btn_no"), f"s:i:{item_id}")]))
        return
    _add_result(ctx, code, detail)
    show_item(ctx, item_id)


def k_new(ctx, args):
    item_id, var = int(args[0]), int(args[1]) if len(args) > 1 else 0
    cart.clear(ctx.uid)
    code, detail = cart.add(ctx.uid, item_id, var)
    _add_result(ctx, code, detail)
    show_item(ctx, item_id)


def _step(ctx, args, delta):
    line_id = int(args[0])
    code = cart.change(ctx.uid, line_id, delta)
    if code not in ("ok", "gone"):
        ctx.toast(ctx.t({"sold_out": "item_sold_out", "limit": "only_n_left"}.get(code, "item_unavailable"), n=0), True)
    if len(args) > 1:
        show_item(ctx, int(args[1]))
    else:
        k_view(ctx, [])


def k_inc(ctx, args):
    _step(ctx, args, 1)


def k_dec(ctx, args):
    _step(ctx, args, -1)


def k_clear(ctx, args):
    cart.clear(ctx.uid)
    k_view(ctx, [])


def k_inote(ctx, args):
    ctx.set_state("inote", item=int(args[0]), var=int(args[1]) if len(args) > 1 else 0)
    ctx.show(ctx.t("ask_item_note"), kb([btn(ctx.t("btn_cancel"), f"s:i:{args[0]}")]))


@state("inote")
def st_inote(ctx, m):
    note = ctx.text
    if not note:
        return
    sd = ctx.sd
    ctx.clear_state()
    code, detail = cart.add(ctx.uid, sd["item"], sd.get("var", 0), 1, note[:200])
    if code == "other_shop":
        ctx.send(ctx.t("new_cart_q"), kb([btn(ctx.t("btn_no"), f"s:i:{sd['item']}")]))
        return
    text, markup = cart_text_and_kb(ctx)
    ctx.send(text, markup)


def k_onote(ctx, args):
    ctx.set_state("onote")
    ctx.show(ctx.t("ask_order_note"), kb([btn(ctx.t("btn_cancel"), "k:view")]))


@state("onote")
def st_onote(ctx, m):
    if not ctx.text:
        return
    ctx.clear_state()
    cart.set_note(ctx.uid, ctx.text)
    text, markup = cart_text_and_kb(ctx)
    ctx.send(text, markup)
