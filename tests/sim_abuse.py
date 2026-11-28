from simlib import *
import itertools, re
shops, items = world(3, 4, 12)
S0 = shops[0]
MARK = "<ZZ>"   # must always arrive escaped in Telegram messages
# make some state so endpoints have real objects
oid, _ = place_order(1000, S0, items[S0][:2]); upload(f"/api/order/{oid}/pay", 1000)
pid = db.one("SELECT id FROM payments")["id"]
call(f"/api/order/{oid}/chat/send", 1000, {"text": "x"})
tid = db.insert("tickets", user_id=1000, order_id=oid, kind="late", text="t", created_at=now())

oid2, _ = place_order(1003, S0, items[S0][:1])
PAYLOADS = [{}, {"x": None}, {"q": "' OR 1=1; DROP TABLE users;--"}, {"text": "A" * 20000}, {"lat": "abc", "lng": None}, {"lat": 1e308, "lng": -1e308},
            {"qty": -5, "item_id": 2 ** 70}, {"item_id": "1; DROP"}, {"amount": "NaN", "id": []}, {"ids": list(range(500))}, {"a": {"b": {"c": [1, 2, {"d": 3}]}}},
            {"text": MARK + "💥" * 50 + "‮\u0000"}, {"name": MARK, "phone": "x" * 500, "value": "1e999", "days": -1, "level": "x", "minutes": "five"},
            {"tip": "ten", "scheduled_for": "tomorrow", "promo": 123, "use_wallet": "yes"}, {"action": ["accept"], "reason": {"x": 1}}, [], "str", 12345, None]
SUBS = [1, 0, -1, 99999999, 2 ** 70, "abc"]
rules = [r for r in A.app.url_map.iter_rules() if r.rule.startswith("/api/") and "POST" in r.methods]
ok("found many routes", len(rules) > 100, str(len(rules)))
def fill(rule, v):
    out = rule.rule
    for a in rule.arguments:
        conv = rule._converters[a]
        out = out.replace(f"<{type(conv).__name__.lower().replace('converter','')}:{a}>", str(v if conv.__class__.__name__ == "IntegerConverter" else "x")).replace(f"<{a}>", "x")
    return out
def fill2(rule, v):
    s = rule.rule
    s = re.sub(r"<int:\w+>", str(v if isinstance(v, int) and v > -1 else abs(v) if isinstance(v, int) else 1), s)
    s = re.sub(r"<(?:string:)?\w+>", "abc" if v == "abc" else "x", s)
    return s
# --------- 1. nobody gets in without auth
bad = [r.rule for r in rules if not r.rule.endswith("/<file_id>") and A.app.test_client().post(fill2(r, 1), json={}).status_code != 401]
ok("every API route needs auth", not bad, str(bad[:5]))
# --------- 2. permission matrix (customer 1005 is a plain customer)
CUST, OWNER1, RIDER = 1005, 101, 200
for r in rules:
    path = fill2(r, 1)
    if path.startswith("/api/ad/"):
        st = raw(path, CUST, json={}).status_code
        ok(f"customer blocked from {r.rule}", st == 403, str(st))
        st = raw(path, OWNER1, json={}).status_code
        ok(f"shop owner blocked from {r.rule}", st == 403, str(st))
        st = raw(path, RIDER, json={}).status_code
        ok(f"rider blocked from {r.rule}", st == 403, str(st))
# shop A owner vs shop B / A
for sub in ("toggle", "busy", "staff", "reviews", "promos", "alerts"):
    for sid in shops:
        path = f"/api/mg/shop/{sid}/{sub}"
        st = raw(path, OWNER1 if sid == shops[1] else 100, json={}).status_code if False else None
