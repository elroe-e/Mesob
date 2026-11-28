from simlib import *
import simlib
shops, items = world(2, 3, 6)
S = shops[0]
H = "<ZZ>&<b>"
orig = simlib.init_data
simlib.init_data = lambda uid, name=H: orig(uid, name)
import simlib as sl
db.run("UPDATE shops SET name=? WHERE id=?", ("Shop"+H, S))
db.run("UPDATE items SET name=? WHERE shop_id=?", ("Item"+H, S))
call("/api/cart/clear", 3000)
r = call("/api/cart/add", 3000, {"item_id": items[S][0], "qty": 1, "note": "note"+H}); print(r.get("code"))
r = call("/api/order", 3000, {"lat": 8.755, "lng": 38.985, "phone": "0911"+H, "landmark": "near"+H, "note": "n"+H})
oid = (r.get("order") or {}).get("id"); print("order", oid)
upload(f"/api/order/{oid}/pay", 3000)
call(f"/api/order/{oid}/chat/send", 3000, {"text": "hi"+H})
call("/api/ticket/new" if False else f"/api/order/{oid}/problem", 3000, {"kind": "late", "text": "t"+H})
call("/api/ad/msg/save", ADMIN, {"key": "x", "text": H})
for p in db.q("SELECT id FROM payments"): call(f"/api/ad/payment/{p['id']}/approve", ADMIN, {})
call(f"/api/mg/order/{oid}/act", 100, {"action": "accept", "minutes": 10})
tasks.tick() if hasattr(tasks, "tick") else None
bad = [c for c in tg.calls if c["method"] in ("sendMessage", "editMessageText", "sendPhoto") and c.get("parse_mode") == "HTML"
       and any("<ZZ>" in str(c.get(k, "")) or "<b>" in str(c.get(k, "")).replace("<b>", "", 0) and False for k in ("text", "caption"))]
# also exercise rider assignment/pickup/delivery/referral messages
call(f"/api/mg/order/{oid}/act", 100, {"action": "ready"})
tasks.tick()
for rid in (200, 201):
    call("/api/rd/online", rid, {"online": True}); call(f"/api/rd/offer/{oid}/accept", rid, {})
ok("sent some messages", len(tg.calls) > 3, str(len(tg.calls)))
ok("no raw <ZZ> in HTML-mode Telegram messages", not bad, "\n".join(str(b.get("text") or b.get("caption"))[:160] for b in bad[:3]))
finish("XSS")
