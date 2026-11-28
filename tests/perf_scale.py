import time, random, sqlite3
from simlib import *
shops, items = world(1, 2, 3)
random.seed(1)
N_SHOPS, N_ITEMS, N_USERS, N_ORDERS = 300, 40, 6000, 60000
t0 = time.time()
with db.tx() as t:
    for i in range(N_SHOPS):
        t.execute("INSERT INTO shops(name,category_id,owner_id,phone,lat,lng,status,created_at,open_time,close_time,rating_sum,rating_count) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (f"Shop {i}", 1 + i % 4, 7000 + i, "0911", 8.75 + random.random() / 20, 38.98 + random.random() / 20, "active", 1, "00:00", "23:59", 40, 9))
    sids = [r["id"] for r in t.execute("SELECT id FROM shops").fetchall()]
    for s in sids:
        for j in range(N_ITEMS):
            t.execute("INSERT INTO items(shop_id,name,price,is_available,created_at) VALUES(?,?,?,?,?)", (s, f"Item {j}", 50 + j, 1, 1))
    for i in range(N_SHOPS):
        t.execute("INSERT OR IGNORE INTO users(id,name,lang,created_at) VALUES(?,?,?,?)", (7000 + i, f"O{i}", "en", 1))
    for u in range(N_USERS):
        t.execute("INSERT OR IGNORE INTO users(id,name,lang,created_at) VALUES(?,?,?,?)", (20000 + u, f"C{u}", "en", 1))
    base = now() - 86400 * 90
    for o in range(N_ORDERS):
        s = random.choice(sids); u = 20000 + random.randrange(N_USERS)
        t.execute("INSERT INTO orders(code,customer_id,shop_id,status,subtotal,delivery_fee,total,lat,lng,created_at,delivered_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (f"X{o}", u, s, "delivered", 300, 40, 340, 8.76, 38.99, base + o * 120, base + o * 120 + 1800))
print("seed s:", round(time.time() - t0, 1))
OWN = db.one("SELECT owner_id FROM shops WHERE id=?", (sids[5],))["owner_id"]
adm = db.one("SELECT id FROM users WHERE is_admin=1")["id"]
C = 20010
def T(label, path, uid, body=None, n=3):
    best = 9
    for _ in range(n):
        s = time.time(); r = raw(path, uid, json=body or {}); best = min(best, time.time() - s)
    flag = "  <-- SLOW" if best > 0.08 else ""
    print(f"{label:34s} {best * 1000:7.1f} ms  {r.status_code}{flag}")
T("bootstrap", "/api/bootstrap", C)
T("shops list", "/api/shops", C)
T("shops search", "/api/shops", C, {"q": "Shop 1"})
T("shop page", f"/api/shop/{sids[5]}", C)
T("my orders", "/api/orders", C)
T("admin control", "/api/ad/control", adm)
T("admin orders", "/api/ad/orders", adm, {})
T("admin shops", "/api/ad/shops", adm)
T("admin users", "/api/ad/users", adm, {"q": ""})
T("admin search", "/api/ad/search", adm, {"q": "Shop 12"})
T("admin dashboard", "/api/ad/dashboard", adm, {"days": 30})
T("admin profit", "/api/ad/profit", adm, {"days": 30})
T("admin riders", "/api/ad/riders", adm)
T("admin scorecards", "/api/ad/scorecards", adm)
T("admin statement", "/api/ad/statement", adm, {})
T("admin payouts", "/api/ad/payouts", adm)
T("admin audit", "/api/ad/audit", adm, {})
T("mg menu", f"/api/mg/shop/{sids[5]}/menu", OWN)
T("mg insights", f"/api/mg/shop/{sids[5]}/insights", OWN, {"days": 30})
T("mg report", f"/api/mg/shop/{sids[5]}/report", OWN, {"days": 30})
T("mg reviews", f"/api/mg/shop/{sids[5]}/reviews", OWN)
from bot import tasks
import cProfile, pstats
s = time.time(); tasks.tick(); print(f"{'tasks.tick':34s} {(time.time() - s) * 1000:7.1f} ms")
s = time.time(); tasks.tick(); print(f"{'tasks.tick (2nd)':34s} {(time.time() - s) * 1000:7.1f} ms")
pr = cProfile.Profile(); pr.enable(); tasks.tick(); pr.disable()
pstats.Stats(pr).sort_stats("cumtime").print_stats(8)
