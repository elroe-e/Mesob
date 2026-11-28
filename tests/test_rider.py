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


CUST, RID, RID2, OWN = 7201, 7202, 7203, 7204
for u in (CUST, RID, RID2, OWN):
    post("/api/bootstrap", uid=u)
db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", address_note="Near bus station", created_at=now())
sid = db.one("SELECT id FROM shops")["id"]
db.insert("riders", user_id=RID, name="Abebe", phone="0922", vehicle="moto", status="active", online=0, created_at=now())
db.insert("riders", user_id=RID2, name="Kebede", phone="0933", vehicle="bike", status="active", online=1, lat=8.75, lng=38.98, loc_at=now(), created_at=now())
i1 = db.insert("items", shop_id=sid, section_id=0, name="Margherita", price=250, created_at=now())

ok("me flags rider", post("/api/mg/me", uid=RID).json["rider"] and not post("/api/mg/me", uid=CUST).json["rider"])
ok("customer forbidden: home", post("/api/rd/home", uid=CUST).status_code == 403)
ok("customer forbidden: online", post("/api/rd/online", {"online": True}, uid=CUST).status_code == 403)
r = post("/api/rd/home", uid=RID).json
ok("rider home empty", r["rider"]["name"] == "Abebe" and not r["rider"]["online"] and r["active"] == [] and r["offers"] == [], str(r))
ok("go online", post("/api/rd/online", {"online": True}, uid=RID).json["online"] and db.get("riders", RID, key="user_id")["online"] == 1)
ok("location instructions sent in chat", any("live location" in (x.get("text") or "").lower() for x in runtime.get_tg().sent(RID)))
ok("go offline", not post("/api/rd/online", {"online": False}, uid=RID).json["online"])
post("/api/rd/online", {"online": True}, uid=RID)
db.update("riders", "user_id", RID, lat=8.751, lng=38.981, loc_at=now())

# order to ready for dispatch
post("/api/cart/add", {"item_id": i1, "qty": 1}, uid=CUST)
oid = post("/api/order", {"lat": 8.755, "lng": 38.985, "phone": "0911", "landmark": "Blue gate"}, uid=CUST).json["order"]["id"]
o = db.get("orders", oid)
from bot.services import orders as osvc, dispatch
osvc.mark_paid(oid)
ok("shop accepts", post(f"/api/mg/order/{oid}/act", {"action": "accept", "minutes": 15}, uid=OWN).json["code"] == "ok")
dispatch.start(oid)
ok("nearest rider is offered first", len(post("/api/rd/home", uid=RID2).json["offers"]) == 1 and post("/api/rd/home", uid=RID).json["offers"] == [])
ok("bad action", post(f"/api/rd/offer/{oid}/explode", uid=RID2).json["code"] == "bad")
ok("decline path ok", post(f"/api/rd/offer/{oid}/decline", uid=RID2).json["code"] == "ok")
r = post("/api/rd/home", uid=RID).json
ok("offer re-sent to next rider", len(r["offers"]) == 1 and r["offers"][0]["shop"] == "Pizza Hub" and r["offers"][0]["earn"] > 0, str(r["offers"]))
ok("offer has map + note", r["offers"][0]["shop_map"].startswith("http") and r["offers"][0]["shop_note"] == "Near bus station")
ok("accept", post(f"/api/rd/offer/{oid}/accept", uid=RID).json["code"] == "ok" and db.get("orders", oid)["rider_id"] == RID)
ok("second rider too late", post(f"/api/rd/offer/{oid}/accept", uid=RID2).json["code"] == "taken")
r = post("/api/rd/home", uid=RID).json
ok("active delivery listed", len(r["active"]) == 1 and r["active"][0]["id"] == oid and r["offers"] == [] and r["active"][0]["customer"], str(r["active"]))
ok("other rider cannot touch order", post(f"/api/rd/order/{oid}/pickup", uid=RID2).status_code == 403)
ok("customer cannot touch order", post(f"/api/rd/order/{oid}/pickup", uid=CUST).status_code == 403)

# chat
ok("rider chat send", post(f"/api/rd/order/{oid}/chat/send", {"text": "On my way to the shop"}, uid=RID).json["code"] == "ok")
ok("customer got it with reply button", any("on my way" in (x.get("text") or "").lower() for x in runtime.get_tg().sent(CUST)))
ok("customer sees it in app", post(f"/api/order/{oid}/chat", uid=CUST).json["messages"][-1]["text"] == "On my way to the shop")
post(f"/api/order/{oid}/chat/send", {"text": "OK thanks"}, uid=CUST)
m = post(f"/api/rd/order/{oid}/chat", uid=RID).json
ok("rider sees both sides", [x["mine"] for x in m["messages"]] == [True, False] and m["live"], str(m))
ok("rider chat blocked for stranger", post(f"/api/rd/order/{oid}/chat", uid=RID2).status_code == 403)
ok("empty chat rejected", post(f"/api/rd/order/{oid}/chat/send", {"text": "  "}, uid=RID).json["code"] == "bad")

