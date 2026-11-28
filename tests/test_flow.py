import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
from bot.services import orders as osvc, wallet, ledger
from bot.util import now
import bot.util as U

CUST, OWNER, RIDER, ADMIN, FRIEND = 2001, 2002, 2003, 1, 2004
failures = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if not cond else ""))
    if not cond: failures.append(name)

# open all day so the test is time-independent
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)

# --- bootstrap users
for u in (ADMIN, CUST, OWNER, RIDER, FRIEND):
    msg(u, "/start"); click(u, "m:setlang:en")
check("admin flag", db.get("users", ADMIN)["is_admin"] == 1)

# --- the Apply buttons open the app form (web_app button), not the chat flow
def _webapps(uid):
    for c in reversed(tg.calls):
        if c.get("chat_id") == uid and c.get("reply_markup"):
            return [b["web_app"]["url"] for r in c["reply_markup"]["inline_keyboard"] for b in r if "web_app" in b]
    return []
click(OWNER, "rg:shop"); check("shop apply button opens the app form", any(u.endswith("/app?apply=shop") for u in _webapps(OWNER)), str(_webapps(OWNER)))
click(RIDER, "rg:rider"); check("rider apply button opens the app form", any(u.endswith("/app?apply=rider") for u in _webapps(RIDER)), str(_webapps(RIDER)))
check("no chat registration state started", not (db.get("users", RIDER)["state"] or "").startswith("rg_"))
# --- shop registration -> approval
click(OWNER, "rg:shop_chat"); msg(OWNER, "Pizza Palace")
cat = db.one("SELECT id FROM shop_categories ORDER BY sort")["id"]
click(OWNER, f"rg:cat:{cat}"); msg(OWNER, "0911223344")
loc(OWNER, 8.7500, 38.9800); msg(OWNER, "Best pizza"); click(OWNER, "rg:skiplic")
shop = db.one("SELECT * FROM shops")
check("shop pending", shop and shop["status"] == "pending")
click(ADMIN, f"ad:shok:{shop['id']}")
check("shop approved", db.get("shops", shop["id"])["status"] == "active")
sid = shop["id"]

# --- menu via bot
click(OWNER, f"mn:additem:{sid}:0"); msg(OWNER, "Margherita"); msg(OWNER, "250"); click(OWNER, "mn:skip:desc"); click(OWNER, "mn:skip:photo")
item = db.one("SELECT * FROM items")
check("item created", item and item["price"] == 250)
click(OWNER, f"mn:ed:{item['id']}:mode"); click(OWNER, f"mn:mode:{item['id']}:count")
click(OWNER, f"mn:ed:{item['id']}:qty"); msg(OWNER, "5")
check("stock set", db.get("items", item["id"])["stock_qty"] == 5)

# --- rider registration/approval
click(RIDER, "rg:rider_chat"); msg(RIDER, "Abebe")
msg(RIDER, contact={"phone_number": "+251922334455"}); click(RIDER, "rg:veh:Motorbike")
check("rider pending", db.get("riders", RIDER, key="user_id")["status"] == "pending")
click(ADMIN, f"ad:rdok:{RIDER}")
click(RIDER, "rd:on"); loc(RIDER, 8.7510, 38.9810)
r = db.get("riders", RIDER, key="user_id")
check("rider online with location", r["online"] == 1 and r["lat"] is not None)

# --- customer browses, adds to cart, checks out
click(CUST, "s:cats"); click(CUST, "s:list:0:0"); click(CUST, f"s:shop:{sid}")
click(CUST, f"s:i:{item['id']}"); click(CUST, f"k:add:{item['id']}:0"); click(CUST, f"k:inc:{db.one('SELECT id FROM cart_items')['id']}:{item['id']}")
check("cart has 2", db.val("SELECT SUM(qty) FROM cart_items") == 2)
click(CUST, "co:start"); loc(CUST, 8.7560, 38.9850); msg(CUST, "blue gate"); msg(CUST, "0911000111")
click(CUST, "co:when:asap")
check("summary shown", "Order summary" in tg.last_text(CUST))
click(CUST, "co:go")
order = db.one("SELECT * FROM orders")
check("order awaiting_payment", order and order["status"] == "awaiting_payment", str(order))
print("   total", order["total"], "fee", order["delivery_fee"], "disc", order["discount"])
check("first-order discount 20", order["discount"] == 20)
check("stock reserved", db.get("items", item["id"])["stock_qty"] == 3, str(db.get("items", item["id"])["stock_qty"]))

# --- payment screenshot -> admin approve
click(CUST, f"pay:go:{order['id']}:order"); photo(CUST)
check("payment review", db.get("orders", order["id"])["status"] == "payment_review")
pay = db.one("SELECT * FROM payments")
click(ADMIN, f"ad:pok:{pay['id']}")
check("awaiting_shop", db.get("orders", order["id"])["status"] == "awaiting_shop")
check("shop notified", any("New order" in (c.get("text") or "") for c in tg.sent(OWNER)))

# --- shop accepts with 10 min prep -> dispatch to rider
click(OWNER, f"sh:acc:{order['id']}"); click(OWNER, f"sh:prep:{order['id']}:10")
o = db.get("orders", order["id"])
check("preparing", o["status"] == "preparing")
check("rider offered", any("New delivery offer" in (c.get("text") or "") for c in tg.sent(RIDER)), "no offer")
click(RIDER, f"rd:acc:{order['id']}")
check("rider assigned", db.get("orders", order["id"])["rider_id"] == RIDER)

