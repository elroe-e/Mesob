import os, sys, tempfile, json, hmac, hashlib, io
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN",
                  BASE_URL="https://x.example", BROADCAST_SYNC="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime
from bot.tg import FakeTg
from bot.util import now
from bot.services import wallet
tg = FakeTg(); runtime.set_tg(tg)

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
def post(path, data=None, uid=9001):
    return c.post(path, json=data or {}, headers={"X-Init-Data": init_data(uid)})

ADM, CUST, OWN, RID, R2 = 1, 9101, 9102, 9103, 9104
for u in (ADM, CUST, OWN, RID, R2, 9105):
    post("/api/bootstrap", uid=u)
db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", created_at=now())
db.insert("riders", user_id=RID, name="Abebe", phone="0922", vehicle="Motorbike", status="active", created_at=now())

# ---- tickets
t1 = db.insert("tickets", user_id=CUST, kind="cust", text="<b>Wrong</b> order", status="open", created_at=now())
t2 = db.insert("tickets", user_id=RID, kind="rider_issue", text="Customer not answering", status="open", created_at=now())
db.insert("tickets", user_id=CUST, kind="cust", text="old", status="closed", created_at=now())
ok("customer cannot list tickets", post("/api/ad/tickets", uid=CUST).status_code == 403)
ok("owner cannot read ticket", post(f"/api/ad/ticket/{t1}", uid=OWN).status_code == 403)
r = post("/api/ad/tickets", uid=ADM).json
ok("admin lists open tickets", {t["id"] for t in r["tickets"]} == {t1, t2}, str(r))
ok("html stripped in list", all("<" not in t["text"] for t in r["tickets"]))
ok("closed scope", len(post("/api/ad/tickets", {"scope": "closed"}, uid=ADM).json["tickets"]) == 1)
r = post(f"/api/ad/ticket/{t1}", uid=ADM).json["ticket"]
ok("ticket detail", r["id"] == t1 and r["user_id"] == CUST and r["status"] == "open")
ok("missing ticket 404", post("/api/ad/ticket/99999", uid=ADM).status_code == 404)
ok("empty reply rejected", post(f"/api/ad/ticket/{t1}/reply", {"text": " "}, uid=ADM).json["code"] == "bad")
n0 = len(tg.sent(CUST))
ok("reply ok", post(f"/api/ad/ticket/{t1}/reply", {"text": "Sorry <3 we fix it"}, uid=ADM).json["code"] == "ok")
ok("reply delivered + escaped", len(tg.sent(CUST)) == n0 + 1 and "&lt;3" in tg.last_text(CUST) and f"#{t1}" in tg.last_text(CUST))
ok("note saved", "fix it" in db.get("tickets", t1)["admin_note"])
ok("bad refund rejected", post(f"/api/ad/ticket/{t1}/refund", {"amount": 0}, uid=ADM).json["code"] == "bad")
ok("huge refund rejected", post(f"/api/ad/ticket/{t1}/refund", {"amount": 999999}, uid=ADM).json["code"] == "bad")
b0 = wallet.balance(CUST)
ok("refund ok", post(f"/api/ad/ticket/{t1}/refund", {"amount": 120}, uid=ADM).json["code"] == "ok")
ok("wallet credited", wallet.balance(CUST) == b0 + 120)
ok("ticket closed by refund", db.get("tickets", t1)["status"] == "closed")
ok("no double refund", post(f"/api/ad/ticket/{t1}/refund", {"amount": 120}, uid=ADM).json["code"] == "handled" and wallet.balance(CUST) == b0 + 120)
ok("close ok", post(f"/api/ad/ticket/{t2}/close", uid=ADM).json["code"] == "ok" and db.get("tickets", t2)["status"] == "closed")
ok("close twice handled", post(f"/api/ad/ticket/{t2}/close", uid=ADM).json["code"] == "handled")
ok("dashboard counts open tickets", post("/api/ad/dashboard", uid=ADM).json["todo"]["tickets"] == 0)

