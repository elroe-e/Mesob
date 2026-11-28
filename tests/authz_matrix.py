import re, logging
from simlib import *
import app as A
logging.disable(logging.CRITICAL)
shops, items = world(2, 3, 4); S1, S2 = shops[0], shops[1]
o1, _ = place_order(1000, S1, items[S1][:1])
db.run("UPDATE orders SET status='picked_up', rider_id=200 WHERE id=?", (o1,))
own1 = db.one("SELECT owner_id FROM shops WHERE id=?", (S1,))["owner_id"]
own2 = db.one("SELECT owner_id FROM shops WHERE id=?", (S2,))["owner_id"]
adm = db.one("SELECT id FROM users WHERE is_admin=1 AND COALESCE(admin_role,'full')='full'")["id"]
db.run("INSERT OR IGNORE INTO users(id,name,lang,created_at,is_admin,admin_role) VALUES(8800,'Sup','en',1,1,'support')")
db.run("UPDATE users SET is_admin=1, admin_role='support' WHERE id=8800")
c = A.app.test_client()
rules = [r for r in A.app.url_map.iter_rules() if r.rule.startswith("/api/")]
def fill(rule):
    return re.sub(r"<(?:\w+:)?(\w+)>", lambda m: "1" if m.group(1).endswith("id") or m.group(1) in ("oid", "sid", "iid", "uid") else "x", rule)
open_ok = re.compile(r"^/api/(web/info|web/login|photo/|bootstrap$)")
bad = []
# 1) no credentials -> must be rejected on every non-public route
for r in rules:
    if open_ok.search(r.rule): continue
    path = fill(r.rule)
    for m in sorted(r.methods & {"GET", "POST"}):
        resp = c.open(path, method=m, json={} if m == "POST" else None)
        if resp.status_code not in (401, 403, 404, 405): bad.append(("NOAUTH", m, r.rule, resp.status_code))
# 2) role fences
def code(path, uid, m="POST"):
    return raw(path, uid, json={}).status_code if m == "POST" else None
checks = []
for r in rules:
    if "POST" not in r.methods: continue
    p = fill(r.rule)
    if r.rule.startswith("/api/ad/"):
        for who, uid in (("customer", 1000), ("rider", 200), ("owner", own1)):
            checks.append((who, r.rule, code(p, uid)))
    if r.rule.startswith("/api/mg/shop/"):
        pS2 = p.replace("/shop/1/", f"/shop/{S2}/")
        checks.append(("other-shop-owner", r.rule, code(pS2.replace(f"/shop/{S2}/", f"/shop/{S1}/"), own2)))
        checks.append(("customer", r.rule, code(p, 1000)))
    if r.rule.startswith("/api/rd/"):
        checks.append(("customer", r.rule, code(p, 1000)))
        checks.append(("owner", r.rule, code(p, own1)))
for who, rule, c_ in checks:
    if c_ == 200:
        # a 200 is only OK if the handler returned a "denied" code in JSON; re-check body
        pass
leaks = []
for r in rules:
    if "POST" not in r.methods: continue
    p = fill(r.rule)
    probes = []
    if r.rule.startswith("/api/ad/"): probes = [("customer", 1000), ("rider", 200), ("owner", own1)]
    elif r.rule.startswith("/api/mg/shop/"): probes = [("customer", 1000), ("other-owner", own2)]
    elif r.rule.startswith("/api/rd/"): probes = [("customer", 1000), ("owner", own1)]
    if r.rule.startswith("/api/mg/shop/"): p = p.replace("/shop/1/", f"/shop/{S1}/")
    for who, uid in probes:
        resp = raw(p, uid, json={})
        if resp.status_code == 200:
            j = resp.get_json(silent=True) or {}
            if j.get("code") in (None, "ok") and not j.get("error"): leaks.append((who, r.rule, str(j)[:60]))
for b in bad: print("BAD", b)
for l in leaks: print("LEAK", l)
# 3) support role must not reach destructive/finance routes
sup_bad = []
for r in rules:
    if r.rule.startswith("/api/ad/") and re.search(r"delete|remove|restore|settle|payout|admin/role|maintenance|settings/save|broadcast/send|backups/restore|autopay", r.rule):
        resp = raw(fill(r.rule), 8800, json={})
        if resp.status_code == 200 and not (resp.get_json(silent=True) or {}).get("error"): sup_bad.append((r.rule, resp.status_code))
for s in sup_bad: print("SUPPORT-REACHES", s)
print("routes:", len(rules), "bad:", len(bad), "leaks:", len(leaks), "support:", len(sup_bad))
