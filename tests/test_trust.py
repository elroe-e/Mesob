import time
from simlib import *
import bot.core as core
shops, items = world(1, 1, 4); S = shops[0]; OWN = 100
C = A.app.test_client()
# ---- legal pages
for u, w in (("/terms", "Terms of use"), ("/privacy", "Privacy policy")):
    r = C.get(u); ok(f"{u} public", r.status_code == 200 and w in r.data.decode() and "Last updated" in r.data.decode())
ok("legal pages linked + in sitemap", b"/terms" in C.get("/shops").data and b"/privacy" in C.get("/shops").data and b"/terms" in C.get("/sitemap.xml").data)
ok("no personal data on legal pages", b"@" not in C.get("/privacy").data.replace(b"@media", b"").replace(b"wght@", b""))
# ---- error alerts
core._last_err.clear(); core._err_times.clear()
sent0 = len(tg.sent(ADMIN))
try: raise ValueError("boom <b>x</b>")
except ValueError as e: core.report_error("unit", e)
ok("admin alerted, escaped", any("boom &lt;b&gt;" in str(c.get("text", "")) for c in tg.sent(ADMIN)[sent0:]))
n = len(tg.sent(ADMIN))
try: raise ValueError("again")
except ValueError as e: core.report_error("unit", e)
ok("same error not repeated within 10 min", len(tg.sent(ADMIN)) == n)
ok("every error is still recorded", db.val("SELECT COUNT(*) FROM audit_log WHERE action='error'") == 2)
core._last_err.clear(); core._err_times.clear()
for i in range(12):
    try: raise KeyError(i)
    except KeyError as e: core.report_error(f"spam{i}", e)
alerts = [c for c in tg.sent(ADMIN)[n:] if "Error" in str(c.get("text", ""))]
ok("hourly cap on alerts", len(alerts) == core.ERR_PER_HOUR and "held back" in str(alerts[-1].get("text")), str(len(alerts)))
ok("all 12 recorded", db.val("SELECT COUNT(*) FROM audit_log WHERE action='error'") == 14)
ctl = call("/api/ad/control", ADMIN); ok("overview shows error count", ctl["errors"] == 14)
db.run("UPDATE audit_log SET created_at=created_at-200000 WHERE action='error'"); ok("old errors age out", call("/api/ad/control", ADMIN)["errors"] == 0)
core._last_err.clear(); core._err_times.clear()
import bot.miniapp as M
orig = M.api_shops
# a crashing API call is reported with its route, and the client still gets JSON
def boom(): raise RuntimeError("db exploded")
A.app.view_functions["miniapp.api_cart"] = lambda: boom()
r = raw("/api/cart", 1000, json={}); ok("API 500 is JSON", r.status_code == 500 and r.get_json()["error"] == "server"); server_errors.clear()  # deliberate crash
ok("API 500 alerts admin with route", any("/api/cart" in str(c.get("text", "")) for c in tg.sent(ADMIN)))
ok("API error recorded", db.val("SELECT COUNT(*) FROM audit_log WHERE action='error' AND detail LIKE '%/api/cart%'") == 1)
import bot.tasks as T
core._last_err.clear()
def bad_task(): raise RuntimeError("cron broke")
bad_task.__name__ = "unpaid_timeout"; T.unpaid_timeout = bad_task
T._lock.release() if T._lock.locked() else None
T.tick(); ok("cron failure alerts admin", any("cron unpaid_timeout" in str(c.get("text", "")) for c in tg.sent(ADMIN)))
# ---- shop insights
for k in range(5):
    o, _ = place_order(1000 + k % 2, S, items[S][:2]); db.run("UPDATE orders SET status='delivered', delivered_at=?, commission_amt=10 WHERE id=?", (now() - k * 3600, o))
r = call(f"/api/mg/shop/{S}/insights", OWN, {"days": 7}); ok("insights ok", r["orders"] == 5 and r["sales"] > 0 and r["net"] == r["sales"] - 50 and r["avg"] == r["sales"] // 5, str(r))
ok("top sellers", len(r["top"]) >= 1 and r["top"][0]["qty"] >= 5 and sum(r["hours"]) == 5 and r["peak"] is not None)
ok("repeat customers", r["customers"] == 2 and r["repeat"] == 2)
ok("30 days param", call(f"/api/mg/shop/{S}/insights", OWN, {"days": 30})["days"] == 30 and call(f"/api/mg/shop/{S}/insights", OWN, {"days": 999})["days"] == 7)
ok("admin allowed", call(f"/api/mg/shop/{S}/insights", ADMIN, {})["orders"] == 5)
ok("customer refused", raw(f"/api/mg/shop/{S}/insights", 1000, json={}).status_code == 403)
db.run("INSERT OR IGNORE INTO shop_staff(shop_id,user_id) VALUES(?,?)", (S, 1002)); ok("staff (not owner) refused money report", raw(f"/api/mg/shop/{S}/insights", 1002, json={}).status_code == 403)
db.run("UPDATE orders SET delivered_at=delivered_at-4000000 WHERE shop_id=?", (S,)); ok("old orders excluded", call(f"/api/mg/shop/{S}/insights", OWN, {"days": 30})["orders"] == 0 and call(f"/api/mg/shop/{S}/insights", OWN, {"days": 30})["peak"] is None)
finish("test_trust")
