import re, logging, sys
exec(open('fuzz_api.py').read().split("bad = []; n = 0")[0])
logging.disable(logging.CRITICAL)
rules = [r for r in A.app.url_map.iter_rules() if "POST" in r.methods and r.rule.startswith("/api/")]
skip = re.compile(r"/api/(web/login|admin/restore|ad/restore|ad/data/restore|ad/(shop|rider)/.+/(delete|remove))")
seen = {}
for r in rules:
    if skip.search(r.rule): continue
    path = re.sub(r"<(?:int:)?(\w+)>", lambda m: "1" if "id" in m.group(1) or m.group(1) in ("oid","sid","iid","uid","tid","pid") else "x", r.rule)
    for role, uid in users.items():
        for p in payloads:
            resp = raw(path, uid, json=p) if not isinstance(p, str) else raw(path, uid, data=p, content_type="application/json")
            if resp.status_code >= 500:
                seen.setdefault((path, (resp.get_json() or {}).get("detail", "")[:110]), 0)
for k in sorted(seen): print(k)
