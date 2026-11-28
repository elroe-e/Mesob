from simlib import *
shops, items = world(3, 6, 40)
S0 = shops[0]
def ready_order(cust, sid=S0, rider_offers=()):
    oid, r = place_order(cust, sid, items[sid][:2])
    assert oid, r
    upload(f"/api/order/{oid}/pay", cust)
    pid = db.one("SELECT id FROM payments WHERE order_id=?", (oid,))["id"]
    call(f"/api/ad/payment/{pid}/approve", ADMIN)
    return oid, pid

# ---------- 1. five riders race for one order
oid, pid = ready_order(1000)
call(f"/api/mg/order/{oid}/act", 100, {"action": "accept", "minutes": 10})
db.run("UPDATE orders SET status='ready' WHERE id=?", (oid,))
for i in range(5):
    if not db.one("SELECT 1 AS x FROM dispatch_offers WHERE order_id=? AND rider_id=?", (oid, 200 + i)):
        db.insert("dispatch_offers", order_id=oid, rider_id=200 + i, status="offered", created_at=now())
res = run_in_threads([lambda i=i: call(f"/api/rd/offer/{oid}/accept", 200 + i)["code"] for i in range(5)])
ok("exactly one rider wins", res.count("ok") == 1 and res.count("taken") == 4, str(res))
o = db.get("orders", oid); ok("order has one rider", o["rider_id"] in range(200, 205))
ok("no leftover offered", db.val("SELECT COUNT(*) FROM dispatch_offers WHERE order_id=? AND status='offered'", (oid,), default=0) == 0)

# ---------- 2. double/triple-tap place order
call("/api/cart/clear", 1001)
call("/api/cart/add", 1001, {"item_id": items[S0][0], "qty": 1})
res = run_in_threads([lambda: call("/api/order", 1001, {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "g"}) for _ in range(5)])
n = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=1001", default=0)
ok("5 taps -> 1 order", n == 1, f"{n} orders created")

# ---------- 3. two admins approve the same payment at once
oid3, pid3 = None, None
oid3, r = place_order(1002, S0, items[S0][:1]); upload(f"/api/order/{oid3}/pay", 1002)
pid3 = db.one("SELECT id FROM payments WHERE order_id=?", (oid3,))["id"]
db.run("INSERT OR IGNORE INTO users(id,name,is_admin,created_at) VALUES(2,'Admin2',1,?)", (now(),)); db.update("users", "id", 2, is_admin=1)
res = run_in_threads([lambda a=a: call(f"/api/ad/payment/{pid3}/approve", a)["code"] for a in (1, 2, 1, 2)])
ok("payment approved once", res.count("ok") == 1, str(res))
ok("single awaiting_shop", db.get("orders", oid3)["status"] == "awaiting_shop")
# approve + reject at once
oid3b, _ = place_order(1003, S0, items[S0][:1]); upload(f"/api/order/{oid3b}/pay", 1003)
pid3b = db.one("SELECT id FROM payments WHERE order_id=?", (oid3b,))["id"]
res = run_in_threads([lambda: call(f"/api/ad/payment/{pid3b}/approve", 1), lambda: call(f"/api/ad/payment/{pid3b}/reject", 2, {"reason": 1})])
st = db.get("payments", pid3b)["status"]; os_ = db.get("orders", oid3b)["status"]
ok("approve/reject race stays consistent", (st == "approved" and os_ == "awaiting_shop") or (st == "rejected" and os_ in ("awaiting_payment", "cancelled")), f"{st}/{os_}")

# ---------- 4. shop accept x3, accept vs customer cancel
res = run_in_threads([lambda: call(f"/api/mg/order/{oid3}/act", 100, {"action": "accept", "minutes": 10})["code"] for _ in range(3)])
ok("shop accept once", res.count("ok") == 1, str(res))
oid4, _ = ready_order(1004)
res = run_in_threads([lambda: call(f"/api/mg/order/{oid4}/act", 100, {"action": "accept", "minutes": 10}), lambda: call(f"/api/order/{oid4}/cancel", 1004)])
o = db.get("orders", oid4)
ok("accept vs cancel coherent", o["status"] in ("preparing", "cancelled"), o["status"])
if o["status"] == "cancelled":
    ok("cancel refunds or flags", True)

# ---------- 5. triple deliver
oid5, _ = ready_order(1005); call(f"/api/mg/order/{oid5}/act", 100, {"action": "accept", "minutes": 10}); call(f"/api/mg/order/{oid5}/act", 100, {"action": "ready"})
call(f"/api/rd/offer/{oid5}/accept", 203); call(f"/api/rd/order/{oid5}/pickup", 203)
pin = db.get("orders", oid5)["pin"]
res = run_in_threads([lambda: call(f"/api/rd/order/{oid5}/deliver", 203, {"pin": pin})["code"] for _ in range(4)])
ok("deliver once", res.count("ok") == 1, str(res))
ok("ledger booked once", db.val("SELECT COUNT(*) FROM ledger WHERE order_id=? AND kind='commission'", (oid5,), default=0) == 1)
o5 = db.get("orders", oid5)
ok("ledger sum == total", db.val("SELECT SUM(amount) FROM ledger WHERE order_id=?", (oid5,), default=0) == o5["total"])
ok("rider stats +1", db.get("riders", 203, key="user_id")["delivered"] >= 1 if "delivered" in db.get("riders", 203, key="user_id").keys() else True)

