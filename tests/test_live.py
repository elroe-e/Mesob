from simlib import *
shops, items = world(1, 2, 4); S = shops[0]
C, C2 = 1000, 1001
oid, _ = place_order(C, S, items[S][:1])
# ---- chat closed before a rider exists
ok("chat closed w/o rider", call(f"/api/order/{oid}/chat/send", C, {"text": "hi"})["code"] == "closed")
ok("chat history empty", call(f"/api/order/{oid}/chat", C)["messages"] == [])
db.run("UPDATE orders SET status='preparing', rider_id=200, lat=8.75, lng=38.98 WHERE id=?", (oid,))
ok("customer sends", call(f"/api/order/{oid}/chat/send", C, {"text": "Blue gate <b>x</b>"})["code"] == "ok")
ok("rider sees it", call(f"/api/rd/order/{oid}/chat", 200)["messages"][-1]["text"] == "Blue gate <b>x</b>" and not call(f"/api/rd/order/{oid}/chat", 200)["messages"][-1]["mine"])
ok("rider replies", call(f"/api/rd/order/{oid}/chat/send", 200, {"text": "ok 5 min"})["code"] == "ok")
m = call(f"/api/order/{oid}/chat", C); ok("customer sees both, order kept", [x["text"] for x in m["messages"]] == ["Blue gate <b>x</b>", "ok 5 min"] and m["messages"][1]["mine"] is False and m["live"])
ok("empty message rejected", call(f"/api/order/{oid}/chat/send", C, {"text": "   "})["code"] == "bad")
ok("long message trimmed", call(f"/api/order/{oid}/chat/send", C, {"text": "x" * 900})["code"] == "ok" and len(call(f"/api/order/{oid}/chat", C)["messages"][-1]["text"]) == 500)
ok("emoji + amharic", call(f"/api/order/{oid}/chat/send", C, {"text": "ሰላም 🙏"})["code"] == "ok" and call(f"/api/order/{oid}/chat", C)["messages"][-1]["text"] == "ሰላም 🙏")
ok("stranger cannot read/send", raw(f"/api/order/{oid}/chat", C2, json={}).status_code == 404 and call(f"/api/order/{oid}/chat/send", C2, {"text": "x"})["code"] == "bad")
ok("other rider cannot read/send", raw(f"/api/rd/order/{oid}/chat", 201, json={}).status_code == 403 and raw(f"/api/rd/order/{oid}/chat/send", 201, json={"text": "x"}).status_code == 403)
ok("non-JSON body safe", raw(f"/api/order/{oid}/chat/send", C, data="garbage", content_type="application/json").status_code in (200, 400))
db.run("UPDATE orders SET status='delivered' WHERE id=?", (oid,))
ok("closed after delivery (customer)", call(f"/api/order/{oid}/chat/send", C, {"text": "late"})["code"] == "closed")
ok("closed after delivery (rider)", call(f"/api/rd/order/{oid}/chat/send", 200, {"text": "late"})["code"] == "closed")
ok("history still readable", len(call(f"/api/order/{oid}/chat", C)["messages"]) == 4 and not call(f"/api/order/{oid}/chat", C)["live"])
# ---- map
o2, _ = place_order(C, S, items[S][:1])
db.run("UPDATE orders SET status='picked_up', rider_id=200, lat=8.75, lng=38.98 WHERE id=?", (o2,))
db.run("UPDATE riders SET lat=NULL, loc_at=0 WHERE user_id=200")
ok("no position -> found False", call(f"/api/order/{o2}/where", C)["found"] is False)
db.run("UPDATE riders SET lat=8.77, lng=38.99, loc_at=? WHERE user_id=200", (now() - 90,))
w = call(f"/api/order/{o2}/where", C); ok("position + age + drop", w["found"] and abs(w["lat"] - 8.77) < 1e-6 and 85 <= w["age"] <= 100 and w["drop"]["lat"] == 8.75, str(w))
db.run("UPDATE riders SET loc_at=? WHERE user_id=200", (now() - 2000,)); ok("very stale hidden", call(f"/api/order/{o2}/where", C)["found"] is False)
db.run("UPDATE riders SET loc_at=? WHERE user_id=200", (now(),))
ok("stranger cannot track", call(f"/api/order/{o2}/where", C2)["found"] is False)
db.run("UPDATE orders SET status='delivered' WHERE id=?", (o2,)); ok("no tracking after delivery", call(f"/api/order/{o2}/where", C)["found"] is False)
# rider-side map links
db.run("UPDATE orders SET status='picked_up', lat=8.75, lng=38.98 WHERE id=?", (o2,))
h = call("/api/rd/home", 200); j = [x for x in h["active"] if x["id"] == o2][0]
ok("rider drop-off link", "8.75" in j["drop_map"] and "38.98" in j["drop_map"] and j["picked"], j["drop_map"])
db.run("UPDATE orders SET lat=NULL, lng=NULL WHERE id=?", (o2,)); h = call("/api/rd/home", 200); j = [x for x in h["active"] if x["id"] == o2][0]
ok("no coords -> no broken link", j["drop_map"] == "")
ok("rider location warning flag", "loc_known" in h["rider"] or "loc_known" in h, str(list(h)[:8]))
finish("test_live")
