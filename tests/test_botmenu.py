import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
from bot import config
from bot.util import now
config.BASE_URL = "https://shop.example"
fails = []
def check(n, c, x=""):
    print(("PASS " if c else "FAIL ") + n + (f"  {x}" if not c else ""))
    if not c: fails.append(n)
CUST, OWNER, RIDER, ADMIN = 3001, 3002, 3003, 1
def last_kb(uid):
    for c in reversed(tg.calls):
        if c.get("chat_id") == uid and c.get("reply_markup"):
            return [b for r in c["reply_markup"].get("inline_keyboard", []) for b in r]
    return []
def last_text(uid):
    for c in reversed(tg.calls):
        if c.get("chat_id") == uid and c.get("text"): return c["text"]
    return ""
for u in (ADMIN, CUST, OWNER, RIDER):
    msg(u, "/start"); click(u, "m:setlang:en")
# customer: exactly one button, opens the app
msg(CUST, "/start"); b = last_kb(CUST)
check("customer sees ONE button", len(b) == 1 and b[0]["web_app"]["url"] == "https://shop.example/app", str(b))
msg(CUST, "random words"); check("any text returns the single button", len(last_kb(CUST)) == 1)
msg(CUST, "/menu"); check("/menu still works, same single button", len(last_kb(CUST)) == 1)
click(CUST, "m:home"); check("old Back-to-menu buttons land on the same screen", len(last_kb(CUST)) == 1)
# staff get Manage too
db.run("UPDATE users SET is_admin=1, admin_role='support' WHERE id=?", (CUST,)); msg(CUST, "/start")
check("support admin gets Manage button", [x["web_app"]["url"] for x in last_kb(CUST)][-1].endswith("/app?go=manage"))
db.run("UPDATE users SET is_admin=0, admin_role='full' WHERE id=?", (CUST,))
msg(ADMIN, "/start"); check("admin gets 2 buttons", len(last_kb(ADMIN)) == 2 and last_kb(ADMIN)[1]["web_app"]["url"].endswith("go=manage"))
sid = db.insert("shops", name="Test Shop", category_id=1, owner_id=OWNER, phone="0911000000", lat=8.75, lng=38.98, status="active", created_at=now())
msg(OWNER, "/start"); check("shop owner gets Manage", len(last_kb(OWNER)) == 2)
db.run("INSERT INTO riders(user_id,name,phone,vehicle,status,created_at) VALUES(?,?,?,?,?,?)", (RIDER, "R", "0911", "Bicycle", "pending", now()))
msg(RIDER, "/start"); check("pending rider: no Manage button", len(last_kb(RIDER)) == 1)
db.run("UPDATE riders SET status='active' WHERE user_id=?", (RIDER,)); msg(RIDER, "/start"); check("active rider gets Manage", len(last_kb(RIDER)) == 2)
# deep links
msg(CUST, f"/start shop_{sid}"); b = last_kb(CUST)
check("shop link opens that shop in the app", len(b) == 1 and b[0]["web_app"]["url"] == f"https://shop.example/app?shop={sid}" and "Test Shop" in last_text(CUST), str(b))
db.run("UPDATE shops SET status='pending' WHERE id=?", (sid,)); msg(CUST, f"/start shop_{sid}")
check("inactive shop link falls back to home", last_kb(CUST)[0]["web_app"]["url"] == "https://shop.example/app")
db.run("UPDATE shops SET status='active' WHERE id=?", (sid,))
msg(CUST, "/start shop_99999"); check("unknown shop link is safe", len(last_kb(CUST)) >= 1)
# registration buttons (old messages) open the app form
click(CUST, "rg:rider"); check("old Become-a-rider button opens the form", any(x.get("web_app", {}).get("url", "").endswith("apply=rider") for x in last_kb(CUST)))
# alert buttons for staff are untouched
click(ADMIN, "ad:home"); check("admin chat panel still reachable for alerts", len(last_kb(ADMIN)) > 2)
import app as A
check("command list is short", [c for c, _ in A.COMMANDS] == ["start", "lang", "help", "id"])
print("FAILURES:", fails or "none"); sys.exit(1 if fails else 0)
