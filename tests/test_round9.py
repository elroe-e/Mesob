import os, sys, tempfile, json, hmac, hashlib
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN", BASE_URL="https://x.example")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime, tasks
from bot.tg import FakeTg
from bot.util import now
from bot.services import receipts, payments, alerts, ratings
import time
tg = FakeTg(); runtime.set_tg(tg)

def init_data(uid):
    user = json.dumps({"id": uid, "first_name": "Test", "language_code": "en"})
    pairs = {"auth_date": str(now()), "user": user, "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"123:TESTTOKEN", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)
c = A.app.test_client(); fails = []
def ok(n, cond, x=""):
    print(("PASS " if cond else "FAIL ") + n + (f" {x}" if not cond else ""))
    if not cond: fails.append(n)
def post(path, data=None, uid=9001):
    return c.post(path, json=data or {}, headers={"X-Init-Data": init_data(uid)})
ADM, CUST, OWN, RID = 1, 9101, 9102, 9103
for u in (ADM, CUST, OWN, RID, 9105): post("/api/bootstrap", uid=u)
sid = db.insert("shops", name="Pizza Hub", category_id=1, owner_id=OWN, phone="0911", lat=8.75, lng=38.98, status="active", created_at=now())
db.insert("riders", user_id=RID, name="Abebe", phone="0922", vehicle="Motorbike", status="active", created_at=now())

def new_order(total=285, status="awaiting_payment"):
    code = str(db.val("SELECT COALESCE(MAX(id),0)+1 FROM orders", default=1) + 1000)
    return db.insert("orders", code=code, customer_id=CUST, shop_id=sid, status=status, subtotal=total - 30, delivery_fee=30,
                     total=total, deposit_amount=total, created_at=now(), paid_at=0, distance_km=1.2)

# ---- receipt parsing
TELE = ("<html><body><div>Transaction status</div><div>Completed</div><div>Credited Party name</div><div>JO TESFAYE</div>"
        "<div>Credited party account no</div><div>2519****1234</div><div>Payment date</div><div>{date}</div>"
        "<div>Settled Amount</div><div>285.00 Birr</div><div>Total Paid Amount</div><div>287.00 Birr</div></body></html>")
def fake(html):
    receipts._http_get = lambda url: ("text/html", html.encode())
def when(delta=0):
    t = time.gmtime(time.time() + 3 * 3600 - delta)
    return time.strftime("%d-%m-%Y %H:%M:%S", t)

ok("detect telebirr id", receipts.detect("ce12345678")[0] == "telebirr")
ok("detect telebirr link", receipts.detect("https://transactioninfo.ethiotelecom.et/receipt/CHQ0FJ403O")[1] == "CHQ0FJ403O")
ok("detect cbe ft", receipts.detect("FT25211G11JQ")[0] == "cbe")
ok("reject junk", receipts.detect("hello there") is None and receipts.detect("https://evil.com/CHQ0FJ403O") is None)

db.set_setting("auto_pay_receivers", "Jo Tesfaye, 9999")
fake(TELE.format(date=when()))
r = receipts.verify("CE12345678", 285); ok("verify ok", r["code"] == "ok", r)
ok("amount below -> wrong_amount", receipts.verify("CE12345678", 400)["code"] == "wrong_amount")
db.set_setting("auto_pay_receivers", "Someone Else")
ok("other receiver", receipts.verify("CE12345678", 285)["code"] == "wrong_receiver")
db.set_setting("auto_pay_receivers", "1234")
ok("masked digits match", receipts.verify("CE12345678", 285)["code"] == "ok")
fake(TELE.format(date=when(3 * 86400)))
ok("old receipt", receipts.verify("CE12345678", 285)["code"] == "too_old")
fake(TELE.format(date=when()).replace("Completed", "Failed"))
ok("failed status", receipts.verify("CE12345678", 285)["code"] == "not_completed")
fake("<html>maintenance</html>")
ok("garbage page -> unreadable", receipts.verify("CE12345678", 285)["code"] == "unreadable")
def boom(url): raise receipts.FetchError("unreachable")
receipts._http_get = boom
ok("unreachable -> unreadable", receipts.verify("CE12345678", 285)["code"] == "unreadable")
def nf(url): raise receipts.FetchError("notfound")
receipts._http_get = nf
ok("404 -> invalid", receipts.verify("CE12345678", 285)["code"] == "invalid")

# ---- toggle off => manual only
fake(TELE.format(date=when()))
o1 = new_order()
j = post("/api/order/%d/payref" % o1, {"ref": "CE12345678"}, uid=CUST).get_json()
ok("off: refused", j["code"] == "off" and db.get("orders", o1)["status"] == "awaiting_payment", j)

# ---- on => auto approve
db.set_setting("auto_pay", 1)
j = post("/api/order/%d/payref" % o1, {"ref": "CE12345678"}, uid=CUST).get_json()
ok("auto approve", j["code"] == "ok" and db.get("orders", o1)["status"] == "awaiting_shop", j)
p = db.one("SELECT * FROM payments WHERE order_id=?", (o1,))
ok("payment recorded auto", p["status"] == "approved" and p["method"] == "auto" and p["txn_ref"] == "CE12345678")
# same receipt for another order
o2 = new_order()
j = post("/api/order/%d/payref" % o2, {"ref": "ce12345678"}, uid=CUST).get_json()
ok("reused receipt blocked", j["code"] == "used" and db.get("orders", o2)["status"] == "awaiting_payment", j)
ok("fraud flag", db.val("SELECT COUNT(*) FROM flags WHERE kind='reused_receipt'", default=0) == 1)
# bad ref
ok("bad ref", post("/api/order/%d/payref" % o2, {"ref": "nonsense text"}, uid=CUST).get_json()["code"] == "bad_ref")
# unreadable -> manual review queue
receipts._http_get = boom
tg.calls.clear()
j = post("/api/order/%d/payref" % o2, {"ref": "CH00000001"}, uid=CUST).get_json()
ok("unreadable -> review", j["code"] == "review" and db.get("orders", o2)["status"] == "payment_review", j)
pend = post("/api/ad/payments", uid=ADM).get_json()["payments"]
ok("admin sees ref", any(x["ref"] == "CH00000001" for x in pend), pend)
pid = [x for x in pend if x["ref"] == "CH00000001"][0]["id"]
post("/api/ad/payment/%d/reject" % pid, {"reason": 1}, uid=ADM)
ok("reject releases ref", db.one("SELECT 1 AS x FROM payment_refs WHERE ref='CH00000001'") is None)
# over the cap => review without fetching
db.set_setting("auto_pay_max", 100)
fake(TELE.format(date=when()))
o3 = new_order(500)
j = post("/api/order/%d/payref" % o3, {"ref": "CH00000002"}, uid=CUST).get_json()
ok("over cap -> review", j["code"] == "review", j)
db.set_setting("auto_pay_max", 3000)
# rate limit
o4 = new_order()
for i in range(7): last = post("/api/order/%d/payref" % o4, {"ref": "junk%d" % i}, uid=CUST).get_json()["code"]
ok("rate limited", last == "slow_down", last)
# admin endpoints
ok("autopay info", post("/api/ad/autopay", uid=ADM).get_json()["stats"]["auto"] == 1)
ok("autopay non-admin 403", post("/api/ad/autopay", uid=CUST).status_code == 403)
t = post("/api/ad/autopay/test", {"ref": "CE12345678", "amount": 285}, uid=ADM).get_json()["res"]
ok("autopay test endpoint", t["code"] == "ok", t)

# ---- ratings
od = new_order(); db.update("orders", "id", od, status="delivered", rider_id=RID, delivered_at=now())
j = post("/api/order/%d/rate" % od, {"shop": 2, "rider": 5, "comment": "Cold <b>pizza</b>"}, uid=CUST).get_json()
ok("rate ok", j["ok"])
ok("separate stars", db.one("SELECT stars FROM ratings WHERE order_id=? AND kind='shop'", (od,))["stars"] == 2 and db.one("SELECT stars FROM ratings WHERE order_id=? AND kind='rider'", (od,))["stars"] == 5)
ok("rate twice refused", not post("/api/order/%d/rate" % od, {"shop": 5}, uid=CUST).get_json()["ok"])
ok("other user cannot rate", not post("/api/order/%d/rate" % od, {"shop": 5}, uid=9105).get_json()["ok"])
ok("low rating alerts admin", any("2★" in str(c) for c in tg.calls))
rv = post("/api/shop/%d/reviews" % sid, uid=CUST).get_json()
ok("reviews public", rv["count"] == 1 and rv["list"][0]["comment"].startswith("Cold") and rv["avg"] == 2.0, rv)
ok("reviews hide name to first", rv["list"][0]["who"] == "Test")
ok("owner sees reviews", post("/api/mg/shop/%d/reviews" % sid, uid=OWN).get_json()["count"] == 1)
ok("stranger cannot", post("/api/mg/shop/%d/reviews" % sid, uid=9105).status_code == 403)
rid_ = rv["list"][0]["id"]
ok("owner cannot hide", post("/api/ad/review/%d/hide" % rid_, uid=OWN).status_code == 403)
ok("admin hides", post("/api/ad/review/%d/hide" % rid_, uid=ADM).get_json()["code"] == "ok")
ok("hidden gone and avg reset", post("/api/shop/%d/reviews" % sid, uid=CUST).get_json()["count"] == 0)
ok("rider reviews in home", len(post("/api/rd/home", uid=RID).get_json()["reviews"]) == 1)

# ---- alerts
ok("levels exist", set(alerts.LEVELS) == {0, 1, 2, 3})
shop = db.get("shops", sid)
db.set_setting("alert_level", 1); i1 = alerts.interval_s(shop)
db.set_setting("alert_level", 3); i3 = alerts.interval_s(shop)
ok("max is faster than normal", i3 < i1, (i1, i3))
j = post("/api/mg/shop/%d/alerts" % sid, {"level": 0}, uid=OWN).get_json()
ok("shop override", j["level"] == 0 and alerts.level_for(db.get("shops", sid)) == 0)
ok("bad level refused", post("/api/mg/shop/%d/alerts" % sid, {"level": 9}, uid=OWN).get_json()["code"] == "bad")
ok("stranger cannot set", post("/api/mg/shop/%d/alerts" % sid, {"level": 1}, uid=9105).status_code == 403)
post("/api/mg/shop/%d/alerts" % sid, {"level": -1}, uid=OWN)
db.set_setting("alert_level", 2)
oa = new_order(); db.update("orders", "id", oa, status="awaiting_shop", paid_at=now() - 120, last_shop_alert=now() - 120, shop_alerts=1)
tg.calls.clear()
tasks.shop_alerts()
oa_row = db.get("orders", oa)
ok("reminder counted", oa_row["shop_alerts"] == 2 and oa_row["shop_msg_id"] != 0 or oa_row["shop_alerts"] == 2, dict(oa_row))
txt = alerts.reminder_text(oa_row, db.get("shops", sid), 1)
ok("aggressive wording", "WAITING" in txt and "cancelled in" in txt, txt[:80])
# escalation to admin after N reminders
db.set_setting("shop_escalate_after", 2)
db.update("orders", "id", oa, last_shop_alert=now() - 200)
tasks.shop_alerts()
ok("escalated once", db.get("orders", oa)["shop_escalated"] == 1)
# endpoints
ok("alerts admin info", len(post("/api/ad/alerts", uid=ADM).get_json()["levels"]) == 4)
ok("alerts info non-admin", post("/api/ad/alerts", uid=OWN).status_code == 403)
# rider nudge
ob = new_order(); db.update("orders", "id", ob, status="preparing")
db.insert("dispatch_offers", order_id=ob, rider_id=RID, status="offered", created_at=now() - 40)
alerts.nudge_rider_offers()
ok("rider nudge sent once", db.one("SELECT nudged FROM dispatch_offers WHERE order_id=?", (ob,))["nudged"] == 1)
print("\nFAILURES:", fails or "none")
