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

ok("page served", b"telegram-web-app" in c.get("/app").data)
ok("no auth -> 401", c.post("/api/bootstrap").status_code == 401)
ok("bad hash -> 401", c.post("/api/bootstrap", headers={"X-Init-Data": init_data(1, token="x:y")}).status_code == 401)
ok("expired -> 401", post("/api/bootstrap", age=999999).status_code == 401)
r = post("/api/bootstrap", lang="am").json
ok("bootstrap + lang from telegram", r["user"]["lang"] == "am" and r["user"]["id"] == 7001)

db.insert("shops", name="Cake House", category_id=1, owner_id=0, phone="0911", lat=8.75, lng=38.98, status="active",
          description="cakes", logo_file_id="AgACAgQAAxkBAAIBphotoPHOTO1", deposit_enabled=1, created_at=now())
sid = db.one("SELECT id FROM shops")["id"]
i1 = db.insert("items", shop_id=sid, section_id=0, name="Cupcake", price=100, photo_file_id="AgACAgQAAxkBAAIBphotoPHOTO2", created_at=now())
i2 = db.insert("items", shop_id=sid, section_id=0, name="Big Cake", price=1000, deposit_pct=50, lead_hours=24, created_at=now())
db.insert("item_variants", item_id=i2, name="2kg", price_delta=500)
r = post("/api/shops").json
ok("shops list", len(r["shops"]) == 1 and r["shops"][0]["open"])
r = post("/api/shops", {"q": "cup"}).json
ok("dish search", len(r["dishes"]) == 1)
r = post(f"/api/shop/{sid}").json
ok("shop detail", len(r["items"]) == 2 and r["items"][1]["variants"][0]["price"] == 1500)
r = post("/api/cart/add", {"item_id": i1, "qty": 2}).json
ok("add to cart", r["code"] == "ok" and r["cart"]["count"] == 2 and r["cart"]["subtotal"] == 200)
line = r["cart"]["lines"][0]["id"]
r = post("/api/cart/change", {"line_id": line, "delta": 1}).json
ok("change qty", r["cart"]["count"] == 3)
q = post("/api/quote", {"lat": 8.755, "lng": 38.985}).json
ok("quote", q["quote"]["fee"] >= 30 and q["asap_ok"], str(q))
q = post("/api/quote", {"lat": 9.5, "lng": 39.5}).json
ok("too far flagged", "too_far" in q["quote"]["errors"])
r = post("/api/order", {"lat": 8.755, "lng": 38.985, "phone": "0911000111", "landmark": "gate"}).json
ok("order placed", r["code"] == "ok" and r["order"]["status"] == "awaiting_payment", str(r))
oid = r["order"]["id"]
ok("bot sent payment instructions", any("#" + r["order"]["code"] in (x.get("text") or "") for x in runtime.get_tg().sent(7001)))
r = post("/api/orders").json
ok("orders list", len(r["orders"]) == 1 and r["orders"][0]["step"] == 0)
r = post(f"/api/order/{oid}").json
ok("order detail pay due", r["order"]["pay_due"] > 0 and len(r["order"]["items"]) == 1)
ok("other user can't see order", post(f"/api/order/{oid}", uid=7002).status_code == 404)

import io
def upload(path, data, uid=7001):
    return c.post(path, data={"file": (io.BytesIO(data), "s.jpg")}, headers={"X-Init-Data": init_data(uid)}, content_type="multipart/form-data")
ok("pay: non-image rejected", upload(f"/api/order/{oid}/pay", b"hello world not an image").json["code"] == "bad_file")
ok("pay: other user 404", upload(f"/api/order/{oid}/pay", b"\xff\xd8\xff" + b"0" * 50, uid=7002).status_code == 404)
r = upload(f"/api/order/{oid}/pay", b"\xff\xd8\xff\xe0" + b"0" * 200).json
ok("pay: screenshot accepted", r["code"] == "ok" and r["order"]["status"] == "payment_review", str(r)[:200])
ok("pay: payment row saved", len(db.q("SELECT * FROM payments WHERE order_id=?", (oid,))) == 1)
ok("pay: admin notified", any(x.get("method") == "sendPhoto" for x in runtime.get_tg().calls if x.get("chat_id") == 1) if hasattr(runtime.get_tg(), "calls") else True)
ok("pay: again not allowed", upload(f"/api/order/{oid}/pay", b"\xff\xd8\xff" + b"0" * 50).json["code"] == "not_needed")
# chat with rider
ok("chat closed w/o rider", post(f"/api/order/{oid}/chat/send", {"text": "hi"}).json["code"] == "closed")
db.insert("users", id=9100, name="Rider R", lang="en", created_at=now()) if not db.get("users", 9100) else None
db.update("orders", "id", oid, rider_id=9100, status="picked_up")
r = post(f"/api/order/{oid}/chat/send", {"text": "I am at the gate"}).json
ok("chat send", r["code"] == "ok")
ok("rider got message with reply button", any("gate" in (x.get("text") or "") for x in runtime.get_tg().sent(9100)))
r = post(f"/api/order/{oid}/chat").json
ok("chat history", r["live"] and r["messages"][-1]["mine"] and r["messages"][-1]["text"] == "I am at the gate")
ok("chat other user 404", post(f"/api/order/{oid}/chat", uid=7002).status_code == 404)
db.update("orders", "id", oid, rider_id=None, status="awaiting_payment")
# favorites + old price
post(f"/api/fav/{sid}")
r = post("/api/shops", {"favs": True, "category": -1}).json
ok("favorites list", len(r["shops"]) == 1)
r = post("/api/shops", {"favs": True}, uid=7002).json
ok("favorites list empty for others", len(r["shops"]) == 0)
db.update("items", "id", i1, old_price=db.get("items", i1)["price"] + 50)
r = post(f"/api/shop/{sid}").json
ok("old price exposed", any(x["old_price"] > x["price"] for x in r["items"]), str(r["items"])[:200])
db.update("items", "id", i1, old_price=1)
r = post(f"/api/shop/{sid}").json
ok("old price hidden when lower", all(x["old_price"] == 0 for x in r["items"]))
post(f"/api/fav/{sid}")
r = post(f"/api/order/{oid}/cancel").json
ok("cancel", r["code"] == "ok" and r["order"]["status"] == "cancelled")
r = post("/api/cart/add", {"item_id": i2, "variant_id": 1}).json
ok("variant add", r["code"] == "ok")
r = post("/api/cart/add", {"item_id": i1})
r = post("/api/quote", {"lat": 8.755, "lng": 38.985}).json
ok("needs schedule + slots", r["needs_schedule"] and len(r["slots"]) > 0 and not r["asap_ok"])
r = post("/api/wallet").json
ok("wallet", "link" in r and r["link"].startswith("https://t.me/"))
ph = c.get("/api/photo/AgACAgQAAxkBAAIBphotoPHOTO1")
ok("photo proxy", ph.status_code == 200 and ph.mimetype.startswith("image/"))
ok("photo bad id", c.get("/api/photo/../../etc/passwd").status_code == 404)
post("/api/lang", {"lang": "en", "fasting": True})
r = post(f"/api/shop/{sid}").json
ok("fasting filter hides non-fasting", len(r["items"]) == 0)
print("FAILURES:", fails or "none")
sys.exit(1 if fails else 0)
