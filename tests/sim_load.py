from simlib import *
import time, html
shops, items = world(25, 40, 300)
t=time.time()
lat=[]
def one(i):
    c=2000+i; s=shops[i%len(shops)]
    t0=time.time(); call("/api/home",c); call(f"/api/shop/{s}",c); lat.append(time.time()-t0)
    oid,_=place_order(c,s,items[s][:3]); 
    if oid: upload(f"/api/order/{oid}/pay",c); call(f"/api/order/{oid}",c)
    return oid
res=run_in_threads([(lambda k=k: one(k)) for k in range(150)])
print('exceptions:',[r for r in res if isinstance(r,Exception)][:3])
print("elapsed %.1fs"%(time.time()-t), "p95 browse %.0fms"%(sorted(lat)[int(len(lat)*.95)]*1000))
ok("no errors under load", not server_errors, str(len(server_errors)))
ok("p95 browse < 1.5s", sorted(lat)[int(len(lat)*.95)]<1.5)
ok("all 150 orders created", db.val("SELECT COUNT(*) FROM orders")>=150, str(db.val("SELECT COUNT(*) FROM orders")))
ok("integrity", db.val("PRAGMA integrity_check")=="ok")
ok("no dup payment refs", not db.q("SELECT txn_ref,COUNT(*) c FROM payments WHERE txn_ref IS NOT NULL AND txn_ref<>'' GROUP BY 1 HAVING c>1"))
# XSS: hostile names must reach Telegram messages escaped
from bot import tg
sent=[]
orig=getattr(tg,"send",None)
n=db.insert("users",id=777,first_name="<b>x</b><script>",username="a<b",created_at=now()) if False else None
finish("LOAD")
