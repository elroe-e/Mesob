import io, json
from simlib import *
shops, items = world(1, 2, 4); S = shops[0]
C, C2 = 1000, 1001
# ---- places
ok("no places yet", call("/api/places", C)["places"] == [])
r = call("/api/places/save", C, {"label": "Home", "lat": 8.75, "lng": 38.98, "landmark": "Blue gate"}); ok("save", r["code"] == "ok" and r["places"][0]["landmark"] == "Blue gate")
r = call("/api/places/save", C, {"label": "home", "lat": 8.76, "lng": 38.99, "landmark": "x"}); ok("same label updates", len(r["places"]) == 1 and r["places"][0]["lat"] == 8.76)
for i in range(4): call("/api/places/save", C, {"label": f"P{i}", "lat": 8.7, "lng": 38.9})
ok("max 5", call("/api/places/save", C, {"label": "Six", "lat": 8.7, "lng": 38.9})["code"] == "limit" and len(call("/api/places", C)["places"]) == 5)
for bad in ({"label": "", "lat": 8, "lng": 38}, {"label": "X", "lat": 99, "lng": 38}, {"label": "X", "lat": 0, "lng": 0}, {"label": "X", "lat": "a", "lng": 1}, {"label": "X"}):
    ok(f"bad place {bad}", call("/api/places/save", C2, bad)["code"] == "bad_input")
ok("places are private", call("/api/places", C2)["places"] == [])
pid = call("/api/places", C)["places"][0]["id"]
call("/api/places/%d/delete" % pid, C2); ok("cannot delete others'", len(call("/api/places", C)["places"]) == 5)
call("/api/places/%d/delete" % pid, C); ok("delete mine", len(call("/api/places", C)["places"]) == 4)
ok("label trimmed to 20", len(call("/api/places/save", C2, {"label": "L" * 50, "lat": 8.7, "lng": 38.9})["places"][0]["label"]) == 20)
call("/api/cart/add", C, {"item_id": items[S][0], "qty": 1})
ok("quote carries places", len(call("/api/quote", C, {"lat": 8.75, "lng": 38.98}).get("places", [])) == 4)
# ---- tracking
oid, _ = place_order(C, S, items[S][:1])
ok("no track before pickup", call(f"/api/order/{oid}", C)["order"]["track"] is None)
db.run("UPDATE orders SET status='picked_up', rider_id=200, lat=8.75, lng=38.98 WHERE id=?", (oid,))
db.run("UPDATE riders SET lat=NULL, loc_at=0 WHERE user_id=200")
ok("unknown location", call(f"/api/order/{oid}", C)["order"]["track"] == {"known": False})
db.run("UPDATE riders SET lat=8.77, lng=38.98, loc_at=?, vehicle='Motorbike' WHERE user_id=200", (now(),))
t = call(f"/api/order/{oid}", C)["order"]["track"]; ok("eta + km", t["known"] and 1.5 < t["km"] < 3 and 1 <= t["eta_min"] <= 12, str(t))
db.run("UPDATE riders SET vehicle='Bicycle' WHERE user_id=200"); t2 = call(f"/api/order/{oid}", C)["order"]["track"]; ok("bicycle slower", t2["eta_min"] > t["eta_min"])
db.run("UPDATE riders SET loc_at=? WHERE user_id=200", (now() - 1000,)); ok("stale location hidden", call(f"/api/order/{oid}", C)["order"]["track"] == {"known": False})
ok("other customers cannot read the order", raw(f"/api/order/{oid}", C2, json={}).status_code in (403, 404))
# ---- earnings
for k in range(3):
    o, _ = place_order(C, S, items[S][:1]); db.run("UPDATE orders SET status='delivered', rider_id=200, delivered_at=?, rider_pay=60, tip=10 WHERE id=?", (now() - k * 86400 * 2, o))
db.run("INSERT INTO settlements(party,party_id,amount,note,paid_by,created_at) VALUES('rider',200,500,'Telebirr',1,?)", (now(),))
e = call("/api/rd/earnings", 200); ok("today", e["today"]["n"] == 1 and e["today"]["total"] == 70, str(e["today"]))
ok("week + month", e["week"]["n"] == 3 and e["week"]["total"] == 210 and e["week"]["tips"] == 30 and e["month"]["n"] == 3)
ok("daily list", len(e["daily"]) == 3 and e["daily"][0]["total"] == 70)
ok("payout history", e["payouts"][0]["amount"] == 500 and e["payouts"][0]["note"] == "Telebirr")
ok("non-rider refused", raw("/api/rd/earnings", C, json={}).status_code == 403)
ok("other rider sees only own", call("/api/rd/earnings", 201)["month"]["n"] == 0)
# ---- public pages
c = A.app.test_client()
r = c.get("/"); ok("root redirects", r.status_code == 302 and r.headers["Location"].endswith("/shops"))
r = c.get("/shops"); h_ = r.data.decode(); ok("public list, no login", r.status_code == 200 and db.get("shops", S)["name"] in h_ and "/app" in h_)
r = c.get(f"/s/{S}"); h_ = r.data.decode(); ok("public menu with prices", r.status_code == 200 and "birr" in h_ and f"/app?shop={S}" in h_ and 'property="og:title"' in h_)
db.run("UPDATE shops SET name=? WHERE id=?", ('<script>alert(1)</script>"', S)); h_ = c.get(f"/s/{S}").data.decode() + c.get("/shops").data.decode()
ok("names are escaped", "<script>alert(1)" not in h_ and "&lt;script&gt;" in h_)
db.run("UPDATE shops SET status='pending' WHERE id=?", (S,)); ok("inactive shop hidden", c.get(f"/s/{S}").status_code == 404 and "alert(1)" not in c.get("/shops").data.decode() and f"/s/{S}<" not in c.get("/sitemap.xml").data.decode())
ok("unknown shop 404", c.get("/s/99999").status_code == 404 and c.get("/s/abc").status_code == 404)
ok("bad category param safe", c.get("/shops?c=abc").status_code == 200 and c.get("/shops?c=999").status_code == 200)
ok("robots + sitemap", b"Disallow: /api/" in c.get("/robots.txt").data and b"urlset" in c.get("/sitemap.xml").data)
ok("no admin data on public pages", all(w not in (c.get("/shops").data + c.get("/shops").data).decode().lower() for w in ("payout", "license", "owner_id")))
finish("test_next")
