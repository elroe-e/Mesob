from prof import *
import io as _io
print("\n--- customer screens ---")
for lab, path, d in (("shop list", "/api/shops", {}), ("shop list+search", "/api/shops", {"q": "a"}), ("shop page (40 items)", f"/api/shop/{shops[0]}", {}), ("order detail", "/api/order/" + str(db.val("SELECT id FROM orders WHERE customer_id=5001 AND status='delivered' LIMIT 1")), {})):
    l, b = measure(lab, path, 5001, d); print(f"{lab:24}{b[0]:8.0f} ms {b[1]:4d} queries {b[3] / 1024:6.1f} KB  HTTP {b[4]}")
print("\n--- photo serving ---")
import os as _o
from bot import config
db.insert("settings", key="x", value="1") if False else None
fid = "A" * 40; p = _o.path.join(config.PHOTO_DIR if hasattr(config, "PHOTO_DIR") else "/tmp", __import__("hashlib").sha1(fid.encode()).hexdigest() + ".img")
open(p, "wb").write(b"\xff\xd8\xff" + b"0" * 180_000)
r = client().get("/api/photo/" + fid); print("photo", r.status_code, len(r.data) // 1024, "KB", {k: v for k, v in r.headers if k in ("Cache-Control", "ETag", "Content-Type")})
r2 = client().get("/api/photo/" + fid, headers={"If-None-Match": r.headers.get("ETag", "")}); print("revalidate ->", r2.status_code)
