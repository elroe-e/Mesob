import os, sys, tempfile, json, hmac, hashlib, time
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN", BASE_URL="https://x.example")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime
from bot.tg import FakeTg
from bot.util import now
runtime.set_tg(FakeTg())
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)
db.run("CREATE TRIGGER IF NOT EXISTS t_open AFTER INSERT ON shops WHEN NEW.open_time='07:00' AND NEW.close_time='20:00' "
       "BEGIN UPDATE shops SET open_time='00:00', close_time='23:59' WHERE id=NEW.id; END")

def init_data(uid, token="123:TESTTOKEN", age=0, lang="en"):
    user = json.dumps({"id": uid, "first_name": "Test", "language_code": lang})
    pairs = {"auth_date": str(now() - age), "user": user, "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)

c = A.app.test_client()
fails = []
def ok(n, cond, x=""):
    print(("PASS " if cond else "FAIL ") + n + (f" {x}" if not cond else ""))
    if not cond: fails.append(n)
def post(path, data=None, uid=7001, **kw):
    return c.post(path, json=data or {}, headers={"X-Init-Data": init_data(uid, **kw)})


import io
OWN, STAFF, CUST, RID = 7101, 7102, 7103, 7104
for u, n in ((OWN, "Owner"), (STAFF, "Stranger"), (CUST, "Cust"), (RID, "Rider")):
    post("/api/bootstrap", uid=u)
db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", description="x", created_at=now())
sid = db.one("SELECT id FROM shops")["id"]
db.insert("riders", user_id=RID, name="Abebe", phone="0922", vehicle="moto", status="active", online=1, created_at=now())
i1 = db.insert("items", shop_id=sid, section_id=0, name="Margherita", price=250, created_at=now())

# --- access control
r = post("/api/mg/me", uid=OWN).json
ok("me: owner sees shop", len(r["shops"]) == 1 and not r["admin"])
ok("me: admin flag", post("/api/mg/me", uid=1).json["admin"])
ok("stranger cannot open shop", post(f"/api/mg/shop/{sid}", uid=STAFF).status_code == 403)
ok("stranger cannot edit item", post(f"/api/mg/item/{i1}/update", {"price": 1}, uid=STAFF).status_code == 403)
ok("customer cannot use admin", post("/api/ad/dashboard", uid=CUST).status_code == 403)
ok("owner cannot use admin", post("/api/ad/payments", uid=OWN).status_code == 403)
ok("admin can open any shop", post(f"/api/mg/shop/{sid}", uid=1).status_code == 200)

# --- an order flows: customer -> pay -> admin approves -> shop accepts -> ready
post("/api/cart/add", {"item_id": i1, "qty": 2}, uid=CUST)
r = post("/api/order", {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "gate"}, uid=CUST).json
oid = r["order"]["id"]
def upl(path, data, uid):
    return c.post(path, data={"file": (io.BytesIO(data), "s.jpg")}, headers={"X-Init-Data": init_data(uid)}, content_type="multipart/form-data")
ok("customer uploads payment", upl(f"/api/order/{oid}/pay", b"\xff\xd8\xff\xe0" + b"1" * 100, CUST).json["code"] == "ok")
r = post("/api/ad/payments", uid=1).json
ok("admin sees pending payment", len(r["payments"]) == 1 and r["payments"][0]["code"], str(r))
pid = r["payments"][0]["id"]
ok("admin approves payment", post(f"/api/ad/payment/{pid}/approve", uid=1).json["code"] == "ok")
ok("payment no longer pending", post("/api/ad/payments", uid=1).json["payments"] == [])
r = post(f"/api/mg/shop/{sid}", uid=OWN).json
ok("shop sees new order", len(r["orders"]) == 1 and r["orders"][0]["status"] == "awaiting_shop" and r["orders"][0]["items"][0]["qty"] == 2, str(r["orders"]))
ok("accept needs valid minutes", post(f"/api/mg/order/{oid}/act", {"action": "accept", "minutes": 0}, uid=OWN).json["code"] == "handled")
ok("stranger cannot accept", post(f"/api/mg/order/{oid}/act", {"action": "accept", "minutes": 15}, uid=STAFF).status_code == 403)
r = post(f"/api/mg/order/{oid}/act", {"action": "accept", "minutes": 15}, uid=OWN).json
ok("shop accepts", r["code"] == "ok" and r["order"]["status"] == "preparing" and r["order"]["prep"] == 15, str(r))
ok("accept twice handled", post(f"/api/mg/order/{oid}/act", {"action": "accept", "minutes": 15}, uid=OWN).json["code"] == "handled")
r = post(f"/api/mg/order/{oid}/act", {"action": "ready"}, uid=OWN).json
ok("shop marks ready", r["code"] == "ok" and r["order"]["status"] == "ready", str(r))

# admin order view + assign + cancel
r = post(f"/api/ad/order/{oid}", uid=1).json
ok("admin order detail", r["order"]["shop"] == "Pizza Hub" and r["riders"][0]["id"] == RID, str(r)[:200])
ok("admin assigns rider", post(f"/api/ad/order/{oid}/assign", {"rider": RID}, uid=1).json["code"] == "ok")
ok("order has rider", db.get("orders", oid)["rider_id"] == RID)
ok("admin lists active orders", any(o["id"] == oid for o in post("/api/ad/orders", uid=1).json["orders"]))
ok("admin cancels", post(f"/api/ad/order/{oid}/cancel", uid=1).json["code"] == "ok" and db.get("orders", oid)["status"] == "cancelled")
ok("cancel again fails", post(f"/api/ad/order/{oid}/cancel", uid=1).json["code"] == "failed")

# reject path
post("/api/cart/add", {"item_id": i1, "qty": 1}, uid=CUST)
oid2 = post("/api/order", {"lat": 8.755, "lng": 38.985, "phone": "0911"}, uid=CUST).json["order"]["id"]
upl(f"/api/order/{oid2}/pay", b"\xff\xd8\xff\xe0" + b"2" * 100, CUST)
pid2 = post("/api/ad/payments", uid=1).json["payments"][0]["id"]
ok("admin rejects payment", post(f"/api/ad/payment/{pid2}/reject", {"reason": 1}, uid=1).json["code"] == "ok")
ok("rejected -> awaiting payment again", db.get("orders", oid2)["status"] == "awaiting_payment")
post(f"/api/order/{oid2}/cancel", uid=CUST)

# --- shop toggles / busy / report
ok("close shop", post(f"/api/mg/shop/{sid}/toggle", uid=OWN).json["code"] == "ok" and not post(f"/api/mg/shop/{sid}", uid=OWN).json["shop"]["is_open"])
post(f"/api/mg/shop/{sid}/toggle", uid=OWN)
post(f"/api/mg/shop/{sid}/busy", {"extra": 20, "pause": 30}, uid=OWN)
s = post(f"/api/mg/shop/{sid}", uid=OWN).json["shop"]
ok("busy + pause", s["busy_extra"] == 20 and s["paused"])
post(f"/api/mg/shop/{sid}/busy", {"extra": 0, "pause": 0}, uid=OWN)
ok("report text", "<" not in post(f"/api/mg/shop/{sid}/report", {"days": 7}, uid=OWN).json["text"])

# --- menu management
r = post(f"/api/mg/shop/{sid}/menu", uid=OWN).json
ok("menu lists items", len(r["items"]) == 1)
post(f"/api/mg/shop/{sid}/section", {"name": "Pizza"}, uid=OWN)
sec = post(f"/api/mg/shop/{sid}/menu", uid=OWN).json["sections"][0]["id"]
r = post(f"/api/mg/shop/{sid}/item/new", {"name": "Pepperoni", "price": 320, "section_id": sec, "desc": "spicy"}, uid=OWN).json
ok("new item", r["code"] == "ok" and r["item"]["section_id"] == sec)
i2 = r["item"]["id"]
ok("new item validates", post(f"/api/mg/shop/{sid}/item/new", {"name": "", "price": 5}, uid=OWN).json["code"] == "bad")
ok("new item bad price", post(f"/api/mg/shop/{sid}/item/new", {"name": "X", "price": -4}, uid=OWN).json["code"] == "bad")
r = post(f"/api/mg/item/{i2}/update", {"price": 350, "old_price": 400, "available": False, "fasting": True, "name": "Pepperoni XL"}, uid=OWN).json
ok("update item", r["item"]["price"] == 350 and r["item"]["old_price"] == 400 and not r["item"]["available"] and r["item"]["fasting"] and r["item"]["name"] == "Pepperoni XL", str(r))
ok("hidden item not sellable in app", all(x["id"] != i2 or not x["ok"] for x in post(f"/api/shop/{sid}", uid=CUST).json["items"]))
ok("bad price rejected", post(f"/api/mg/item/{i2}/update", {"price": "abc"}, uid=OWN).json["code"] == "bad")
ok("zero price rejected", post(f"/api/mg/item/{i2}/update", {"price": 0}, uid=OWN).json["code"] == "bad")
r = post(f"/api/mg/item/{i2}/update", {"mode": "count", "stock": 5, "available": True}, uid=OWN).json
ok("stock count", r["item"]["mode"] == "count" and r["item"]["left"] == 5, str(r))
ok("bad mode", post(f"/api/mg/item/{i2}/update", {"mode": "weird"}, uid=OWN).json["code"] == "bad")
ok("item photo upload", upl(f"/api/mg/item/{i2}/photo", b"\xff\xd8\xff\xe0" + b"3" * 100, OWN).json["item"]["photo"].startswith("/api/photo/FAKEUP"))
ok("item photo rejects text", upl(f"/api/mg/item/{i2}/photo", b"not an image at all", OWN).json["code"] == "bad_file")
ok("stranger cannot upload photo", upl(f"/api/mg/item/{i2}/photo", b"\xff\xd8\xff\xe0" + b"3" * 100, STAFF).status_code == 403)
ok("logo upload", upl(f"/api/mg/shop/{sid}/logo", b"\x89PNG" + b"4" * 100, OWN).json["code"] == "ok")
ok("delete item", post(f"/api/mg/item/{i2}/delete", uid=OWN).json["code"] == "ok" and len(post(f"/api/mg/shop/{sid}/menu", uid=OWN).json["items"]) == 1)
ok("deleted item cannot be edited", post(f"/api/mg/item/{i2}/update", {"price": 5}, uid=OWN).status_code == 403)

# --- settings
r = post(f"/api/mg/shop/{sid}/settings/save", {"name": "Pizza Hub 2", "min_order": 100, "open_time": "08:00", "close_time": "21:30",
                                                "deposit": True, "lat": 8.76, "lng": 38.99, "phone": "0999"}, uid=OWN).json
st = post(f"/api/mg/shop/{sid}/settings", uid=OWN).json["settings"]
ok("settings saved", r["code"] == "ok" and st["name"] == "Pizza Hub 2" and st["min_order"] == 100 and st["close_time"] == "21:30" and st["deposit"], str(st))
ok("bad hours rejected", post(f"/api/mg/shop/{sid}/settings/save", {"open_time": "25:00", "close_time": "21:00"}, uid=OWN).json["code"] == "bad")
ok("empty name rejected", post(f"/api/mg/shop/{sid}/settings/save", {"name": " "}, uid=OWN).json["code"] == "bad")

# --- admin: dashboard, shops, riders, settle, settings
r = post("/api/ad/dashboard", uid=1).json
ok("dashboard", "todo" in r and r["riders"]["total"] == 1, str(r))
nid = db.insert("shops", name="New Shop", category_id=1, owner_id=CUST, status="pending", created_at=now())
r = post("/api/ad/shops", uid=1).json["shops"]
ok("pending shop first", r[0]["name"] == "New Shop" and r[0]["status"] == "pending")
ok("approve shop", post(f"/api/ad/shop/{nid}/approve", uid=1).json["code"] == "ok" and db.get("shops", nid)["status"] == "active")
ok("owner notified", any("approved" in (x.get("text") or "") for x in runtime.get_tg().sent(CUST)))
post(f"/api/ad/shop/{nid}/suspend", uid=1)
ok("suspend shop", db.get("shops", nid)["status"] == "suspended")
ok("commission", post(f"/api/ad/shop/{nid}/commission", {"pct": 12.5}, uid=1).json["code"] == "ok" and db.get("shops", nid)["commission_pct"] == 12.5)
ok("commission bounds", post(f"/api/ad/shop/{nid}/commission", {"pct": 90}, uid=1).json["code"] == "bad")
post(f"/api/ad/shop/{nid}/feature", uid=1)
ok("feature toggle", db.get("shops", nid)["featured"] == 1)
post(f"/api/ad/shop/{sid}/day", uid=1)
ok("shop of the day", db.setting("featured_shop_id") == sid)
db.insert("riders", user_id=CUST, name="Newbie", phone="0933", vehicle="bike", status="pending", created_at=now())
r = post("/api/ad/riders", uid=1).json["riders"]
ok("pending rider first", r[0]["name"] == "Newbie")
ok("approve rider", post(f"/api/ad/rider/{CUST}/approve", uid=1).json["code"] == "ok" and db.get("riders", CUST, key="user_id")["status"] == "active")
post(f"/api/ad/rider/{CUST}/suspend", uid=1)
ok("suspend rider offline", db.get("riders", CUST, key="user_id")["status"] == "suspended" and not db.get("riders", CUST, key="user_id")["online"])
ok("unknown action", post(f"/api/ad/rider/{CUST}/explode", uid=1).json["code"] == "bad")
ok("unknown rider 404", post("/api/ad/rider/999999/approve", uid=1).status_code == 404)
ok("settle list", "rows" in post("/api/ad/settle", uid=1).json)
ok("settle bad party", post("/api/ad/settle/pay", {"party": "x", "id": 1}, uid=1).json["code"] == "bad")
r = post("/api/ad/settings", uid=1).json["settings"]
ok("settings list", len(r) > 5 and {"key", "value", "type", "desc"} <= set(r[0]))
k = [x for x in r if x["type"] == "int"][0]["key"]
ok("setting saved", post("/api/ad/settings/save", {"key": k, "value": "77"}, uid=1).json["code"] == "ok" and db.setting(k) == 77)
ok("setting bad value", post("/api/ad/settings/save", {"key": k, "value": "abc"}, uid=1).json["code"] == "bad")
ok("unknown setting", post("/api/ad/settings/save", {"key": "nope", "value": "1"}, uid=1).json["code"] == "bad")

print("\nFAILURES:", ", ".join(fails) or "none")
sys.exit(1 if fails else 0)
