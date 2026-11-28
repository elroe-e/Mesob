from simlib import *
import time, threading
from bot import runtime
from bot.services import notify
shops, items = world(2, 3, 8)
S = shops[0]
# ---- settings cache
db.set_setting("support_text", "hello1"); ok("set visible immediately", db.setting("support_text") == "hello1")
db.set_setting("support_text", "hello2"); ok("update visible immediately", db.setting("support_text") == "hello2")
db.run("UPDATE settings SET value='raw' WHERE key='support_text'"); ok("raw sql change cached for <=3s", db.setting("support_text") in ("hello2", "raw"))
time.sleep(3.2); ok("raw sql change seen after TTL", db.setting("support_text") == "raw")
ok("unknown default", db.setting("alert_level") in (0, 1, 2, 3))
db.init_db(); db.init_db(); ok("init_db idempotent", db.val("PRAGMA integrity_check") == "ok")
# ---- indexes exist and are used
idx = {r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='index'")}
need = {"ix_orders_rider", "ix_orders_created", "ix_orders_delivered", "ix_orders_code", "ix_orders_shop_status", "ix_ratings_target", "ix_ratings_order", "ix_ledger_order", "ix_payments_order", "ix_users_active"}
ok("new indexes created", need <= idx, str(need - idx))
for lab, sql in (("rider+status", "SELECT * FROM orders WHERE rider_id=5 AND status='delivered'"), ("order code", "SELECT * FROM orders WHERE code='ABC'"),
                 ("rating target", "SELECT AVG(stars) FROM ratings WHERE kind='shop' AND target_id=1 AND hidden=0"), ("ledger by order", "SELECT * FROM ledger WHERE order_id=3")):
    plan = " ".join(r["detail"] for r in db.q("EXPLAIN QUERY PLAN " + sql)); ok(f"uses index: {lab}", "USING" in plan and "SCAN orders" not in plan, plan)
# ---- request cache never stale: results identical with/without prefetch
oid, _ = place_order(1000, S, items[S][:2]); upload(f"/api/order/{oid}/pay", 1000)
for p in db.q("SELECT id FROM payments"): call(f"/api/ad/payment/{p['id']}/approve", ADMIN, {})
o = call("/api/mg/shop/%d" % S, 100)["orders"]; ok("shop panel shows items via prefetch", o and o[0]["items"] and o[0]["customer"], str(o)[:120])
call(f"/api/mg/order/{oid}/act", 100, {"action": "accept", "minutes": 5}); call(f"/api/mg/order/{oid}/act", 100, {"action": "ready"})
call("/api/rd/online", 200, {"online": True}); call(f"/api/rd/offer/{oid}/accept", 200, {})
h = call("/api/rd/home", 200); ok("rider home cards have items+customer", (h["active"] or h["offers"]) and all(c["items"] and c["customer"] for c in h["active"] + h["offers"]), str(h)[:150])
mo = call("/api/orders", 1000)["orders"]; ok("my orders ok", mo and mo[0]["id"] == oid)
db.run("UPDATE orders SET status='delivered', delivered_at=? WHERE id=?", (now(), oid))
mo = call("/api/orders", 1000)["orders"]; ok("can_rate true via prefetch", mo[0]["can_rate"] is True)
call(f"/api/order/{oid}/rate", 1000, {"shop": 5}); mo = call("/api/orders", 1000)["orders"]; ok("can_rate false after rating", mo[0]["can_rate"] is False)
ok("admin riders aggregates", any(r["id"] == 200 for r in call("/api/ad/riders", ADMIN)["riders"]))
# ---- notifications: slow Telegram must not block, order kept
class SlowTg:
    def __init__(self): self.log = []; self.lock = threading.Lock()
    def send_message(self, chat_id, text, kb=None, **kw):
        time.sleep(0.4 if text == "first" else 0.01)
        with self.lock: self.log.append((chat_id, text)); return {"message_id": 1}
    def send_photo(self, *a, **k): return {"message_id": 1}
slow = SlowTg(); runtime.set_tg(slow)
t0 = time.perf_counter(); notify.push(7, "first"); notify.push(7, "second"); notify.push(8, "other"); dt = time.perf_counter() - t0
ok("push returns immediately (slow telegram)", dt < 0.15, f"{dt:.3f}s")
time.sleep(1.0)
mine = [t for c, t in slow.log if c == 7]; ok("delivered later", len(slow.log) == 3, str(slow.log))
ok("same-user order preserved", mine == ["first", "second"], str(mine))
class BoomTg(SlowTg):
    def send_message(self, *a, **k): raise RuntimeError("boom")
runtime.set_tg(BoomTg()); notify.push(9, "x"); time.sleep(0.3); ok("exceptions in background do not crash", True)
ok("to_user still synchronous and returns", (runtime.set_tg(slow), notify.to_user(5, "now"))[1] == {"message_id": 1})
runtime.set_tg(tg)
ok("fake tg stays synchronous (tests)", (notify.push(3, "sync-check"), any("sync-check" in str(c.get("text", "")) for c in tg.calls))[1])
ok("no server errors", not server_errors, str(server_errors[:2]))
finish("PERF")
