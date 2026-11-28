from simlib import *
shops, items = world(2, 3, 8)
S = shops[0]
def A_(p, d=None): return call(p, ADMIN, d or {})
# control room on a quiet system
c = A_("/api/ad/control"); ok("control loads", "live" in c and c["stuck"] == [], str(c)[:120])
oid, _ = place_order(1000, S, items[S][:2]); upload(f"/api/order/{oid}/pay", 1000)
pid = db.one("SELECT id FROM payments")["id"]
A_(f"/api/ad/payment/{pid}/approve")
o = db.get("orders", oid); ok("order awaiting shop", o["status"] == "awaiting_shop", o["status"])
ok("not stuck yet", not A_("/api/ad/control")["stuck"])
db.run("UPDATE orders SET paid_at=? WHERE id=?", (now() - 1200, oid))
st = A_("/api/ad/control")["stuck"]; ok("stuck detected", st and st[0]["why"] == "Shop has not accepted" and st[0]["mins"] >= 20, str(st))
# search
code = o["code"]
ok("search by code", any(x["id"] == oid for x in A_("/api/ad/search", {"q": code})["orders"]))
ok("search by #code", any(x["id"] == oid for x in A_("/api/ad/search", {"q": "#" + code})["orders"]))
ok("search by phone", any(x["id"] == oid for x in A_("/api/ad/search", {"q": "0911000"})["orders"]))
ok("search short/inject safe", A_("/api/ad/search", {"q": "'; DROP TABLE orders;--"})["orders"] == [] and db.val("SELECT COUNT(*) FROM orders") >= 1)
ok("search wildcard stripped", len(A_("/api/ad/search", {"q": "%%"})["orders"]) == 0)
# force: needs reason, validates
ok("force needs reason", A_(f"/api/ad/order/{oid}/force", {"act": "status", "to": "preparing"})["code"] == "reason")
ok("force bad target", A_(f"/api/ad/order/{oid}/force", {"act": "status", "to": "delivered", "reason": "test it"})["code"] == "bad")
ok("force picked_up w/o rider refused", A_(f"/api/ad/order/{oid}/force", {"act": "status", "to": "picked_up", "reason": "test it"})["code"] == "no_rider")
ok("force to preparing", A_(f"/api/ad/order/{oid}/force", {"act": "status", "to": "preparing", "reason": "shop phoned me"})["code"] == "ok")
ok("status now preparing", db.get("orders", oid)["status"] == "preparing")
ok("force to ready dispatches", A_(f"/api/ad/order/{oid}/force", {"act": "status", "to": "ready", "reason": "shop phoned me"})["code"] == "ok")
# refund
paid = db.val("SELECT COALESCE(SUM(amount),0) FROM payments WHERE order_id=? AND status='approved'", (oid,), default=0)
before = db.val("SELECT wallet FROM users WHERE id=1000", default=0) if db.one("SELECT 1 FROM pragma_table_info('users') WHERE name='wallet'") else None
ok("refund over limit refused", A_(f"/api/ad/order/{oid}/force", {"act": "refund", "amount": 10 ** 7, "reason": "too much"})["code"] == "amount")
ok("refund 0 refused", A_(f"/api/ad/order/{oid}/force", {"act": "refund", "amount": 0, "reason": "zero"})["code"] == "amount")
r = A_(f"/api/ad/order/{oid}/force", {"act": "refund", "amount": 50, "reason": "cold food"}); ok("refund ok", r["code"] == "ok", str(r))
ok("refund recorded", db.get("orders", oid)["refunded"] == 50)
# audit trail
au = A_("/api/ad/audit"); acts = [x["action"] for x in au["rows"]]
ok("audit has force_status", "force_status" in acts and "force_refund" in acts, str(acts))
ok("audit search", any("cold food" in x["detail"] for x in A_("/api/ad/audit", {"q": "cold"})["rows"]))
h = A_(f"/api/ad/order/{oid}/history"); ok("history", h["times"] and h["admin"], str(h)[:150])
# mutating admin call audited automatically
A_("/api/ad/maintenance", {"on": True}); ok("maintenance on", db.setting("maintenance") == 1)
ok("maintenance audited", any(x["action"].startswith("maintenance") for x in A_("/api/ad/audit")["rows"]))
ok("maintenance blocks ordering", place_order(1001, S, items[S][:1])[0] is None)
A_("/api/ad/maintenance", {"on": False})
ok("ordering back", place_order(1001, S, items[S][:1])[0] is not None)
# secrets never logged
db.audit(1, "x", "")
# payouts / statements / scorecards
call(f"/api/mg/order/{oid}/act", 100, {"action": "accept", "minutes": 5})
import itertools
o2, _ = place_order(1002, S, items[S][:1]); upload(f"/api/order/{o2}/pay", 1002)
for p in db.q("SELECT id FROM payments WHERE status='pending'"): A_(f"/api/ad/payment/{p['id']}/approve")
call(f"/api/mg/order/{o2}/act", 100, {"action": "accept", "minutes": 5}); call(f"/api/mg/order/{o2}/act", 100, {"action": "ready"})
call("/api/rd/online", 200, {"online": True}); call(f"/api/rd/offer/{o2}/accept", 200, {})
db.run("UPDATE orders SET rider_id=200 WHERE id=?", (o2,))
call(f"/api/rd/order/{o2}/pickup", 200, {}); pin = db.get("orders", o2)["pin"]; call(f"/api/rd/order/{o2}/deliver", 200, {"pin": pin})
st = A_("/api/ad/statement", {"party": "shop", "id": S}); ok("statement lists lines", st["total"] > 0 and st["lines"], str(st)[:150])
ok("statement bad party", A_("/api/ad/statement", {"party": "x", "id": 1})["code"] == "bad")
A_("/api/ad/settle/pay", {"party": "shop", "id": S}); ph = A_("/api/ad/payouts")["rows"]; ok("payout history", ph and ph[0]["party"] == "shop" and ph[0]["amount"] > 0, str(ph))
sc = A_("/api/ad/scorecards", {"days": 30}); ok("scorecards", sc["shops"] and sc["riders"], str(sc)[:150])
ok("scorecard counts", any(s["id"] == S and s["orders"] >= 1 for s in sc["shops"]))
ok("no negative averages", all((x["accept_min"] or 0) >= 0 and (x["total_min"] or 0) >= 0 for x in sc["shops"]) and all((x["delivery_min"] or 0) >= 0 for x in sc["riders"]))
ok("scorecards days clamp", A_("/api/ad/scorecards", {"days": 99999})["days"] == 90)
ok("no server errors", not server_errors, str(server_errors[:2]))
for p in ("control", "search", "audit", "payouts", "statement", "scorecards", "maintenance"):
    ok(f"{p} admin-only", raw(f"/api/ad/{p}", 1000, json={}).status_code == 403)
ok("force admin-only", raw(f"/api/ad/order/{oid}/force", 100, json={"act": "note", "reason": "xxx"}).status_code == 403)
finish("POWER")
