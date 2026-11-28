"""Dev server with demo data + generated photos, used to screenshot the Mini App headlessly."""
import os, sys, tempfile, json, hmac, hashlib, io, zlib
from urllib.parse import urlencode
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/s.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", ADMIN_IDS="1", BOT_TOKEN="123:SHOTS", BASE_URL="https://x.example", BOT_USERNAME="DemoBot")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import db, runtime, config
from bot.tg import FakeTg
from bot.util import now
from PIL import Image, ImageDraw

class PhotoTg(FakeTg):
    def get_file(self, file_id): return {"file_path": file_id}
    def download_file(self, path):
        h = int(hashlib.md5(path.encode()).hexdigest()[:6], 16)
        img = Image.new("RGB", (400, 300), ((h >> 16) & 255 | 80, (h >> 8) & 255 | 60, h & 255 | 60))
        dr = ImageDraw.Draw(img); dr.ellipse((100, 50, 300, 250), fill=(255, 255, 255, 80), outline=(255, 255, 255), width=6)
        b = io.BytesIO(); img.save(b, "PNG"); return b.getvalue()
runtime.set_tg(PhotoTg())
db.set_setting("open_hour", 0); db.set_setting("close_hour", 24)
db.run("CREATE TRIGGER IF NOT EXISTS t_open AFTER INSERT ON shops WHEN NEW.open_time='07:00' AND NEW.close_time='20:00' "
       "BEGIN UPDATE shops SET open_time='00:00', close_time='23:59' WHERE id=NEW.id; END")
S = lambda **k: db.insert("shops", status="active", lat=8.75, lng=38.98, created_at=now(), **k)
s1 = S(name="Pizza Palace", category_id=1, description="Wood-fired pizza and pasta", logo_file_id="AgACPIZZA0000001", rating_sum=45, rating_count=10, featured=1)
s2 = S(name="Habesha Kitchen", category_id=1, description="Traditional fasting and non-fasting dishes", logo_file_id="AgACHABESHA00001", rating_sum=28, rating_count=6, min_order=150)
s3 = S(name="Sweet Cakes", category_id=2, description="Custom birthday cakes", logo_file_id="AgACCAKES0000001", deposit_enabled=1, is_open=0)
sec = db.insert("menu_sections", shop_id=s1, name="Pizza", sort=1); sec2 = db.insert("menu_sections", shop_id=s1, name="Drinks", sort=2)
def I(shop, sectionid, name, price, desc, photo, **k): return db.insert("items", shop_id=shop, section_id=sectionid, name=name, price=price, description=desc, photo_file_id=photo, created_at=now(), **k)
a = I(s1, sec, "Margherita", 250, "Tomato, mozzarella, fresh basil", "AgACMARG000000001", stock_mode="count", stock_qty=3)
b = I(s1, sec, "Pepperoni", 320, "Spicy pepperoni and cheese", "AgACPEPP000000001")
c = I(s1, sec, "Veggie Supreme", 290, "Peppers, mushrooms, olives", "AgACVEGG000000001", is_fasting=1)
db.update("items","id",b,old_price=390)
db.update("items","id",c,old_price=0)
d_ = I(s1, sec2, "Fresh Juice", 80, "Mango or avocado", "AgACJUICE00000001")
db.insert("item_variants", item_id=a, name="Medium", price_delta=0); db.insert("item_variants", item_id=a, name="Large", price_delta=90)
I(s2, 0, "Shiro Fasting Plate", 140, "Injera with shiro wot", "AgACSHIRO00000001", is_fasting=1)
I(s3, 0, "Birthday Cake", 1200, "Custom message on top", "AgACBDAY000000001", deposit_pct=50, lead_hours=24)
db.set_setting("featured_shop_id", s1)
db.insert("banners", title="Eid sale — 20% off", text="Order before Friday", emoji="🎉", shop_id=s1, active=1, created_at=now())
from bot.services import backup as _bk; _bk.make_backup()
db.set_setting("auto_pay", 1); db.set_setting("auto_pay_receivers", "Jo Tesfaye")

def init_data(uid):
    user = json.dumps({"id": uid, "first_name": "Demo", "language_code": os.environ.get("DEMO_LANG", "en")})
    pairs = {"auth_date": str(now()), "user": user}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)
