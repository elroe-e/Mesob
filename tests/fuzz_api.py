import re, json, itertools, random
from simlib import *
import app as A
shops, items = world(2, 3, 6); S = shops[0]
oid, _ = place_order(1000, S, items[S][:1])
db.run("UPDATE orders SET status='picked_up', rider_id=200 WHERE id=?", (oid,))
# admin + shop owner + rider users
users = {"cust": 1000, "stranger": 1999, "rider": 200}
try:
    adm = db.one("SELECT id FROM users WHERE is_admin=1")["id"]; users["admin"] = adm
except Exception: pass
own = db.one("SELECT owner_id FROM shops WHERE id=?", (S,)); 
if own and own["owner_id"]: users["owner"] = own["owner_id"]
import glob
KEYS = sorted(set(k for f in glob.glob("../bot/**/*.py", recursive=True) for k in re.findall(r'(?:d|data|b|j|body\(\)|req)\.get\(\s*"(\w+)"', open(f).read())))
print("keys:", len(KEYS))
def allkeys(v): return {k: v for k in KEYS}
payloads = [allkeys({"a": 1}), allkeys([1, {"b": 2}]), allkeys(10**30), allkeys("x" * 3000), allkeys(True), allkeys(-1), allkeys(1e300), allkeys(None), allkeys(""), allkeys("0"), allkeys(0), None, {}, {"id": None, "qty": -1, "text": "x" * 20000, "lat": "a", "lng": [], "name": {"a": 1}, "price": "NaN", "ref": "'; DROP TABLE users;--"},
            {"item_id": 10**12, "qty": 10**9, "lat": 1e308, "lng": -1e308, "days": -5, "amount": -1, "phone": "💥" * 50}, [1, 2, 3], "str"]
bad = []; n = 0
rules = [r for r in A.app.url_map.iter_rules() if "POST" in r.methods and r.rule.startswith("/api/")]
skip = re.compile(r"/api/(web/login|admin/restore|ad/restore|ad/data/restore|ad/(shop|rider)/.+/(delete|remove))")
for r in rules:
    if skip.search(r.rule): continue
    path = re.sub(r"<(?:int:)?(\w+)>", lambda m: "1" if "id" in m.group(1) or m.group(1) in ("oid", "sid", "iid", "uid", "tid", "pid") else "x", r.rule)
    for role, uid in users.items():
        for p in payloads:
            try:
                resp = raw(path, uid, json=p) if not isinstance(p, str) else raw(path, uid, data=p, content_type="application/json")
            except Exception as e:
                bad.append((path, role, repr(p)[:40], "EXC " + repr(e)[:80])); continue
            n += 1
            if resp.status_code >= 500: bad.append((path, role, repr(p)[:40], resp.status_code))
print("requests:", n, "routes:", len(rules))
seen = set()
for b in bad:
    k = (b[0], b[3])
    if k in seen: continue
    seen.add(k); print("BAD", b)
print("5xx endpoints:", len(seen))
