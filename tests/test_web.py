import os, sys, tempfile, hmac, hashlib, time
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/m.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN", BASE_URL="https://x.example", BOT_USERNAME="MyBot")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime, miniapp_web as W
from bot.tg import FakeTg
from bot.util import now
runtime.set_tg(FakeTg())
c = A.app.test_client(); fails = []
def ok(n, cond):
    print(("PASS " if cond else "FAIL ") + n)
    if not cond: fails.append(n)
def widget(uid, token="123:TESTTOKEN", age=0, **extra):
    d = {"id": str(uid), "first_name": "Web", "username": "webby", "auth_date": str(now() - age)}; d.update(extra)
    chk = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    d["hash"] = hmac.new(hashlib.sha256(token.encode()).digest(), chk.encode(), hashlib.sha256).hexdigest(); return d
ok("info returns bot", c.get("/api/web/info").get_json()["bot"] == "MyBot")
r = c.post("/api/web/login", json=widget(9001)); tok = r.get_json().get("token")
ok("valid login gives token", r.status_code == 200 and tok and tok.startswith("web."))
ok("wrong token rejected", c.post("/api/web/login", json=widget(9001, token="9:OTHER")).status_code == 401)
ok("tampered id rejected", c.post("/api/web/login", json={**widget(9001), "id": "1"}).status_code == 401)
ok("stale login rejected", c.post("/api/web/login", json=widget(9001, age=7200)).status_code == 401)
ok("no hash rejected", c.post("/api/web/login", json={"id": "1", "auth_date": str(now())}).status_code == 401)
ok("junk body rejected", c.post("/api/web/login", data="x", content_type="application/json").status_code == 401)
h = {"X-Init-Data": tok}
b = c.post("/api/bootstrap", json={}, headers=h)
ok("token works on API", b.status_code == 200 and b.get_json()["user"]["id"] == 9001)
ok("cart works with token", c.post("/api/cart", json={}, headers=h).status_code == 200)
ok("no token -> 401", c.post("/api/bootstrap", json={}).status_code == 401)
ok("forged token -> 401", c.post("/api/bootstrap", json={}, headers={"X-Init-Data": tok[:-2] + "00"}).status_code == 401)
ok("payload swap -> 401", c.post("/api/bootstrap", json={}, headers={"X-Init-Data": W.make_token({"id": 1}).rsplit(".", 1)[0] + "." + tok.rsplit(".", 1)[1]}).status_code == 401)
old = W.make_token({"id": 9001}, days=-1)
ok("expired token -> 401", c.post("/api/bootstrap", json={}, headers={"X-Init-Data": old}).status_code == 401)
ok("admin via token is admin", c.post("/api/mg/me", json={}, headers={"X-Init-Data": W.make_token({"id": 1, "first_name": "A"})}).get_json().get("admin") is True)
ok("page served", b"web_tok" in c.get("/app").data and b"initData()" in c.get("/app").data)
ok("manage.js uses token", b"initData()" in c.get("/app/manage.js").data)
print("FAILS:", fails); sys.exit(1 if fails else 0)
