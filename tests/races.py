import threading, logging
from simlib import *
logging.disable(logging.CRITICAL)
shops, items = world(1, 3, 4); S = shops[0]
own = db.one("SELECT owner_id FROM shops WHERE id=?", (S,))["owner_id"]
def par(fns):
    res = [None] * len(fns); ths = []
    def run(i, f):
        try: res[i] = f()
        except Exception as e: res[i] = ("EXC", repr(e)[:80])
    for i, f in enumerate(fns): ths.append(threading.Thread(target=run, args=(i, f)))
    [t.start() for t in ths]; [t.join() for t in ths]
    return res
# 1) one customer double/triple taps "Place order"
C = 1000
call("/api/cart/clear", C, {}) if False else None
for it in items[S][:1]: call("/api/cart/add", C, {"item_id": it, "qty": 1})
before = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=?", (C,), default=0)
body = {"lat": 8.75, "lng": 38.98, "phone": "0911223344"}
r = par([lambda: call("/api/order", C, body) for _ in range(5)])
made = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=?", (C,), default=0) - before
ok("5 parallel place-order taps -> exactly 1 order", made == 1, f"made={made} results={[x.get('code') if isinstance(x, dict) else x for x in r]}")
# 2) shop accepts the same order from 2 phones
oid = db.val("SELECT id FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 1", (C,))
db.run("UPDATE orders SET status='awaiting_shop', paid_at=? WHERE id=?", (now(), oid))
r = par([lambda: call(f"/api/mg/order/{oid}/act", own, {"action": "accept", "minutes": 20}) for _ in range(4)])
okc = [x for x in r if isinstance(x, dict) and x.get("code") == "ok"]
ok("4 parallel accepts -> one wins", len(okc) == 1, str([x if not isinstance(x, dict) else x.get("code") for x in r]))
# 3) two riders tap accept on the same offer
db.run("UPDATE orders SET status='ready', rider_id=0 WHERE id=?", (oid,))
for rid in (200, 201):
    db.run("INSERT INTO dispatch_offers(order_id,rider_id,status,created_at) VALUES(?,?,?,?)", (oid, rid, "offered", now()))
r = par([lambda: call(f"/api/rd/offer/{oid}/accept", 200, {}), lambda: call(f"/api/rd/offer/{oid}/accept", 201, {})])
okc = [x for x in r if isinstance(x, dict) and x.get("code") == "ok"]
ok("two riders accept -> exactly one gets it", len(okc) == 1 and db.val("SELECT rider_id FROM orders WHERE id=?", (oid,)) in (200, 201), str(r)[:200])
# 4) limited stock: 5 customers race for the last 2 units
it = items[S][1]
db.run("UPDATE items SET stock_mode='count', stock_qty=2 WHERE id=?", (it,))
users = [3000 + i for i in range(5)]
for u in users: call("/api/cart/add", u, {"item_id": it, "qty": 1})
r = par([lambda u=u: call("/api/order", u, body) for u in users])
sold = db.val("SELECT COUNT(*) FROM orders WHERE customer_id>=3000 AND customer_id<3005", default=0)
left = db.val("SELECT stock_qty FROM items WHERE id=?", (it,))
ok("oversell protection (2 in stock, 5 buyers)", sold <= 2 and left >= 0, f"sold={sold} left={left}")
# 5) wallet: double spend
db.run("INSERT OR IGNORE INTO wallets(user_id,balance) VALUES(4000,100)") if False else None
try:
    from bot.services import wallet
    wallet.credit(4000, 100, "test") if hasattr(wallet, "credit") else None
    bal0 = wallet.balance(4000)
    for u in (4000,): call("/api/cart/add", u, {"item_id": items[S][2], "qty": 1})
    r = par([lambda: call("/api/order", 4000, dict(body, use_wallet=True)) for _ in range(4)])
    bal1 = wallet.balance(4000)
    ok("wallet never goes negative under parallel orders", bal1 >= 0, f"{bal0}->{bal1}")
except Exception as e:
    print("wallet check skipped:", repr(e)[:80])
# 6) cancel vs deliver at the same moment
o3, _ = place_order(5000, S, items[S][:1])
db.run("UPDATE orders SET status='picked_up', rider_id=200 WHERE id=?", (o3,))
r = par([lambda: call(f"/api/order/{o3}/cancel", 5000, {}), lambda: call(f"/api/rd/order/{o3}/deliver", 200, {"pin": db.val("SELECT pin FROM orders WHERE id=?", (o3,))})])
st = db.val("SELECT status FROM orders WHERE id=?", (o3,))
ok("cancel vs deliver ends in ONE final state", st in ("cancelled", "delivered"), st)
# 7) money invariant: ledger
bad = db.val("SELECT COUNT(*) FROM orders WHERE total<0 OR delivery_fee<0 OR subtotal<0", default=0)
ok("no negative money fields", bad == 0, str(bad))
finish("races")