# ---- broadcasts
ok("customer cannot broadcast", post("/api/ad/broadcast/send", {"audience": "all", "text": "x"}, uid=CUST).status_code == 403)
info = post("/api/ad/broadcast/info", uid=ADM).json
cnt = {a["key"]: a["count"] for a in info["audiences"]}
ok("audience counts", cnt["riders"] == 1 and cnt["shops"] == 1 and cnt["all"] >= 6, str(cnt))
ok("bad audience", post("/api/ad/broadcast/send", {"audience": "zzz", "text": "x"}, uid=ADM).json["code"] == "bad")
ok("empty text", post("/api/ad/broadcast/send", {"audience": "all", "text": "  "}, uid=ADM).json["code"] == "bad")
ok("too long", post("/api/ad/broadcast/send", {"audience": "all", "text": "x" * 4000}, uid=ADM).json["code"] == "bad")
tg.calls.clear()
r = post("/api/ad/broadcast/send", {"audience": "me", "text": "Test <i>only</i>"}, uid=ADM).json
ok("test to me", r["code"] == "ok" and r["total"] == 1 and len(tg.sent(ADM)) == 1 and "&lt;i&gt;" in tg.last_text(ADM), str(r))
tg.calls.clear()
r = post("/api/ad/broadcast/send", {"audience": "riders", "text": "Rain bonus today"}, uid=ADM).json
ok("riders only", r["code"] == "ok" and r["total"] == 1 and len(tg.sent(RID)) == 1 and not tg.sent(CUST), str(r))
b = db.get("broadcasts", r["id"])
ok("broadcast recorded", b["status"] == "done" and b["ok"] == 1 and b["fail"] == 0)
st = post(f"/api/ad/broadcast/{r['id']}", uid=ADM).json
ok("status endpoint", st["status"] == "done" and st["total"] == 1)
tg.calls.clear(); tg.fail_for.add(CUST)
r = post("/api/ad/broadcast/send", {"audience": "all", "text": "Hello everyone"}, uid=ADM).json
b = db.get("broadcasts", r["id"])
ok("blocked users counted as failed", b["fail"] == 1 and b["ok"] == b["total"] - 1, str(dict(b)))
tg.fail_for.clear()
db.insert("broadcasts", by_user=1, audience="all", text="x", total=5, status="running", created_at=now())
ok("busy while another is running", post("/api/ad/broadcast/send", {"audience": "all", "text": "again"}, uid=ADM).json["code"] == "busy")
db.run("DELETE FROM broadcasts WHERE status='running'")
ok("history in info", len(post("/api/ad/broadcast/info", uid=ADM).json["history"]) >= 3)

# ---- in-app sign-up
r = post("/api/apply/state", uid=CUST).json
ok("state: nothing yet", r["rider"] == "" and r["shops"] == [] and len(r["categories"]) >= 3, str(r)[:200])
ok("rider: bad name", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "", "phone": "0911223344", "vehicle": "Car"}, uid=CUST).json["field"] == "name")
ok("rider: bad phone", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "Kebede", "phone": "123", "vehicle": "Car"}, uid=CUST).json["field"] == "phone")
ok("rider: bad vehicle", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "Kebede", "phone": "0911223344", "vehicle": "Rocket"}, uid=CUST).json["field"] == "vehicle")
tg.calls.clear()
ok("rider applies", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "Kebede", "phone": "+251911223344", "vehicle": "Bajaj"}, uid=CUST).json["code"] == "ok")
row = db.get("riders", CUST, key="user_id")
ok("rider pending, phone normalized", row["status"] == "pending" and row["phone"] == "0911223344" and row["vehicle"] == "Bajaj")
ok("admin notified with buttons", len(tg.sent(ADM)) == 1 and "ad:rdok:" in json.dumps(tg.sent(ADM)[0]))
ok("rider cannot apply twice", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "K", "phone": "0911223344", "vehicle": "Car"}, uid=CUST).json["code"] == "exists")
ok("pending rider cannot go on duty", post("/api/mg/me", uid=CUST).json["rider"] is False)
ok("state shows pending", post("/api/apply/state", uid=CUST).json["rider"] == "pending")
ok("admin approves via app", post(f"/api/ad/rider/{CUST}/approve", uid=ADM).json["code"] == "ok" and post("/api/mg/me", uid=CUST).json["rider"])
db.update("riders", "user_id", RID, status="rejected")
ok("rejected rider can reapply", post("/api/apply/rider", {"area": "Bishoftu", "emergency_name": "Mom", "emergency_phone": "0911000000", "agree": True, "name": "Abebe", "phone": "0922334455", "vehicle": "Car"}, uid=RID).json["code"] == "ok"
   and db.get("riders", RID, key="user_id")["status"] == "pending")