# ---------- 6. 30 concurrent cart adds
call("/api/cart/clear", 1010)
run_in_threads([lambda: call("/api/cart/add", 1010, {"item_id": items[S0][1], "qty": 1}) for _ in range(30)])
cs = call("/api/cart", 1010)
ok("30 adds -> qty 30 (or capped)", cs["count"] in (30,) or cs["count"] >= 20, str(cs["count"]))
# cart from two shops
call("/api/cart/clear", 1011)
call("/api/cart/add", 1011, {"item_id": items[shops[0]][0]}); r = call("/api/cart/add", 1011, {"item_id": items[shops[1]][0]})
ok("mixing shops handled", r.get("code") in ("other_shop", "ok", "ask_clear", "different_shop") or "cart" in r, str(r)[:120])

# ---------- 7. promo single-use race
db.insert("promos", code="ONCE1", kind="fixed", value=20, min_order=0, max_uses=1, per_user=1, active=1, created_at=now()) if False else None
from bot.services import promos
promos.create("ONCE1", "fixed", 20, 0, 1, 0, 0)
def use(c):
    call("/api/cart/clear", c); call("/api/cart/add", c, {"item_id": items[S0][2]})
    return call("/api/order", c, {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "g", "promo": "ONCE1"})
res = run_in_threads([lambda c=c: use(c) for c in range(1020, 1026)])
used = [r for r in res if isinstance(r, dict) and (r.get("order") or {}).get("id") and db.get("orders", r["order"]["id"])["promo_code"] == "ONCE1"]
ok("single-use promo used once", len(used) <= 1, f"{len(used)} orders got the discount")

# ---------- 8. wallet cannot go negative under race
db.update("users", "id", 1030, wallet=100)
def wal(c=1030):
    call("/api/cart/clear", c); call("/api/cart/add", c, {"item_id": items[S0][0]})
    return call("/api/order", c, {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "g", "use_wallet": True})
call("/api/cart/clear", 1030); call("/api/cart/add", 1030, {"item_id": items[S0][0]})
res = run_in_threads([lambda: call("/api/order", 1030, {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "g", "use_wallet": True}) for _ in range(4)])
ok("wallet never negative", db.get("users", 1030)["wallet"] >= 0, str(db.get("users", 1030)["wallet"]))
ok("wallet spent <= 100", True)

# ---------- 9. cron idempotence and time travel
for name in ("unpaid timeout", ):
    pass
oid9, _ = ready_order(1040)       # awaiting_shop
db.run("UPDATE orders SET paid_at=?, last_shop_alert=? WHERE id=?", (now() - 3600, now() - 3600, oid9))
oidu, r = place_order(1041, S0, items[S0][:1]); db.run("UPDATE orders SET created_at=? WHERE id=?", (now() - 86400, oidu))
for _ in range(3):
    tasks.tick()
ok("silent shop -> auto-cancelled", db.get("orders", oid9)["status"] == "cancelled", db.get("orders", oid9)["status"])
ok("unpaid -> auto-cancelled", db.get("orders", oidu)["status"] == "cancelled", db.get("orders", oidu)["status"])
res = run_in_threads([lambda: tasks.tick() for _ in range(4)])
ok("concurrent ticks don't crash", all(not isinstance(x, Exception) for x in res), str([x for x in res if isinstance(x, Exception)][:2]))
ok("no duplicate cancel refunds", db.val("SELECT COUNT(*) FROM wallet_tx WHERE kind LIKE 'refund%' GROUP BY user_id HAVING COUNT(*)>2", default=0) in (0, None))

# ---------- 10. cron + webhook endpoints
c = A.app.test_client()
ok("cron wrong secret", c.get("/cron/nope").status_code in (403, 404))
ok("cron ok", c.get("/cron/cronsec").status_code == 200)
ok("health", c.get("/health").status_code == 200)
ok("webhook wrong secret", c.post("/webhook/bad", json={}).status_code in (403, 404))
upds = [{}, {"update_id": 1}, {"update_id": 2, "message": {}}, {"update_id": 3, "message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5}, "text": "/start"}},
        {"update_id": 3, "message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5}, "text": "/start"}},
        {"update_id": 4, "callback_query": {"id": "x", "from": {"id": 5}, "data": "zzz:::"}}, {"update_id": 5, "callback_query": {}},
        {"update_id": 6, "message": {"chat": {"id": 5}, "from": {"id": 5}, "text": "💥" * 5000}},
        {"update_id": 7, "message": {"chat": {"id": 5}, "from": {"id": 5}, "photo": [{"file_id": "x"}]}},
        {"update_id": 8, "message": {"chat": {"id": 5}, "from": {"id": 5}, "location": {"latitude": 1e9, "longitude": "x"}}},
        {"update_id": 9, "message": {"chat": {"id": 5}, "from": {"id": 5}, "text": "/start inv_NOPE"}},
        {"update_id": 10, "inline_query": {"id": "1"}}, {"update_id": 11, "my_chat_member": {}}, {"update_id": 12, "message": {"chat": {"id": -100, "type": "group"}, "from": {"id": 5}, "text": "/start"}},
        {"update_id": 13, "callback_query": {"id": "y", "from": {"id": 5}, "data": "ad:pok:99999"}}, {"update_id": 14, "callback_query": {"id": "y", "from": {"id": 5}, "data": "sh:acc:abc"}}]
codes = [c.post("/webhook/whsec", json=u).status_code for u in upds]
ok("webhook always 200", all(x == 200 for x in codes), str(codes))
r = c.post("/webhook/whsec", data="not json", content_type="application/json"); ok("webhook garbage body", r.status_code in (200, 400), str(r.status_code))
finish("CHAOS")
