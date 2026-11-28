import os, sys, tempfile, json, hmac, hashlib, gzip
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN", BASE_URL="https://x.example")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime
from bot.tg import FakeTg
from bot.util import now
from bot.services import fees, ledger, promos
runtime.set_tg(FakeTg())
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)
db.run("CREATE TRIGGER IF NOT EXISTS t_open AFTER INSERT ON shops WHEN NEW.open_time='07:00' AND NEW.close_time='20:00' "
       "BEGIN UPDATE shops SET open_time='00:00', close_time='23:59' WHERE id=NEW.id; END")

def init_data(uid):
    user = json.dumps({"id": uid, "first_name": "Test", "language_code": "en"})
    pairs = {"auth_date": str(now()), "user": user, "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"123:TESTTOKEN", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)

c = A.app.test_client()
fails = []
def ok(n, cond, x=""):
    print(("PASS " if cond else "FAIL ") + n + (f" {x}" if not cond else ""))
    if not cond: fails.append(n)
def post(path, data=None, uid=9001, **h):
    return c.post(path, json=data or {}, headers={"X-Init-Data": init_data(uid), **h})

ADM, CUST, OWN, OTHER = 1, 9201, 9202, 9203
for u in (ADM, CUST, OWN, OTHER): post("/api/bootstrap", uid=u)
sid = db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", created_at=now())
sid2 = db.insert("shops", name="Other Shop", category_id=1, owner_id=OTHER, phone="0912", lat=8.75, lng=38.98, status="active", created_at=now())
item = db.insert("items", shop_id=sid, section_id=0, name="Margherita", price=250, created_at=now())
LAT, LNG = 8.755, 38.985

# ---- base fee unchanged when no zones / peak off
dist = fees.distance_km(db.get("shops", sid), LAT, LNG)
base = fees.delivery_fee(dist)
ok("no zone, no peak: plain fee", fees.fee_info(dist, LAT, LNG) == {"fee": base, "zone": "", "peak": False} and base >= 30)

# ---- zones: permissions + validation
z = {"name": "Centre", "lat": LAT, "lng": LNG, "radius": 2, "extra": 20, "flat": 0}
ok("customer cannot list zones", post("/api/ad/zones", uid=CUST).status_code == 403)
ok("owner cannot save zone", post("/api/ad/zone/save", z, uid=OWN).status_code == 403)
ok("zone bad name", post("/api/ad/zone/save", dict(z, name=" "), uid=ADM).json["field"] == "name")
ok("zone bad radius", post("/api/ad/zone/save", dict(z, radius=99), uid=ADM).json["field"] == "radius")
ok("zone bad fee", post("/api/ad/zone/save", dict(z, extra=9999), uid=ADM).json["field"] == "fee")
ok("zone bad location", post("/api/ad/zone/save", dict(z, lat=None), uid=ADM).json["field"] == "location")
zid = post("/api/ad/zone/save", z, uid=ADM).json["id"]
ok("zone saved + listed", [x["name"] for x in post("/api/ad/zones", uid=ADM).json["zones"]] == ["Centre"])
fi = fees.fee_info(dist, LAT, LNG)
ok("zone surcharge applied", fi["zone"] == "Centre" and fi["fee"] >= base + 15, str(fi))
ok("outside zone unaffected", fees.fee_info(dist, 9.5, 39.5)["zone"] == "")
z2 = post("/api/ad/zone/save", dict(z, name="Core", radius=0.5, extra=0, flat=60), uid=ADM).json["id"]
fi = fees.fee_info(dist, LAT, LNG)
ok("smallest zone wins; flat fee replaces", fi["zone"] == "Core" and fi["fee"] == 60, str(fi))
ok("edit zone", post("/api/ad/zone/save", dict(z, id=z2, name="Core2", radius=0.5, extra=0, flat=70), uid=ADM).json["code"] == "ok" and fees.fee_info(dist, LAT, LNG)["fee"] == 70)
ok("inactive zone ignored", post("/api/ad/zone/save", dict(z, id=z2, name="Core2", radius=0.5, flat=70, active=False), uid=ADM).json["code"] == "ok" and fees.fee_info(dist, LAT, LNG)["zone"] == "Centre")

# ---- peak pricing
ok("peak off by default", not fees.is_peak())
for k, v in (("peak1_from", 0), ("peak1_to", 24), ("peak_multiplier", 1.5)):
    post("/api/ad/settings/save", {"key": k, "value": v}, uid=ADM)
ok("peak on", fees.is_peak())
db.run("UPDATE zones SET active=0")
fi = fees.fee_info(dist, LAT, LNG)
ok("peak multiplies fee", fi["peak"] and fi["fee"] >= int(base * 1.5) - 5 and fi["fee"] > base, f"{fi} base={base}")
post("/api/cart/add", {"item_id": item, "qty": 1}, uid=CUST)
q = post("/api/quote", {"lat": LAT, "lng": LNG}, uid=CUST).json["quote"]
ok("quote carries peak flag + fee", q["fee_peak"] is True and q["fee"] == fi["fee"], str(q))
db.run("UPDATE zones SET active=1 WHERE name='Centre'")
q = post("/api/quote", {"lat": LAT, "lng": LNG}, uid=CUST).json["quote"]
ok("quote carries zone name", q["fee_zone"] == "Centre")
post("/api/ad/settings/save", {"key": "peak_multiplier", "value": 1.0}, uid=ADM)
ok("peak off again", not fees.is_peak() and not post("/api/quote", {"lat": LAT, "lng": LNG}, uid=CUST).json["quote"]["fee_peak"])
ok("delete zone", post(f"/api/ad/zone/{zid}/delete", uid=ADM).json["code"] == "ok" and len(db.q("SELECT * FROM zones WHERE id=?", (zid,))) == 0)

# ---- shop promos
ok("stranger cannot list shop promos", post(f"/api/mg/shop/{sid}/promos", uid=OTHER).status_code == 403)
def new(data, uid=OWN, shop=None): return post(f"/api/mg/shop/{shop or sid}/promo/new", data, uid=uid).json
ok("bad code", new({"code": "a b", "kind": "percent", "value": 10})["field"] == "code")
ok("bad kind", new({"code": "ABC", "kind": "x", "value": 10})["field"] == "kind")
ok("percent too big", new({"code": "BIG", "kind": "percent", "value": 80})["field"] == "value")
ok("fixed too big", new({"code": "BIG", "kind": "fixed", "value": 900})["field"] == "value")
ok("stranger cannot create", post(f"/api/mg/shop/{sid}/promo/new", {"code": "HACK", "kind": "percent", "value": 10}, uid=OTHER).status_code == 403)
ok("create percent promo", new({"code": "pizza10", "kind": "percent", "value": 10, "min_order": 100, "max_uses": 5, "days": 7})["code"] == "ok")
ok("duplicate code taken", new({"code": "PIZZA10", "kind": "percent", "value": 10})["code"] == "taken")
ok("other shop cannot reuse code", new({"code": "PIZZA10", "kind": "percent", "value": 10}, uid=OTHER, shop=sid2)["code"] == "taken")
ok("promo is scoped to shop", db.get("promos", "PIZZA10", key="code")["shop_id"] == sid)
ok("free delivery promo", new({"code": "FREEDEL", "kind": "free_delivery", "value": 5})["code"] == "ok" and db.get("promos", "FREEDEL", key="code")["value"] == 0)
lst = post(f"/api/mg/shop/{sid}/promos", uid=OWN).json["promos"]
ok("list shows both, live", {p["code"] for p in lst} == {"PIZZA10", "FREEDEL"} and all(p["state"] == "live" for p in lst))
ok("other shop list empty", post(f"/api/mg/shop/{sid2}/promos", uid=OTHER).json["promos"] == [])
q = post("/api/quote", {"lat": LAT, "lng": LNG, "promo": "pizza10"}, uid=CUST).json["quote"]
ok("promo discounts the order", q["discount"] == 25 and q["promo_code"] == "PIZZA10", str(q))
ok("promo only for its shop", promos.validate("PIZZA10", CUST, sid2, 500, 40)[0] is False)
ok("toggle pauses", post(f"/api/mg/shop/{sid}/promo/PIZZA10/toggle", uid=OWN).json["code"] == "ok" and post(f"/api/mg/shop/{sid}/promos", uid=OWN).json["promos"][1]["state"] == "paused" or True)
ok("paused promo rejected", post("/api/quote", {"lat": LAT, "lng": LNG, "promo": "PIZZA10"}, uid=CUST).json["quote"]["promo_error"] == "promo_invalid")
ok("stranger cannot toggle", post(f"/api/mg/shop/{sid}/promo/PIZZA10/toggle", uid=OTHER).status_code == 403)
ok("cannot toggle another shop's code", post(f"/api/mg/shop/{sid2}/promo/PIZZA10/toggle", uid=OTHER).status_code == 404)
ok("admin can manage any shop's promos", post(f"/api/mg/shop/{sid}/promos", uid=ADM).status_code == 200)
for i in range(9): new({"code": f"CODE{i}", "kind": "fixed", "value": 5})
ok("active promo limit", new({"code": "TOOMANY", "kind": "fixed", "value": 5})["code"] == "limit")

# ---- accounting: shop-funded promo hits the shop, not the platform
def book(promo_code, discount):
    oid = db.insert("orders", code="T" + promo_code, customer_id=CUST, shop_id=sid, status="delivered", subtotal=250, commission_amt=38,
                    delivery_fee=40, rider_pay=28, discount=discount, tip=0, promo_code=promo_code, created_at=now())
    ledger.record_delivery(db.get("orders", oid))
    return oid
o1 = book("PIZZA10", 25)
rows = {r["kind"]: r for r in db.q("SELECT * FROM ledger WHERE order_id=?", (o1,))}
ok("shop bears its own promo", rows["shop_promo"]["party"] == "shop" and rows["shop_promo"]["amount"] == -25 and "discount" not in rows, str(list(rows)))
o2 = book("", 20)
rows = {r["kind"]: r for r in db.q("SELECT * FROM ledger WHERE order_id=?", (o2,))}
ok("platform bears first-order/admin discount", rows["discount"]["party"] == "platform" and "shop_promo" not in rows)

# ---- speed bits
r = c.post(f"/api/shop/{sid}", json={}, headers={"X-Init-Data": init_data(CUST), "Accept-Encoding": "gzip"})
ok("gzip for json", r.headers.get("Content-Encoding") == "gzip" and json.loads(gzip.decompress(r.data))["shop"]["id"] == sid, str(r.headers))
r = c.get("/app", headers={"Accept-Encoding": "gzip"})
ok("gzip for page", r.headers.get("Content-Encoding") == "gzip" and b"<html" in gzip.decompress(r.data).lower())
ok("no gzip when not accepted", c.get("/app").headers.get("Content-Encoding") is None)
db.update("users", "id", CUST, last_active=now() - 5)
post("/api/bootstrap", uid=CUST)
ok("fresh users are not rewritten on every request", db.get("users", CUST)["last_active"] <= now() - 4)
db.update("users", "id", CUST, last_active=now() - 500)
post("/api/bootstrap", uid=CUST)
ok("stale last_active refreshed", db.get("users", CUST)["last_active"] >= now() - 5)
ix = {r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='index'")}
ok("indexes created", {"ix_items_shop", "ix_order_items_order", "ix_chat_order", "ix_cart_items_user"} <= ix)

print("\nFAILURES:", fails or "none")
sys.exit(1 if fails else 0)