cat = post("/api/apply/state", uid=R2).json["categories"][0]["id"]
good = {"name": "Mama's Kitchen", "category": cat, "phone": "0912345678", "description": "Home food", "lat": 8.75, "lng": 38.98, "agree": True}
for k, bad, fld in (("name", " ", "name"), ("phone", "55", "phone"), ("category", 9999, "category"), ("lat", None, "location"), ("lat", 0, "location")):
    x = dict(good); x[k] = bad
    if k == "lat" and bad == 0: x["lng"] = 0
    ok(f"shop: bad {fld}", post("/api/apply/shop", x, uid=R2).json.get("field") == fld, str(x))
ok("shop: out-of-range location", post("/api/apply/shop", dict(good, lat=91), uid=R2).json["field"] == "location")
tg.calls.clear()
r = post("/api/apply/shop", good, uid=R2).json
ok("shop applies", r["code"] == "ok")
sid = r["id"]; s = db.get("shops", sid)
ok("shop pending + owned", s["status"] == "pending" and s["owner_id"] == R2 and s["name"] == "Mama's Kitchen")
ok("admin notified w/ approve btn", "ad:shok:" in json.dumps(tg.sent(ADM)[0]) if tg.sent(ADM) else False)
ok("duplicate pending name blocked", post("/api/apply/shop", good, uid=R2).json["code"] == "exists")
ok("applicant sees pending shop", post("/api/apply/state", uid=R2).json["shops"][0]["status"] == "pending")
ok("pending shop opens manage tab", len(post("/api/mg/me", uid=R2).json["shops"]) == 1)
def upl(path, data, uid):
    return c.post(path, data={"file": (io.BytesIO(data), "l.jpg")}, headers={"X-Init-Data": init_data(uid)}, content_type="multipart/form-data")
ok("others cannot attach license", upl(f"/api/apply/shop/{sid}/license", b"\xff\xd8\xff\xe0" + b"1" * 50, CUST).status_code == 403)
ok("non-image license rejected", upl(f"/api/apply/shop/{sid}/license", b"hello world not an image", R2).json["code"] == "bad_file")
tg.calls.clear()
ok("license ok", upl(f"/api/apply/shop/{sid}/license", b"\xff\xd8\xff\xe0" + b"2" * 80, R2).json["code"] == "ok")
ok("license stored (viewed in-app by admins only)", db.get("shops", sid)["license_file_id"].startswith("FAKEUP"))
ok("admin approves shop via app", post(f"/api/ad/shop/{sid}/approve", uid=ADM).json["code"] == "ok" and db.get("shops", sid)["status"] == "active")
ok("license blocked after approval", upl(f"/api/apply/shop/{sid}/license", b"\xff\xd8\xff\xe0" + b"3" * 80, R2).status_code == 403)
for i in range(4):
    post("/api/apply/shop", dict(good, name=f"Shop {i}"), uid=R2)
ok("shop limit enforced", post("/api/apply/shop", dict(good, name="One too many"), uid=R2).json["code"] == "limit")
ok("anonymous blocked", c.post("/api/apply/state", json={}).status_code in (401, 403))

print("\nFAILURES:", fails or "none")
sys.exit(1 if fails else 0)