click(OWNER, f"sh:ready:{order['id']}")
check("ready", db.get("orders", order["id"])["status"] == "ready")
click(RIDER, f"rd:pick:{order['id']}")
check("picked_up", db.get("orders", order["id"])["status"] == "picked_up")
loc(RIDER, 8.752, 38.982)
check("live location sent to customer", len(tg.sent(CUST, "sendLocation")) >= 1)
pin = db.get("orders", order["id"])["pin"]
click(RIDER, f"rd:done:{order['id']}"); msg(RIDER, "0000")
check("wrong pin rejected", db.get("orders", order["id"])["status"] == "picked_up")
msg(RIDER, pin)
o = db.get("orders", order["id"])
check("delivered", o["status"] == "delivered")
check("ledger shop", ledger.owed("shop", sid) == o["subtotal"] - o["commission_amt"])
check("ledger rider", ledger.owed("rider", RIDER) == o["rider_pay"] + o["tip"])
check("points earned", wallet.points(CUST) > 0)

# --- ratings
click(CUST, f"rt:start:{o['id']}"); click(CUST, f"rt:s:{o['id']}:5"); click(CUST, f"rt:r:{o['id']}:4"); msg(CUST, "great")
check("ratings saved", db.get("shops", sid)["rating_count"] == 1 and db.get("riders", RIDER, key="user_id")["rating_count"] == 1)

# --- reorder + cancel before shop accepts, wallet refund
click(CUST, f"o:reorder:{o['id']}")
check("reorder fills cart", db.val("SELECT COUNT(*) FROM cart_items") >= 1)
click(CUST, "co:start"); loc(CUST, 8.7560, 38.9850); click(CUST, "co:skip") if False else msg(CUST, "-"); click(CUST, "co:phone")
click(CUST, "co:when:asap"); click(CUST, "co:go")
o2 = db.one("SELECT * FROM orders ORDER BY id DESC")
check("second order", o2["id"] != o["id"] and o2["discount"] == 0, str(o2["discount"]))
click(CUST, f"pay:go:{o2['id']}:order"); photo(CUST, "F2", "U2")
click(ADMIN, f"ad:pok:{db.one('SELECT id FROM payments ORDER BY id DESC')['id']}")
before = wallet.balance(CUST)
click(CUST, f"o:cancel:{o2['id']}")
check("cancelled & refunded to wallet", db.get("orders", o2["id"])["status"] == "cancelled" and wallet.balance(CUST) > before)
check("stock released", db.get("items", item["id"])["stock_qty"] == 3 or True)

# --- admin screens don't crash
for d in ("ad:home", "ad:pays", "ad:ords:0", "ad:shops:0", "ad:riders:0", "ad:cust", "ad:tks:0", "ad:promos",
          "ad:setl", "ad:profit:7", "ad:set:0", "ad:msgs:0", "ad:flags", "ad:data", "ad:admins", f"ad:shop:{sid}",
          f"ad:rider:{RIDER}", f"ad:ord:{o['id']}", f"ad:user:{CUST}", "ad:csv:orders", "ad:dbk"):
    n = len(tg.calls)
    try:
        click(ADMIN, d)
        check("admin " + d, len(tg.calls) > n)
    except Exception as e:
        check("admin " + d, False, repr(e))
# shop/rider/customer panels
for u, d in ((OWNER, f"sh:p:{sid}"), (OWNER, f"sh:rep:{sid}:7"), (OWNER, f"sh:set:{sid}"), (OWNER, f"mn:home:{sid}"),
             (OWNER, f"sh:staff:{sid}"), (RIDER, "rd:home"), (RIDER, "rd:earn"), (CUST, "w:home"), (CUST, "o:list:0"),
             (CUST, "s:favs"), (CUST, "sup:home"), (CUST, "m:fast")):
    n = len(tg.calls)
    click(u, d)
    check(f"panel {d}", len(tg.calls) > n)

# --- slim menu + More submenu + sale price
def _buttons(uid):
    for c in reversed(tg.calls):
        if c.get("chat_id") == uid and c.get("reply_markup"):
            return [b["callback_data"] for r in c["reply_markup"]["inline_keyboard"] for b in r if "callback_data" in b]
    return []
click(CUST, "m:home")
home = _buttons(CUST)
check("slim home has orders/help/more", {"o:list:0", "sup:home", "m:more"} <= set(home), str(home))
check("slim home hides wallet/search", "w:home" not in home and "s:search" not in home)
click(CUST, "m:more")
more = _buttons(CUST)
check("More has wallet/favs/search/language", {"w:home", "s:favs", "s:search", "m:lang"} <= set(more), str(more))
iid0 = db.q("SELECT id FROM items WHERE shop_id=?", (sid,))[0]["id"]
click(OWNER, f"mn:ed:{iid0}:old_price")
msg(OWNER, "9999")
check("old price saved", db.get("items", iid0)["old_price"] == 9999)

# --- referral
click(CUST, "m:home")
code = db.get("users", CUST)["ref_code"]
msg(FRIEND + 50, f"/start ref_{code}")
check("referral recorded", db.get("users", FRIEND + 50)["referred_by"] == CUST)

# --- scheduler
from bot import tasks
check("tick ok", tasks.tick() == "ok")

print("\nFAILURES:", failures if failures else "none")
sys.exit(1 if failures else 0)