open("/tmp/shots/initdata.txt", "w").write(init_data(8001)); open("/tmp/shots/init8099.txt", "w").write(init_data(8099))
# a delivered order for "popular" + a live order for the tracker
from bot.services import orders as osvc, cart
db.insert("users", id=8001, name="Demo", lang=os.environ.get("DEMO_LANG", "en"), ref_code="DEMO01", created_at=now(), last_active=now())
db.insert("users", id=8002, name="Other", lang="en", ref_code="OTH001", created_at=now(), last_active=now())
cart.add(8002, a, 0, 2); code, o = osvc.create_order(8002, {"lat": 8.755, "lng": 38.985, "phone": "0911"}); db.update("orders", "id", o["id"], status="delivered")
cart.add(8002, b, 0, 1); code, o = osvc.create_order(8002, {"lat": 8.755, "lng": 38.985, "phone": "0911"}); db.update("orders", "id", o["id"], status="delivered"); dlv = o["id"]
cart.add(8001, b, 0, 1); code, o = osvc.create_order(8001, {"lat": 8.755, "lng": 38.985, "phone": "0911", "tip": 20})
osvc.mark_paid(o["id"]); db.update("orders", "id", o["id"], status="preparing", rider_id=0, pin="4821", prep_minutes=20)
db.insert("riders", user_id=8003, name="Abebe", phone="0922334455", status="active")
db.update("orders", "id", dlv, customer_id=8001, rider_id=8003)
db.update("orders", "id", o["id"], rider_id=8003)
db.update("users", "id", 8001, wallet=60, points=250)
db.insert("favorites", user_id=8001, shop_id=s1, created_at=now()) if "created_at" in [r["name"] for r in db.q("PRAGMA table_info(favorites)")] else db.insert("favorites", user_id=8001, shop_id=s1)
cart.add(8001, d_, 0, 2); code, o2 = osvc.create_order(8001, {"lat": 8.755, "lng": 38.985, "phone": "0911"})
db.insert("chat_log", order_id=o["id"], from_id=8003, to_id=8001, text="I am near the gate, 5 minutes", created_at=now())
db.insert("chat_log", order_id=o["id"], from_id=8001, to_id=8003, text="Great, blue gate!", created_at=now())
db.update("users", "id", 8001, is_admin=1)
db.update("shops", "id", s1, owner_id=8001)
from bot.services import payments as pay
pf = db.one("SELECT photo_file_id AS f FROM items WHERE photo_file_id<>'' LIMIT 1")["f"]
db.insert("users", id=8004, name="Selam T.", lang="en", ref_code="SEL004", created_at=now(), last_active=now())
cart.add(8004, d_, 0, 1); cart.add(8004, a, 0, 1)
code, o3 = osvc.create_order(8004, {"lat": 8.755, "lng": 38.985, "phone": "0912", "note": "No onions please"})
pay.submit(db.get("orders", o3["id"]), 8004, pf, "U3", "order"); pay.approve(db.one("SELECT id FROM payments WHERE order_id=?", (o3["id"],))["id"], 1)
cart.add(8002, d_, 0, 3); code, o4 = osvc.create_order(8002, {"lat": 8.755, "lng": 38.985, "phone": "0911"})
pay.submit(db.get("orders", o4["id"]), 8002, pf, "U4", "order")
db.insert("shops", name="Habesha Bakery", category_id=1, owner_id=8002, phone="0944", status="pending", created_at=now())
db.insert("tickets", user_id=8002, order_id=0, kind="cust", text="My order arrived cold and one item was missing.", status="open", created_at=now()-600)
db.insert("tickets", user_id=8003, order_id=0, kind="rider_issue", text="Customer is not answering the phone.", status="open", created_at=now()-1500)
db.insert("riders", user_id=8004, name="Dawit K.", phone="0955", vehicle="Motorbike", status="pending", created_at=now())
db.insert("riders", user_id=8001, name="Jo (demo rider)", phone="0911000000", vehicle="Motorbike", status="active", online=1, lat=8.752, lng=38.982, loc_at=now(), delivered=12, rating_sum=57, rating_count=12)
cart.add(8002, d_, 0, 2); code, o5 = osvc.create_order(8002, {"lat": 8.757, "lng": 38.987, "phone": "0911", "landmark": "Green gate, behind Total station"})
db.update("orders", "id", o5["id"], status="picked_up", rider_id=8001, pin="4821", picked_at=now())
db.insert("chat_log", order_id=o5["id"], from_id=8002, to_id=8001, text="Please call when you arrive", created_at=now())
cart.add(8004, d_, 0, 1); code, o6 = osvc.create_order(8004, {"lat": 8.761, "lng": 38.99, "phone": "0912", "landmark": "Near Bishoftu hospital"})
db.update("orders", "id", o6["id"], status="preparing", prep_minutes=12, paid_at=now())
db.insert("dispatch_offers", order_id=o6["id"], rider_id=8001, status="offered", created_at=now())
cart.add(8001, b, 0, 1); code, o8 = osvc.create_order(8001, {"lat": 8.755, "lng": 38.985, "phone": "0911"})
db.update("orders", "id", o8["id"], status="picked_up", rider_id=8003); db.run("UPDATE riders SET lat=8.752, lng=38.982, loc_at=? WHERE user_id=8003", (now(),))
open("/tmp/shots/ids2.txt", "w").write(str(o8["id"]))
open("/tmp/shots/ids.txt", "w").write(f"{o['id']},{o2['id']},{dlv}")
A.app.run(port=int(os.environ.get("PORT", 8099)), threaded=True)
