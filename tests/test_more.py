import os, sys, tempfile, json, hmac, hashlib, io
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN", BASE_URL="https://x.example", BOT_USERNAME="testbot")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime
from bot.tg import FakeTg
from bot.util import now
tg = FakeTg(); runtime.set_tg(tg)
def init_data(uid):
    user = json.dumps({"id": uid, "first_name": "Test%d" % uid, "language_code": "en"})
    pairs = {"auth_date": str(now()), "user": user, "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"123:TESTTOKEN", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)
c = A.app.test_client(); fails = []
def ok(n, cond, x=""):
    print(("PASS " if cond else "FAIL ") + n + (f" {x}" if not cond else ""))
    if not cond: fails.append(n)
def post(path, data=None, uid=9001, **kw):
    if data is not None:
        if "content_type" in kw: kw["data"] = data
        else: kw["json"] = data
    return c.post(path, headers={"X-Init-Data": init_data(uid)}, **kw)
ADM, CUST, OWN, RID, OTH, STAFF = 1, 9101, 9102, 9103, 9105, 9106
for u in (ADM, CUST, OWN, RID, OTH, STAFF): post("/api/bootstrap", {}, uid=u)
sid = db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", created_at=now())
db.insert("riders", user_id=RID, name="Abebe", phone="0922", vehicle="Motorbike", status="active", created_at=now(), lat=8.76, lng=38.99, loc_at=now())
def order(status, **kw):
    return db.insert("orders", code=str(2000 + db.val("SELECT COUNT(*) FROM orders", default=0)), customer_id=CUST, shop_id=sid, status=status,
                     subtotal=100, total=130, created_at=now(), lat=8.755, lng=38.985, **kw)
od = order("delivered", delivered_at=now(), rider_id=RID)
op = order("picked_up", rider_id=RID)

# ---- report a problem
j = post("/api/order/%d/problem" % od, data={"kind": "late", "text": "Very late"}, uid=CUST, content_type="multipart/form-data").get_json()
ok("problem ticket", j["code"] == "ok" and db.get("tickets", j["id"])["kind"] == "late", j)
ok("admin notified", any("Ticket #" in str(x.get("text", "")) for x in tg.calls if x["method"] == "sendMessage" and x.get("chat_id") == ADM))
png = b"\x89PNG\r\n\x1a\n" + b"0" * 50
j = post("/api/order/%d/problem" % od, uid=CUST, data={"kind": "quality", "text": "see photo", "file": (io.BytesIO(png), "p.png")}, content_type="multipart/form-data").get_json()
ok("problem with photo", j["code"] == "ok" and db.get("tickets", j["id"])["photo_file_id"].startswith("FAKEUP"), j)
ok("empty refused", post("/api/order/%d/problem" % od, uid=CUST, data={"kind": "late"}, content_type="multipart/form-data").get_json()["code"] == "empty")
ok("bad file refused", post("/api/order/%d/problem" % od, uid=CUST, data={"file": (io.BytesIO(b"notimage"), "p.png")}, content_type="multipart/form-data").get_json()["code"] == "bad_file")
post("/api/order/%d/problem" % od, uid=CUST, data={"text": "x"}, content_type="multipart/form-data")
ok("limit 3/day", post("/api/order/%d/problem" % od, uid=CUST, data={"text": "y"}, content_type="multipart/form-data").get_json()["code"] == "limit")
ok("others cannot", post("/api/order/%d/problem" % od, uid=OTH, data={"text": "y"}, content_type="multipart/form-data").status_code == 404)
# ---- map
w = post("/api/order/%d/where" % op, {}, uid=CUST).get_json()
ok("rider position", w["found"] and abs(w["lat"] - 8.76) < 1e-6 and w["drop"]["lat"] == 8.755, w)
ok("no map for others", not post("/api/order/%d/where" % op, {}, uid=OTH).get_json()["found"])
ok("no map when delivered", not post("/api/order/%d/where" % od, {}, uid=CUST).get_json()["found"])
# ---- reminder
post("/api/order/%d/remind" % od, {}, uid=CUST); post("/api/order/%d/remind" % od, {}, uid=CUST)
ok("remind once", db.val("SELECT COUNT(*) FROM reminders WHERE order_id=?", (od,), default=0) == 1)
ok("remind not delivered 404", post("/api/order/%d/remind" % op, {}, uid=CUST).status_code == 404)

# ---- admin customers
ok("non-admin blocked", post("/api/ad/users", {}, uid=CUST).status_code == 403)
r = post("/api/ad/users", {"q": "Test9101"}, uid=ADM).get_json()
ok("find by name", [u["id"] for u in r["users"]] == [CUST], r)
ok("find by id", post("/api/ad/users", {"q": "9101"}, uid=ADM).get_json()["users"][0]["id"] == CUST)
u = post("/api/ad/user/%d" % CUST, {}, uid=ADM).get_json()["user"]
ok("profile", u["delivered"] == 1 and len(u["recent"]) == 2, u)
ok("block", post("/api/ad/user/%d/block" % CUST, {}, uid=ADM).get_json()["user"]["blocked"])
ok("unblock", not post("/api/ad/user/%d/block" % CUST, {}, uid=ADM).get_json()["user"]["blocked"])
ok("cannot block admin", post("/api/ad/user/%d/block" % ADM, {}, uid=ADM).get_json()["code"] == "admin")
j = post("/api/ad/user/%d/wallet" % CUST, {"amount": 50, "reason": "sorry"}, uid=ADM).get_json()
ok("wallet +50", j["user"]["wallet"] == 50, j)
ok("wallet -20", post("/api/ad/user/%d/wallet" % CUST, {"amount": -20}, uid=ADM).get_json()["user"]["wallet"] == 30)
ok("wallet overdraw refused", post("/api/ad/user/%d/wallet" % CUST, {"amount": -500}, uid=ADM).get_json()["code"] == "low")
ok("wallet zero refused", post("/api/ad/user/%d/wallet" % CUST, {"amount": 0}, uid=ADM).get_json()["code"] == "bad")
ok("dm", post("/api/ad/user/%d/dm" % CUST, {"text": "Hello"}, uid=ADM).get_json()["code"] == "ok" and any("Hello" in str(x.get("text")) for x in tg.calls if x.get("chat_id") == CUST))
# ---- profit / flags / data
ok("profit", "text" in post("/api/ad/profit", {"days": 30}, uid=ADM).get_json())
fid = db.insert("flags", user_id=CUST, kind="reused_receipt", detail="x", created_at=now())
ok("flags listed", len(post("/api/ad/flags", {}, uid=ADM).get_json()["flags"]) == 1)
post("/api/ad/flag/%d/resolve" % fid, {}, uid=ADM)
ok("flag resolved", len(post("/api/ad/flags", {}, uid=ADM).get_json()["flags"]) == 0)
tg.calls.clear()
ok("csv sent", post("/api/ad/data/orders", {}, uid=ADM).get_json()["code"] == "ok" and any(x["method"] == "sendDocument" for x in tg.calls))
ok("backup", post("/api/ad/data/backup", {}, uid=ADM).get_json()["code"] == "ok")
ok("bad data kind", post("/api/ad/data/secrets", {}, uid=ADM).get_json()["code"] == "bad")
ok("data non-admin", post("/api/ad/data/orders", {}, uid=CUST).status_code == 403)
# ---- promos
ok("promo create", post("/api/ad/promo/new", {"code": "welcome", "kind": "percent", "value": 10}, uid=ADM).get_json()["code"] == "ok")
ok("promo dup", post("/api/ad/promo/new", {"code": "WELCOME", "kind": "percent", "value": 10}, uid=ADM).get_json()["code"] == "taken")
ok("promo bad", post("/api/ad/promo/new", {"code": "x", "kind": "percent", "value": 10}, uid=ADM).get_json()["code"] == "bad")
ok("promo >100%", post("/api/ad/promo/new", {"code": "BIG", "kind": "percent", "value": 150}, uid=ADM).get_json()["code"] == "bad")
post("/api/ad/promo/WELCOME/toggle", {}, uid=ADM)
ok("promo paused", not [p for p in post("/api/ad/promos", {}, uid=ADM).get_json()["promos"] if p["code"] == "WELCOME"][0]["active"])
# ---- admins & invites
ok("add admin", post("/api/ad/admin/add", {"id": STAFF}, uid=ADM).get_json()["code"] == "ok" and db.get("users", STAFF)["is_admin"] == 1)
ok("remove admin", post("/api/ad/admin/remove", {"id": STAFF}, uid=ADM).get_json()["code"] == "ok" and db.get("users", STAFF)["is_admin"] == 0)
ok("cannot remove root", post("/api/ad/admin/remove", {"id": ADM}, uid=ADM).get_json()["code"] == "bad")
ok("add unknown", post("/api/ad/admin/add", {"id": 424242}, uid=ADM).get_json()["code"] == "nouser")
iv = post("/api/ad/invite", {"kind": "shop"}, uid=ADM).get_json()
ok("invite link", iv["url"].startswith("https://t.me/testbot?start=inv_") and db.one("SELECT * FROM invites WHERE kind='shop'"), iv)
# ---- staff
ok("owner invites staff", post("/api/mg/shop/%d/staff/invite" % sid, {}, uid=OWN).get_json()["code"] == "ok" and db.one("SELECT * FROM invites WHERE kind='staff' AND shop_id=?", (sid,)))
db.insert("shop_staff", shop_id=sid, user_id=STAFF)
ok("owner lists staff", [s["id"] for s in post("/api/mg/shop/%d/staff" % sid, {}, uid=OWN).get_json()["staff"]] == [STAFF])
ok("staff cannot manage staff", post("/api/mg/shop/%d/staff" % sid, {}, uid=STAFF).status_code == 403)
ok("stranger cannot", post("/api/mg/shop/%d/staff/invite" % sid, {}, uid=OTH).status_code == 403)
post("/api/mg/shop/%d/staff/%d/remove" % (sid, STAFF), {}, uid=OWN)
ok("staff removed", post("/api/mg/shop/%d/staff" % sid, {}, uid=OWN).get_json()["staff"] == [])
# ---- bot message editing
from bot import i18n
r = post("/api/ad/msgs", {"q": "welcome"}, uid=ADM).get_json()
ok("msgs search", any(i["key"] == "welcome" for i in r["items"]), r)
m = post("/api/ad/msg", {"key": "welcome"}, uid=ADM).get_json()
ok("msg detail has placeholders", m["placeholders"] == ["brand"], m)
ok("missing placeholder refused", post("/api/ad/msg/save", {"key": "welcome", "lang": "en", "text": "Hi there"}, uid=ADM).get_json()["code"] == "placeholders")
ok("extra placeholder refused", post("/api/ad/msg/save", {"key": "welcome", "lang": "en", "text": "Hi {brand} {oops}"}, uid=ADM).get_json()["code"] == "placeholders")
ok("save override", post("/api/ad/msg/save", {"key": "welcome", "lang": "en", "text": "Ciao {brand}!"}, uid=ADM).get_json()["code"] == "ok")
ok("bot uses override", i18n.t("en", "welcome", brand="X") == "Ciao X!")
ok("marked edited", [i for i in post("/api/ad/msgs", {"q": "welcome"}, uid=ADM).get_json()["items"] if i["key"] == "welcome"][0]["edited"])
ok("reset", post("/api/ad/msg/reset", {"key": "welcome"}, uid=ADM).get_json()["code"] == "ok" and "Ciao" not in i18n.t("en", "welcome", brand="X"))
ok("unknown key 404", post("/api/ad/msg", {"key": "nope_nope"}, uid=ADM).status_code == 404)
ok("msgs non-admin", post("/api/ad/msgs", {}, uid=CUST).status_code == 403)
print("\nFAILURES:", fails or "none")
