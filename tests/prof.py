"""Profile: realistic big dataset, time every main screen, count queries, find slow/unindexed queries."""
from simlib import *
import random, re, collections
random.seed(7)
shops, items = world(25, 40, 10)
t0 = now(); DAY = 86400
# --- bulk data: 600 customers, 8000 orders over 90 days, items, ledger, ratings, wallet tx, audit
c = db.conn(); c.execute("BEGIN")
for u in range(5000, 5600):
    c.execute("INSERT OR IGNORE INTO users(id,name,phone,lang,created_at,last_active) VALUES(?,?,?,?,?,?)", (u, f"Cust{u}", f"09{u:08d}", "en", t0 - random.randint(0, 90) * DAY, t0))
sts = ["delivered"] * 85 + ["cancelled"] * 10 + ["preparing", "ready", "awaiting_shop", "picked_up", "payment_review"]
oid = 0
for i in range(8000):
    s = random.choice(shops); u = random.randint(5000, 5599); st = random.choice(sts); ca = t0 - random.randint(0, 90 * DAY)
    cur = c.execute("INSERT INTO orders(code,customer_id,shop_id,rider_id,status,subtotal,delivery_fee,total,phone,created_at,paid_at,accepted_at,delivered_at,picked_at,lat,lng) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (f"B{i:05d}", u, s, 200 + i % 6, st, 400, 60, 460, f"09{u:08d}", ca, ca + 30, ca + 300, ca + 2400 if st == "delivered" else 0, ca + 1500, 8.75, 38.98))
    o = cur.lastrowid
    for it in random.sample(items[s], 2): c.execute("INSERT INTO order_items(order_id,item_id,name,unit_price,qty) VALUES(?,?,?,?,?)", (o, it, "x", 200, 2))
    if st == "delivered":
        for party, pid, amt in (("shop", s, 380), ("rider", 200 + i % 6, 50), ("platform", 0, 30)): c.execute("INSERT INTO ledger(party,party_id,order_id,amount,kind,settled,created_at) VALUES(?,?,?,?,?,?,?)", (party, pid, o, amt, "order", i % 3 == 0, ca))
        if i % 2 == 0: c.execute("INSERT INTO ratings(order_id,kind,target_id,user_id,stars,comment,created_at) VALUES(?,?,?,?,?,?,?)", (o, "shop", s, u, random.randint(3, 5), "good", ca))
    if i % 4 == 0: c.execute("INSERT INTO payments(order_id,user_id,kind,amount,status,created_at) VALUES(?,?,?,?,?,?)", (o, u, "full", 460, random.choice(["approved", "approved", "pending"]), ca))
for i in range(6000): c.execute("INSERT INTO wallet_tx(user_id,amount,kind,created_at) VALUES(?,?,?,?)", (random.randint(5000, 5599), 10, "x", t0 - i * 600))
for i in range(5000): c.execute("INSERT INTO audit_log(user_id,action,detail,created_at) VALUES(1,'x','#B00001 test',?)", (t0 - i * 300,))
c.execute("COMMIT"); c.execute("ANALYZE")
print("orders", db.val("SELECT COUNT(*) FROM orders"), "ledger", db.val("SELECT COUNT(*) FROM ledger"), "db MB", round(os.path.getsize(os.environ["DB_PATH"]) / 1e6, 1))

sql_log = []
def trace(q): sql_log.append(q)
def measure(label, path, uid, data=None, reps=3):
    best = None
    for _ in range(reps):
        sql_log.clear(); db.conn().set_trace_callback(trace)
        t = time.perf_counter(); r = raw(path, uid, json=data or {}); dt = (time.perf_counter() - t) * 1000
        db.conn().set_trace_callback(None)
        if best is None or dt < best[0]: best = (dt, len(sql_log), list(sql_log), len(r.get_data()), r.status_code)
    return label, best
CUST, OWNER, RIDER = 5001, 100, 200
tests = [("customer home", "/api/home", CUST), ("bootstrap", "/api/bootstrap", CUST), ("shop menu", f"/api/shop/{shops[0]}", CUST), ("my orders", "/api/orders", CUST),
         ("wallet", "/api/wallet", CUST), ("cart", "/api/cart", CUST),
         ("shop panel orders", f"/api/mg/shop/{shops[0]}", OWNER), ("shop menu mgmt", f"/api/mg/shop/{shops[0]}/menu", OWNER), ("shop reviews", f"/api/mg/shop/{shops[0]}/reviews", OWNER),
         ("rider home", "/api/rd/home", RIDER),
         ("admin dashboard", "/api/ad/dashboard", ADMIN), ("admin control", "/api/ad/control", ADMIN), ("admin orders", "/api/ad/orders", ADMIN), ("admin payments", "/api/ad/payments", ADMIN),
         ("admin shops", "/api/ad/shops", ADMIN), ("admin riders", "/api/ad/riders", ADMIN), ("admin payouts", "/api/ad/settle", ADMIN), ("admin scorecards 90d", "/api/ad/scorecards", ADMIN),
         ("admin profit", "/api/ad/profit", ADMIN), ("admin customers", "/api/ad/users", ADMIN), ("admin audit", "/api/ad/audit", ADMIN), ("admin broadcast info", "/api/ad/broadcast/info", ADMIN),
         ("admin search", "/api/ad/search", ADMIN), ("admin tickets", "/api/ad/tickets", ADMIN), ("admin flags", "/api/ad/flags", ADMIN)]
payload = {"/api/ad/scorecards": {"days": 90}, "/api/ad/search": {"q": "B0012"}}
res = []
print(f"{'screen':24}{'ms':>8}{'queries':>9}{'KB':>7}")
for label, path, uid in tests:
    lab, b = measure(label, path, uid, payload.get(path)); res.append((lab, path, b))
    print(f"{lab:24}{b[0]:8.0f}{b[1]:9d}{b[3] / 1024:7.1f}{'' if b[4] == 200 else '  HTTP ' + str(b[4])}")
# tick + cron cost
t = time.perf_counter(); tasks.tick(); print("cron tick: %.0f ms" % ((time.perf_counter() - t) * 1000))
sql_log.clear(); db.conn().set_trace_callback(trace); tasks.tick(); db.conn().set_trace_callback(None); print("cron tick queries:", len(sql_log))
# ---- unindexed scans among all SELECTs seen
seen = {}
for lab, path, b in res:
    for q in b[2]:
        if q.lstrip().upper().startswith("SELECT"):
            k = re.sub(r"\d+", "N", re.sub(r"'[^']*'", "S", q))[:220]; seen.setdefault(k, (q, lab))
bad = collections.OrderedDict()
for k, (q, lab) in seen.items():
    try: plan = [r["detail"] for r in db.q("EXPLAIN QUERY PLAN " + q)]
    except Exception: continue
    scans = [p for p in plan if p.startswith("SCAN") and "USING" not in p and "COVERING" not in p]
    if scans:
        t = time.perf_counter(); db.q(q); ms = (time.perf_counter() - t) * 1000
        bad[k] = (ms, scans, lab, q)
print("\nFULL TABLE SCANS (slowest first):")
for k, (ms, scans, lab, q) in sorted(bad.items(), key=lambda x: -x[1][0])[:14]:
    print(f"  {ms:6.1f} ms  [{lab}]  {scans[0]}\n           {q[:150]}")
# repeated queries (N+1 smell)
print("\nN+1 SUSPECTS (same query shape repeated):")
for lab, path, b in res:
    cnt = collections.Counter(re.sub(r"\d+", "N", re.sub(r"'[^']*'", "S", q))[:90] for q in b[2])
    top = cnt.most_common(1)[0] if cnt else ("", 0)
    if top[1] >= 15: print(f"  {lab}: {top[1]}x  {top[0]}")
