from simlib import *
shops, items = world()
# ---- A. 40 full lifecycles through the real endpoints
done = []
rng = random.Random(7)
for n in range(40):
    cust = 1000 + n % 30; sid = shops[n % 3]
    oid, r = place_order(cust, sid, rng.sample(items[sid], rng.randint(1, 3)), qty=rng.randint(1, 3))
    ok(f"place #{n}", oid is not None, str(r)[:150])
    if not oid: continue
    ok("shop quote has fee", r["order"]["total"] > r["order"]["subtotal"])
    j = upload(f"/api/order/{oid}/pay", cust)
    ok(f"pay #{n}", j.get("code") == "ok", str(j)[:150])
    pid = db.one("SELECT id FROM payments WHERE order_id=?", (oid,))["id"]
    ok("admin approve", call(f"/api/ad/payment/{pid}/approve", ADMIN).get("code") in ("ok",), "")
    o = db.get("orders", oid); ok("awaiting_shop", o["status"] == "awaiting_shop", o["status"])
    ok("shop accept", call(f"/api/mg/order/{oid}/act", 100 + n % 3, {"action": "accept", "minutes": 15}).get("code") == "ok")
    o = db.get("orders", oid); ok("preparing", o["status"] == "preparing", o["status"])
    ok("shop ready", call(f"/api/mg/order/{oid}/act", 100 + n % 3, {"action": "ready"}).get("code") == "ok")
    o = db.get("orders", oid); ok("ready", o["status"] in ("ready", "awaiting_rider", "dispatching"), o["status"])
    offer = db.one("SELECT * FROM dispatch_offers WHERE order_id=? AND status='offered'", (oid,))
    ok("offer exists", offer is not None, o["status"])
    if not offer: continue
    rid = offer["rider_id"]
    ok("rider accept", call(f"/api/rd/offer/{oid}/accept", rid).get("code") == "ok")
    ok("pickup", call(f"/api/rd/order/{oid}/pickup", rid).get("code") == "ok")
    o = db.get("orders", oid)
    bad = call(f"/api/rd/order/{oid}/deliver", rid, {"pin": "0000" if o["pin"] != "0000" else "1111"})
    ok("wrong pin refused", bad.get("code") == "wrong_pin", str(bad))
    ok("deliver w/ pin", call(f"/api/rd/order/{oid}/deliver", rid, {"pin": o["pin"]}).get("code") == "ok")
    o = db.get("orders", oid); ok("delivered", o["status"] == "delivered", o["status"])
    ok("rate", call(f"/api/order/{oid}/rate", cust, {"shop": rng.randint(1, 5), "rider": rng.randint(1, 5), "comment": "ok"}).get("ok") is True)
    done.append(oid)
print("lifecycles done:", len(done))
# ---- money integrity
for oid in done:
    o = db.get("orders", oid)
    s = db.val("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE order_id=?", (oid,), default=0)
    ok(f"ledger sums to total (#{o['code']})", s == o["total"], f"ledger {s} vs total {o['total']} (sub {o['subtotal']} fee {o['delivery_fee']} tip {o['tip']} disc {o['discount']})")
    ok("one delivery booking", db.val("SELECT COUNT(*) FROM ledger WHERE order_id=? AND kind='commission'", (oid,), default=0) <= 1)
ok("settle everything", True)
for u in db.q("SELECT party, party_id FROM ledger WHERE settled=0 AND party IN ('shop','rider') GROUP BY party, party_id"):
    before = sum(r["amount"] for r in db.q("SELECT amount FROM ledger WHERE party=? AND party_id=? AND settled=0", (u["party"], u["party_id"])))
    paid = call("/api/ad/settle/pay", ADMIN, {"party": u["party"], "id": u["party_id"]})
    ok("settle ok", paid.get("code") in ("ok", None), str(paid)[:100])
ok("nothing left unsettled", db.val("SELECT COUNT(*) FROM ledger WHERE settled=0 AND party IN ('shop','rider')", default=0) == 0)
# ratings aggregates
for sid in shops:
    row = db.get("shops", sid)
    cnt = db.val("SELECT COUNT(*) FROM ratings WHERE kind='shop' AND target_id=?", (sid,), default=0)
    ok("shop rating_count matches", row["rating_count"] == cnt, f"{row['rating_count']} vs {cnt}")
finish("LIFECYCLE")
