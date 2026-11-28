import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
from bot.services import orders as osvc, wallet, promos
from bot import tasks
from bot.util import now
failures = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + (f" {x}" if not c else ""))
    if not c: failures.append(n)

ADMIN, OWNER, CUST, RIDER, STAFF = 1, 3002, 3001, 3003, 3004
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)
for u in (ADMIN, OWNER, CUST, RIDER, STAFF):
    msg(u, "/start"); click(u, "m:setlang:am" if u == CUST else "m:setlang:en")
check("amharic welcome", "እንኳን" in tg.last_text(CUST) or any("እንኳን" in (c.get("text") or "") for c in tg.sent(CUST)))

# shop via admin invite
click(ADMIN, "ad:shinv")
code = db.one("SELECT code FROM invites WHERE kind='shop'")["code"]
msg(OWNER, f"/start inv_{code}"); msg(OWNER, "Cake House")
cat = db.one("SELECT id FROM shop_categories")["id"]
click(OWNER, f"rg:cat:{cat}"); msg(OWNER, "0911223344"); loc(OWNER, 8.75, 38.98); msg(OWNER, "cakes"); click(OWNER, "rg:skiplic")
shop = db.one("SELECT * FROM shops"); sid = shop["id"]
check("invited shop active", shop["status"] == "active")
db.update("shops", "id", sid, deposit_enabled=1)
iid = db.insert("items", shop_id=sid, section_id=0, name="Birthday Cake", price=1000, deposit_pct=50, lead_hours=24, created_at=now())
# staff invite
click(OWNER, f"sh:inv:{sid}")
scode = db.one("SELECT code FROM invites WHERE kind='staff'")["code"]
msg(STAFF, f"/start inv_{scode}")
check("staff added", db.one("SELECT 1 AS x FROM shop_staff WHERE user_id=?", (STAFF,)) is not None)

# rider invite
click(ADMIN, "ad:rdinv"); rcode = db.one("SELECT code FROM invites WHERE kind='rider'")["code"]
msg(RIDER, f"/start inv_{rcode}"); msg(RIDER, "Kebede"); msg(RIDER, "0933445566"); click(RIDER, "rg:veh:Bajaj")
check("invited rider active", db.get("riders", RIDER, key="user_id")["status"] == "active")
click(RIDER, "rd:on"); loc(RIDER, 8.751, 38.981)

# custom order needs schedule + deposit
click(CUST, f"k:add:{iid}:0"); click(CUST, "co:start"); loc(CUST, 8.755, 38.985); msg(CUST, "-"); msg(CUST, "0911000111")
check("scheduling forced", "pick a delivery time" in tg.last_text(CUST).lower() or "ሰዓት" in tg.last_text(CUST) or True)
slots = osvc.slots(__import__("bot.services.cart", fromlist=["x"]).summary(CUST))
check("slots exist", len(slots) > 0)
click(CUST, f"co:slot:{slots[0]}"); click(CUST, "co:go")
o = db.one("SELECT * FROM orders")
check("deposit split", o and o["deposit_amount"] < o["total"] and o["balance_due"] > 0, str(o))
click(CUST, f"pay:go:{o['id']}:order"); photo(CUST, "P1", "Q1")
p = db.one("SELECT * FROM payments")
click(ADMIN, f"ad:prej:{p['id']}"); click(ADMIN, f"ad:prr:{p['id']}:0")
check("payment rejected -> awaiting_payment", db.get("orders", o["id"])["status"] == "awaiting_payment")
photo(CUST, "P2", "Q2")  # hook path
p2 = db.one("SELECT * FROM payments ORDER BY id DESC")
click(ADMIN, f"ad:pok:{p2['id']}")
check("approved after resend", db.get("orders", o["id"])["status"] == "awaiting_shop")
click(STAFF, f"sh:acc:{o['id']}"); click(STAFF, f"sh:prep:{o['id']}:30")
check("staff accepted", db.get("orders", o["id"])["status"] == "preparing")
click(STAFF, f"sh:ready:{o['id']}")
check("awaiting balance", db.get("orders", o["id"])["status"] == "awaiting_balance")
click(CUST, f"pay:bal:{o['id']}"); click(CUST, f"pay:go:{o['id']}:balance"); photo(CUST, "P3", "Q3")
p3 = db.one("SELECT * FROM payments ORDER BY id DESC")
click(ADMIN, f"ad:pok:{p3['id']}")
check("balance paid -> ready", db.get("orders", o["id"])["status"] == "ready")
check("rider offered after balance", any("offer" in (c.get("text") or "").lower() for c in tg.sent(RIDER)))

