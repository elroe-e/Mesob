from simlib import *
import os, sqlite3, shutil
from bot import config
from bot.services import broadcasts as bcs
shops, items = world(2, 3, 8)
S = shops[0]
A_ = lambda p, d=None: call(p, ADMIN, d or {})
# ---------------- banners
ok("banner needs title", A_("/api/ad/banner/save", {"title": ""})["code"] == "bad")
ok("banner rejects http/js links", A_("/api/ad/banner/save", {"title": "x", "url": "javascript:alert(1)"})["field"] == "link" and A_("/api/ad/banner/save", {"title": "x", "url": "http://a.b"})["field"] == "link")
ok("banner bad shop", A_("/api/ad/banner/save", {"title": "x", "shop_id": 99999})["field"] == "shop")
b = A_("/api/ad/banner/save", {"title": "Eid sale <b>", "text": "20% off", "shop_id": S, "days": 3})["id"]
bo = call("/api/bootstrap", 1000)["banners"]; ok("banner shown to customers", len(bo) == 1 and bo[0]["shop_id"] == S and bo[0]["title"] == "Eid sale <b>", str(bo))
A_(f"/api/ad/banner/{b}/toggle"); ok("toggle off hides", call("/api/bootstrap", 1000)["banners"] == [])
A_(f"/api/ad/banner/{b}/toggle"); db.run("UPDATE banners SET ends_at=? WHERE id=?", (now() - 5, b)); ok("expired hides", call("/api/bootstrap", 1000)["banners"] == [])
db.run("UPDATE banners SET ends_at=0 WHERE id=?", (b,)); db.run("UPDATE shops SET status='suspended' WHERE id=?", (S,)); ok("suspended shop banner hidden", call("/api/bootstrap", 1000)["banners"] == [])
db.run("UPDATE shops SET status='active' WHERE id=?", (S,))
ok("banner list for admin", A_("/api/ad/banners")["banners"][0]["state"] == "live")
A_(f"/api/ad/banner/{b}/delete"); ok("deleted", not A_("/api/ad/banners")["banners"])
ok("banner admin-only", raw("/api/ad/banner/save", 1000, json={"title": "x"}).status_code == 403)
# ---------------- fraud
for c in (1000, 1001, 1002): place_order(c, S, items[S][:1])
n = A_("/api/ad/flags/scan")["new"]; ok("shared phone flagged", n >= 3 and db.val("SELECT COUNT(*) FROM flags WHERE kind='shared_phone'") >= 3, str(n))
ok("scan is deduplicated", A_("/api/ad/flags/scan")["new"] == 0)
db.run("UPDATE orders SET refunded=10 WHERE customer_id=1000")
db.run("INSERT INTO orders(code,customer_id,shop_id,status,created_at,refunded,phone) VALUES('X1',1000,?, 'cancelled',?,5,'1'),('X2',1000,?, 'cancelled',?,5,'2')", (S, now(), S, now()))
ok("refund abuse flagged", A_("/api/ad/flags/scan")["new"] >= 1 and db.val("SELECT COUNT(*) FROM flags WHERE kind='refund_abuse' AND user_id=1000") == 1)
# ---------------- broadcast segments & scheduling
info = A_("/api/ad/broadcast/info"); keys = [a["key"] for a in info["audiences"]]
ok("new audiences present", {"inactive", "top", "never"} <= set(keys) and any(s["key"] == f"shop:{S}" for s in info["shops"]), str(keys))
call("/api/bootstrap", 1050)  # joins, never orders
db.run("UPDATE users SET created_at=? WHERE id=1050", (now() - 3 * 86400,))
ok("never-ordered audience", 1050 in bcs.audience_ids("never", 1))
db.run("UPDATE orders SET status='delivered', delivered_at=?, total=500 WHERE customer_id=1001", (now() - 3600,))
ok("top audience", 1001 in bcs.audience_ids("top", 1))
db.run("UPDATE orders SET created_at=? WHERE customer_id=1001", (now() - 40 * 86400,))
ok("inactive audience", 1001 in bcs.audience_ids("inactive", 1) and 1000 not in bcs.audience_ids("inactive", 1))
ok("shop audience", set(bcs.audience_ids(f"shop:{S}", 1)) >= {1000, 1001, 1002})
ok("bad shop audience refused", A_("/api/ad/broadcast/send", {"audience": "shop:99999", "text": "x"})["code"] == "bad")
ok("schedule needs real audience", A_("/api/ad/broadcast/send", {"audience": "me", "text": "x", "in_minutes": 5})["code"] == "bad")
ok("schedule bounds", A_("/api/ad/broadcast/send", {"audience": "top", "text": "x", "in_minutes": 10 ** 6})["code"] == "bad")
r = A_("/api/ad/broadcast/send", {"audience": f"shop:{S}", "text": "Hello <i>shop fans</i>", "in_minutes": 30}); ok("scheduled", r["code"] == "ok" and r["scheduled"])
bid = r["id"]; before = len(tg.calls)
from bot import tasks
tasks.tick(); ok("not sent early", db.get("broadcasts", bid)["status"] == "scheduled" and not any("shop fans" in str(c.get("text", "")) for c in tg.calls))
db.run("UPDATE broadcasts SET scheduled_for=? WHERE id=?", (now() - 1, bid))
tasks.tick(); b_ = db.get("broadcasts", bid); ok("sent when due", b_["status"] == "done" and b_["total"] >= 3 and b_["ok"] >= 3, str(dict(b_)))
n1 = sum("shop fans" in str(c.get("text", "")) for c in tg.calls); tasks.tick(); ok("sent exactly once", n1 >= 3 and sum("shop fans" in str(c.get("text", "")) for c in tg.calls) == n1)
ok("html escaped in broadcast", all("<i>" not in str(c.get("text", "")) for c in tg.calls if "shop fans" in str(c.get("text", ""))))
r2 = A_("/api/ad/broadcast/send", {"audience": "top", "text": "later", "in_minutes": 60})
ok("cancel scheduled", A_(f"/api/ad/broadcast/{r2['id']}/cancel")["code"] == "ok" and A_(f"/api/ad/broadcast/{r2['id']}/cancel")["code"] == "handled")
db.run("UPDATE broadcasts SET scheduled_for=? WHERE id=?", (now() - 1, r2["id"])); tasks.tick(); ok("cancelled never sends", db.get("broadcasts", r2["id"])["status"] == "cancelled")
ok("history shows names", any("Customers of" in h["audience"] for h in A_("/api/ad/broadcast/info")["history"]))
# ---------------- roles
call("/api/bootstrap", 1010)
A_("/api/ad/admin/add", {"id": 1010}); ok("new admin is full by default", [a for a in A_("/api/ad/admins")["admins"] if a["id"] == 1010][0]["role"] == "full")
ok("root cannot be demoted", A_("/api/ad/admin/role", {"id": 1, "role": "support"})["code"] == "bad")
ok("cannot change own role", call("/api/ad/admin/role", 1010, {"id": 1010, "role": "support"}).get("code") == "bad")
ok("set support", A_("/api/ad/admin/role", {"id": 1010, "role": "support"})["code"] == "ok")
ok("bad role refused", A_("/api/ad/admin/role", {"id": 1010, "role": "god"})["code"] == "bad")
SUP = 1010
for path in ("/api/ad/dashboard", "/api/ad/control", "/api/ad/orders", "/api/ad/payments", "/api/ad/tickets", "/api/ad/search", "/api/ad/audit", "/api/ad/scorecards", "/api/ad/flags", "/api/ad/banners", "/api/ad/shops", "/api/ad/riders"):
    st = raw(path, SUP, json={}).status_code; ok(f"support CAN {path}", st == 200, str(st))
