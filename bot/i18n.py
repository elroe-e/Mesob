"""Translations (English / Amharic). Admins can override any string from the bot (Admin > Messages)."""
from . import db

STR = {}
_cache = {"over": None}


def add(d):
    STR.update(d)


def invalidate():
    _cache["over"] = None


def _overrides():
    if _cache["over"] is None:
        try:
            _cache["over"] = {(r["key"], r["lang"]): r["text"] for r in db.q("SELECT * FROM msg_overrides")}
        except Exception:
            _cache["over"] = {}
    return _cache["over"]


def t(lang, key, **kw):
    lang = lang if lang in ("en", "am") else "en"
    entry = STR.get(key, {})
    s = _overrides().get((key, lang)) or entry.get(lang) or entry.get("en") or key
    if kw:
        try:
            return s.format(**kw)
        except Exception:
            return s
    return s


def keys():
    return sorted(STR.keys())


add({
    # ---- generic -----------------------------------------------------------
    "choose_lang": {"en": "🌐 Choose your language\nቋንቋ ይምረጡ", "am": "🌐 ቋንቋ ይምረጡ\nChoose your language"},
    "btn_manage": {"en": "🛠 Manage", "am": "🛠 አስተዳደር"},
    "open_shop_msg": {"en": "🏪 <b>{name}</b>\nTap below to see the menu and order.", "am": "🏪 <b>{name}</b>\nምናሌውን ለማየት እና ለማዘዝ ከታች ይንኩ።"},
    "welcome": {
        "en": "👋 Welcome to <b>{brand}</b>!\nOrder food, cakes, drinks, flowers and more from local shops, delivered to your door.",
        "am": "👋 እንኳን ወደ <b>{brand}</b> በደህና መጡ!\nምግብ፣ ኬክ፣ መጠጥ፣ አበባ እና ሌሎችንም ከአካባቢዎ ሱቆች ይዘዙ፤ እስከ በርዎ እናደርሳለን።"},
    "btn_order": {"en": "🍽 Order now", "am": "🍽 አሁን ይዘዙ"},
    "btn_cart": {"en": "🛒 Cart ({n})", "am": "🛒 ጋሪ ({n})"},
    "btn_orders": {"en": "📦 My orders", "am": "📦 ትዕዛዞቼ"},
    "btn_favs": {"en": "⭐ Favorites", "am": "⭐ ተወዳጆች"},
    "btn_search": {"en": "🔍 Search", "am": "🔍 ፈልግ"},
    "btn_wallet": {"en": "💰 Wallet & invite", "am": "💰 ቦርሳ እና ግብዣ"},
    "btn_lang": {"en": "🌐 Language", "am": "🌐 ቋንቋ"},
    "btn_help": {"en": "🆘 Help", "am": "🆘 እርዳታ"},
    "btn_menu_back": {"en": "⬅️ Back", "am": "⬅️ ተመለስ"},
    "btn_more": {"en": "⋯ More", "am": "⋯ ተጨማሪ"},
    "more_title": {"en": "More options", "am": "ተጨማሪ አማራጮች"},
    "btn_fast_on": {"en": "🥣 Fasting filter: ON", "am": "🥣 የጾም ምግብ ማጣሪያ፦ በርቷል"},
    "btn_fast_off": {"en": "🥣 Fasting filter: OFF", "am": "🥣 የጾም ምግብ ማጣሪያ፦ ጠፍቷል"},
    "btn_back": {"en": "⬅️ Back", "am": "⬅️ ተመለስ"},
    "btn_home": {"en": "🏠 Home", "am": "🏠 መነሻ"},
    "btn_next": {"en": "Next ➡️", "am": "ቀጣይ ➡️"},
    "btn_prev": {"en": "⬅️ Prev", "am": "⬅️ ቀዳሚ"},
    "btn_cancel": {"en": "✖️ Cancel", "am": "✖️ ሰርዝ"},
    "btn_skip": {"en": "Skip ➡️", "am": "ዝለል ➡️"},
    "btn_yes": {"en": "✅ Yes", "am": "✅ አዎ"},
    "btn_no": {"en": "❌ No", "am": "❌ አይ"},
    "btn_featured": {"en": "🌟 Shop of the day: {name}", "am": "🌟 የዛሬው ሱቅ፦ {name}"},
    "btn_my_shop": {"en": "🏪 My shop panel", "am": "🏪 የሱቅ ፓነል"},
    "btn_rider_panel": {"en": "🛵 Rider panel", "am": "🛵 የአሽከርካሪ ፓነል"},
    "btn_admin_panel": {"en": "🛠 Admin panel", "am": "🛠 የአስተዳዳሪ ፓነል"},
    "btn_reg_shop": {"en": "🏪 Register your shop", "am": "🏪 ሱቅዎን ያስመዝግቡ"},
    "btn_reg_rider": {"en": "🛵 Become a rider", "am": "🛵 አሽከርካሪ ይሁኑ"},
    "cancelled": {"en": "Cancelled.", "am": "ተሰርዟል።"},
    "stale_button": {"en": "This button is out of date. Send /start to continue.", "am": "ይህ ቁልፍ ጊዜው አልፎበታል። ለመቀጠል /start ይላኩ።"},
    "error_generic": {"en": "😕 Something went wrong. Please try again.", "am": "😕 ችግር ተፈጥሯል። እባክዎ እንደገና ይሞክሩ።"},
    "blocked": {"en": "Your account is suspended. Contact support.", "am": "መለያዎ ታግዷል። ድጋፍ ያግኙ።"},
    "maintenance": {"en": "🛠 We are updating the service. Please try again soon.", "am": "🛠 አገልግሎቱን እያሻሻልን ነው። እባክዎ ትንሽ ቆይተው ይሞክሩ።"},
    "open": {"en": "Open", "am": "ክፍት"},
    "closed": {"en": "Closed", "am": "ዝግ"},
    "sold_out": {"en": "Sold out", "am": "አልቋል"},
    "new": {"en": "new", "am": "አዲስ"},
    "min_order_note": {"en": "Minimum order: {n}", "am": "ዝቅተኛ ትዕዛዝ፦ {n}"},
    "id_text": {"en": "Your Telegram ID: <code>{id}</code>", "am": "የቴሌግራም መታወቂያዎ፦ <code>{id}</code>"},
})