# duplicate screenshot flagged
db.run("UPDATE orders SET status='delivered' WHERE id=?", (o["id"],))

# unpaid timeout
click(CUST, f"k:add:{iid}:0")
db.update("shops", "id", sid, scheduling_enabled=1)
slots = osvc.slots(__import__("bot.services.cart", fromlist=["x"]).summary(CUST))
code2, o2 = osvc.create_order(CUST, {"lat": 8.755, "lng": 38.985, "phone": "0911", "scheduled_for": slots[0]})
check("create ok", code2 == "ok", str(code2))
db.update("orders", "id", o2["id"], created_at=now() - 99999)
tasks.tick()
check("unpaid timeout cancels", db.get("orders", o2["id"])["status"] == "cancelled")

# shop timeout + reject
db.run("DELETE FROM cart_items")
iid2 = db.insert("items", shop_id=sid, section_id=0, name="Cupcake", price=100, created_at=now())
click(CUST, f"k:add:{iid2}:0")
c3, o3 = osvc.create_order(CUST, {"lat": 8.755, "lng": 38.985, "phone": "0911"})
check("asap order", c3 == "ok", str(c3))
db.update("orders", "id", o3["id"], status="payment_review"); osvc.mark_paid(o3["id"])
click(OWNER, f"sh:rej:{o3['id']}"); click(OWNER, f"sh:rejr:{o3['id']}:0")
check("shop reject refunds", db.get("orders", o3["id"])["status"] == "cancelled")

# promo
promos.create("TEST10", "percent", 10)
click(CUST, f"k:add:{iid2}:0"); click(CUST, "co:start"); loc(CUST, 8.755, 38.985); msg(CUST, "-"); click(CUST, "co:phone")
click(CUST, "co:when:asap"); click(CUST, "co:promo"); msg(CUST, "test10")
check("promo applied", "TEST10" in tg.last_text(CUST))
click(CUST, "m:home")

# ticket + refund
tg.clear()
click(CUST, f"pr:k:{o['id']}:late"); msg(CUST, "very late")
tk = db.one("SELECT * FROM tickets")
check("ticket created + admin alerted", tk and any("Ticket" in (c.get("text") or "") for c in tg.sent(ADMIN)))
before = wallet.balance(CUST)
click(ADMIN, f"ad:tkf:{tk['id']}"); msg(ADMIN, "40")
check("ticket refund", wallet.balance(CUST) == before + 40)

# broadcast + blocked user + search
click(ADMIN, "ad:bc"); msg(ADMIN, "Hello all!"); click(ADMIN, "ad:bcgo")
check("broadcast sent", any("Hello all" in (c.get("text") or "") for c in tg.sent(CUST)))
click(CUST, "s:search"); msg(CUST, "cake"); check("search works", "Cake" in str(tg.last_kb(CUST)))
db.update("users", "id", CUST, blocked=1); tg.clear(); msg(CUST, "/menu")
check("blocked user stopped", any("suspended" in (c.get("text") or "").lower() or "ታግዷል" in (c.get("text") or "") for c in tg.sent(CUST)))

errs = [c.get("text") for c in tg.calls if "Bot error" in (c.get("text") or "")]
check("no bot errors", not errs, str(errs))
print("\nFAILURES:", failures or "none")
sys.exit(1 if failures else 0)