for path in ("/api/ad/settle", "/api/ad/settle/pay", "/api/ad/settings", "/api/ad/autopay", "/api/ad/profit", "/api/ad/promos", "/api/ad/promo/new", "/api/ad/admins", "/api/ad/admin/add",
             "/api/ad/admin/role", "/api/ad/invite", "/api/ad/data/users", "/api/ad/backups", "/api/ad/backups/restore", "/api/ad/maintenance", "/api/ad/user/1000/wallet", "/api/ad/ticket/1/refund", "/api/ad/msgs", "/api/ad/shop/1/commission"):
    st = raw(path, SUP, json={}).status_code; ok(f"support BLOCKED {path}", st == 403, str(st))
oid = db.val("SELECT id FROM orders WHERE customer_id=1002 LIMIT 1")
ok("support blocked from force refund", raw(f"/api/ad/order/{oid}/force", SUP, json={"act": "refund", "amount": 5, "reason": "because"}).status_code == 403)
ok("support can force-note", call(f"/api/ad/order/{oid}/force", SUP, {"act": "note", "reason": "called customer"})["code"] == "ok")
ok("support can approve payments", raw("/api/ad/payment/999/approve", SUP, json={}).status_code != 403)
A_("/api/ad/admin/role", {"id": 1010, "role": "full"}); ok("restored to full", raw("/api/ad/settings", SUP, json={}).status_code == 200)
# ---------------- backup + restore
from bot.services import backup
call("/api/ad/backups/now", ADMIN, {}); fl = A_("/api/ad/backups")["files"]; ok("backup listed", fl and fl[0]["name"].startswith("deliverybot-"), str(fl))
name = fl[0]["name"]
shops_before = db.val("SELECT COUNT(*) FROM shops"); users_before = db.val("SELECT COUNT(*) FROM users")
db.insert("shops", name="Temp shop", status="active", created_at=now()); call("/api/bootstrap", 1999)
ok("changes made after backup", db.val("SELECT COUNT(*) FROM shops") == shops_before + 1)
ok("restore needs confirm", A_("/api/ad/backups/restore", {"name": name})["code"] == "confirm")
ok("restore bad name", A_("/api/ad/backups/restore", {"name": "../../etc/passwd", "confirm": "RESTORE"})["code"] == "bad")
ok("restore missing file", A_("/api/ad/backups/restore", {"name": "deliverybot-20200101-0000.sqlite3", "confirm": "RESTORE"})["code"] == "gone")
open(os.path.join(config.BACKUP_DIR, "deliverybot-20200101-0001.sqlite3"), "w").write("not a database")
ok("corrupt file refused", A_("/api/ad/backups/restore", {"name": "deliverybot-20200101-0001.sqlite3", "confirm": "RESTORE"})["code"] in ("unreadable", "corrupt", "not_ours"))
c = sqlite3.connect(os.path.join(config.BACKUP_DIR, "deliverybot-20200101-0002.sqlite3")); c.execute("create table x(a)"); c.commit(); c.close()
ok("foreign database refused", A_("/api/ad/backups/restore", {"name": "deliverybot-20200101-0002.sqlite3", "confirm": "RESTORE"})["code"] == "not_ours")
ok("data intact after refusals", db.val("SELECT COUNT(*) FROM shops") == shops_before + 1)
r = A_("/api/ad/backups/restore", {"name": name, "confirm": "restore"}); ok("restore ok", r["code"] == "ok", str(r))
ok("data rolled back", db.val("SELECT COUNT(*) FROM shops") == shops_before and db.val("SELECT COUNT(*) FROM users") == users_before)
ok("safety copy exists", os.path.exists(os.path.join(config.BACKUP_DIR, r["safety"])) and any(f["safety"] for f in A_("/api/ad/backups")["files"]))
ok("integrity after restore", db.val("PRAGMA integrity_check") == "ok")
ok("app works after restore", A_("/api/ad/dashboard").get("today") is not None and place_order(1003, S, items[S][:1])[0] is not None)
ok("restore audited", any(x["action"] == "restore_backup" for x in A_("/api/ad/audit")["rows"]))
ok("no server errors", not server_errors, str(server_errors[:2]))
finish("OPS")