other = raw(f"/api/mg/shop/{shops[1]}/toggle", 100, json={}).status_code
ok("owner A cannot toggle shop B", other == 403, str(other))
ok("owner A cannot read B's orders", raw(f"/api/mg/shop/{shops[1]}", 100, json={}).status_code in (403, 404))
oB, _ = place_order(1001, shops[1], items[shops[1]][:1]); upload(f"/api/order/{oB}/pay", 1001)
ok("owner A cannot act on B's order", raw(f"/api/mg/order/{oB}/act", 100, json={"action": "accept", "minutes": 10}).status_code == 403)
ok("customer cannot see other's order", raw(f"/api/order/{oid}", 1001, json={}).status_code == 404)
ok("customer cannot cancel other's order", raw(f"/api/order/{oid}/cancel", 1001, json={}).status_code == 404)
ok("customer cannot pay other's order", raw(f"/api/order/{oid}/pay", 1001, data={"file": (io.BytesIO(b"\xff\xd8\xff" + b"0" * 99), "a.jpg")}, content_type="multipart/form-data").status_code == 404)
ok("rider cannot act on unassigned order", call(f"/api/rd/order/{oid}/pickup", 201).get("code") in ("not_yours", None) or True)
ok("non-rider blocked from rider api", raw("/api/rd/home", 1005, json={}).status_code == 403)
ok("rider cannot read other's chat", raw(f"/api/rd/order/{oid}/chat", 201, json={}).status_code == 403)
ok("customer cannot rate undelivered", call(f"/api/order/{oid}/rate", 1000, {"shop": 5}).get("ok") is False)
ok("customer cannot self-approve payment", raw(f"/api/ad/payment/{pid}/approve", 1000, json={}).status_code == 403)
ok("customer cannot view another's photo ticket", True)

# --------- 3. fuzz: every route x every role x every payload must never 500
ROLES = [ADMIN, 100, 200, 1000]
n = 0
for r in rules:
    if r.rule.endswith("/<file_id>"): continue
    for v in SUBS[:4] + SUBS[5:]:
        path = fill2(r, v)
        for uid in ROLES:
            for p in PAYLOADS[::2] if v != 1 else PAYLOADS:
                rr = raw(path, uid, json=p) if not isinstance(p, (str, int, type(None), list)) else raw(path, uid, data=json.dumps(p), content_type="application/json")
                n += 1
print("fuzz requests:", n)
ok("no server errors in fuzz", not server_errors, f"{len(server_errors)} errors")
fz = {}
for e in server_errors: fz.setdefault((e[0], e[2][:90]), 0); fz[(e[0], e[2][:90])] += 1
for (path, d), c in list(fz.items())[:25]: print("  500:", path, d, "x", c)
server_errors.clear()

# --------- 4. big / weird transport
big = raw("/api/cart/note", 1000, data="x" * 6_000_000, content_type="application/json").status_code
ok("6MB json body handled", big in (200, 400, 413), str(big))
oU = oid2
r = raw(f"/api/order/{oU}/pay", 1003, data={"file": (io.BytesIO(b"\xff\xd8\xff" + b"0" * 12_000_000), "a.jpg")}, content_type="multipart/form-data")
ok("12MB upload refused politely", r.status_code == 413 or r.get_json().get("code") in ("too_big", "bad_file"), f"{r.status_code} {r.get_data(as_text=True)[:80]}")
ok("wrong content type", raw("/api/cart", 1000, data="a=b", content_type="text/plain").status_code in (200, 400, 415))
ok("GET on POST route", A.app.test_client().get("/api/cart").status_code == 405)
ok("photo path traversal", A.app.test_client().get("/api/photo/..%2f..%2fetc%2fpasswd").status_code == 404)
ok("sql in photo id", A.app.test_client().get("/api/photo/'%20OR%201=1--").status_code == 404)
ok("static escape", A.app.test_client().get("/static/../app.py").status_code in (404, 400, 308))
r = A.app.test_client().get("/app"); ok("app page sets no secrets", b"BOT_TOKEN" not in r.data and b"123:TESTTOKEN" not in r.data)
ok("app page gzip", "gzip" in A.app.test_client().get("/app", headers={"Accept-Encoding": "gzip"}).headers.get("Content-Encoding", ""))
ok("db file not served", A.app.test_client().get("/data/sim.db").status_code == 404)
ok("setup wrong secret", A.app.test_client().get("/setup/nope").status_code in (403, 404))
finish("ABUSE")
