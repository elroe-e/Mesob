"""Shared harness for the live-readiness simulations."""
import os, sys, tempfile, json, hmac, hashlib, io, time, threading, random
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/sim.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:TESTTOKEN",
                  BASE_URL="https://x.example", BOT_USERNAME="testbot", BROADCAST_SYNC="1", WEBHOOK_SECRET="whsec", CRON_SECRET="cronsec")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime, tasks
from bot.tg import FakeTg
from bot.util import now
tg = FakeTg(); runtime.set_tg(tg)
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)
ADMIN = 1
fails = []; counts = {"pass": 0}
server_errors = []

def init_data(uid, name="User"):
    user = json.dumps({"id": uid, "first_name": f"{name}{uid}", "language_code": "en"})
    pairs = {"auth_date": str(now()), "user": user, "query_id": "q"}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"123:TESTTOKEN", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)

_local = threading.local()
def client():
    if not hasattr(_local, "c"):
        _local.c = A.app.test_client()
    return _local.c

def raw(path, uid, **kw):
    r = client().post(path, headers={"X-Init-Data": init_data(uid)}, **kw)
    if r.status_code >= 500:
        server_errors.append((path, r.status_code, r.get_data(as_text=True)[:200]))
    return r

def call(path, uid, data=None):
    r = raw(path, uid, json=data if data is not None else {})
    try:
        return r.get_json() or {}
    except Exception:
        return {"_status": r.status_code}

def upload(path, uid, data=b"\xff\xd8\xff\xe0" + b"0" * 300):
    r = raw(path, uid, data={"file": (io.BytesIO(data), "s.jpg")}, content_type="multipart/form-data")
    return r.get_json() or {}

def ok(name, cond, info=""):
    if cond:
        counts["pass"] += 1
    else:
        print(f"FAIL {name} {info}"); fails.append(name)

def finish(title):
    if server_errors:
        print("SERVER ERRORS:", len(server_errors))
        for e in server_errors[:8]: print("  ", e)
        fails.append("server_errors")
    print(f"\n{title}: {counts['pass']} checks passed; FAILURES:", fails or "none")
    sys.exit(1 if fails else 0)

def world(n_shops=3, n_riders=5, n_cust=30):
    """Shops (owner 100+i), riders (200+i, online, near), customers (1000+i)."""
    for u in [ADMIN] + [100 + i for i in range(n_shops)] + [200 + i for i in range(n_riders)] + [1000 + i for i in range(n_cust)]:
        call("/api/bootstrap", u)
    shops, items = [], {}
    for i in range(n_shops):
        sid = db.insert("shops", name=f"Shop {i}", category_id=1, owner_id=100 + i, phone=f"09110000{i}", lat=8.75 + i * 0.003, lng=38.98,
                        status="active", description="d", created_at=now(), open_time="00:00", close_time="23:59")
        shops.append(sid)
        items[sid] = [db.insert("items", shop_id=sid, section_id=0, name=f"Item {i}-{k}", price=50 + k * 25, created_at=now()) for k in range(5)]
    for i in range(n_riders):
        db.insert("riders", user_id=200 + i, name=f"Rider {i}", phone=f"09220000{i}", vehicle="Motorbike", status="active", online=1,
                  lat=8.752, lng=38.981, loc_at=now(), created_at=now())
    return shops, items

def place_order(cust, sid, item_ids, lat=8.755, lng=38.985, qty=1):
    call("/api/cart/clear", cust)
    for it in item_ids:
        r = call("/api/cart/add", cust, {"item_id": it, "qty": qty})
        if r.get("code") != "ok":
            return None, r
    r = call("/api/order", cust, {"lat": lat, "lng": lng, "phone": "0911000111", "landmark": "gate"})
    return (r.get("order") or {}).get("id"), r

def run_in_threads(fns):
    out = [None] * len(fns); ths = []
    def w(i, f):
        try: out[i] = f()
        except Exception as e: out[i] = e
    for i, f in enumerate(fns):
        t = threading.Thread(target=w, args=(i, f)); ths.append(t); t.start()
    for t in ths: t.join()
    return out