# issue
ok("issue needs text", post(f"/api/rd/order/{oid}/issue", {"text": ""}, uid=RID).json["code"] == "bad")
ok("issue ticket", post(f"/api/rd/order/{oid}/issue", {"text": "Shop is slow"}, uid=RID).json["code"] == "ok" and db.one("SELECT 1 AS x FROM tickets WHERE kind='rider_issue'"))

# pickup: needs ready or preparing
ok("deliver before pickup refused", post(f"/api/rd/order/{oid}/deliver", {"pin": "0000"}, uid=RID).json["code"] == "not_on_way")
ok("pickup", post(f"/api/rd/order/{oid}/pickup", uid=RID).json["code"] == "ok" and db.get("orders", oid)["status"] == "picked_up")
ok("customer notified with PIN", any(db.get("orders", oid)["pin"] in (x.get("text") or "") for x in runtime.get_tg().sent(CUST)))
ok("cannot drop after pickup", post(f"/api/rd/order/{oid}/drop", uid=RID).json["code"] == "failed")
r = post(f"/api/rd/order/{oid}/deliver", {"pin": "xxxx"}, uid=RID).json
ok("wrong PIN counted", r["code"] == "wrong_pin" and r["left"] == 4, str(r))
ok("empty PIN is wrong", post(f"/api/rd/order/{oid}/deliver", {}, uid=RID).json["code"] == "wrong_pin")
pin = db.get("orders", oid)["pin"]
r = post(f"/api/rd/order/{oid}/deliver", {"pin": pin}, uid=RID).json
ok("deliver with PIN", r["code"] == "ok" and r["earned"] > 0 and db.get("orders", oid)["status"] == "delivered", str(r))
ok("deliver twice refused", post(f"/api/rd/order/{oid}/deliver", {"pin": pin}, uid=RID).json["code"] == "not_on_way")
r = post("/api/rd/home", uid=RID).json
ok("earnings + history", r["today"]["n"] == 1 and r["today"]["amt"] > 0 and r["owed"] > 0 and r["history"][0]["earn"] > 0 and r["active"] == [], str(r))
ok("chat closed after delivery", post(f"/api/rd/order/{oid}/chat/send", {"text": "hi"}, uid=RID).json["code"] == "closed")

# PIN lock after 5 wrong tries
post("/api/cart/add", {"item_id": i1, "qty": 1}, uid=CUST)
oid2 = post("/api/order", {"lat": 8.755, "lng": 38.985, "phone": "0911"}, uid=CUST).json["order"]["id"]
osvc.mark_paid(oid2); osvc.shop_accept(oid2, 10, OWN); osvc.shop_ready(oid2, OWN)
ok("accept 2nd", post(f"/api/rd/offer/{oid2}/accept", uid=RID).json["code"] == "ok")
# drop and re-dispatch
ok("drop before pickup", post(f"/api/rd/order/{oid2}/drop", uid=RID).json["code"] == "ok" and db.get("orders", oid2)["rider_id"] == 0)
post(f"/api/rd/offer/{oid2}/accept", uid=RID)
post(f"/api/rd/order/{oid2}/pickup", uid=RID)
codes = [post(f"/api/rd/order/{oid2}/deliver", {"pin": "bad"}, uid=RID).json["code"] for _ in range(5)]
ok("5 wrong PINs lock", codes[-1] == "locked", str(codes))
ok("locked even with right PIN", post(f"/api/rd/order/{oid2}/deliver", {"pin": db.get("orders", oid2)["pin"]}, uid=RID).json["code"] == "locked")
ok("admin flagged", db.one("SELECT 1 AS x FROM flags WHERE kind='pin_attempts'") is not None)

# suspended rider
db.update("riders", "user_id", RID, status="suspended")
ok("suspended can view home", post("/api/rd/home", uid=RID).json["rider"]["status"] == "suspended")
ok("suspended cannot go online", post("/api/rd/online", {"online": True}, uid=RID).status_code == 403)
ok("suspended cannot accept", post(f"/api/rd/offer/{oid2}/accept", uid=RID).status_code == 403)
ok("suspended cannot deliver", post(f"/api/rd/order/{oid2}/deliver", {"pin": "x"}, uid=RID).json["code"] == "suspended")

print("\nFAILURES:", ", ".join(fails) or "none")
sys.exit(1 if fails else 0)
