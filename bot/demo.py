"""Demo shops for trials. Runs only when DEMO_DATA=1 and the database has no shops.

The admins in ADMIN_IDS own every demo shop and are set up as a rider, so one
person can place an order, accept it as the shop and deliver it as the rider.
Never turn this on for a real launch.
"""
import logging

from . import config, db
from .util import now

log = logging.getLogger("demo")

# Bishoftu town centre; shops are spread a few hundred metres around it.
LAT, LNG = 8.7525, 38.9785

SHOPS = [
    {
        "name": "Habesha Kitchen", "cat": "Restaurants", "featured": 1, "min_order": 150,
        "description": "Home-style Ethiopian dishes, fasting plates every day",
        "dlat": 0.002, "dlng": 0.001, "rating": (46, 10),
        "menu": {
            "Fasting": [
                ("Beyaynetu", "Shiro, misir, gomen, atkilt and salad on injera", 250, {"fasting": 1}),
                ("Shiro Tegabino", "Thick shiro served bubbling in a clay pot", 180, {"fasting": 1}),
                ("Misir Wot", "Spicy red lentil stew with injera", 170, {"fasting": 1}),
            ],
            "Meat": [
                ("Special Tibs", "Beef tibs with onion, rosemary and green pepper", 450, {"variants": [("Regular", 0), ("Large", 150)]}),
                ("Kitfo", "Minced beef with mitmita and niter kibbeh, with ayib and gomen", 550, {"variants": [("Leb leb", 0), ("Fully cooked", 0)]}),
                ("Doro Wot", "Chicken stew with egg, slow cooked in berbere", 600, {}),
                ("Firfir", "Shredded injera tossed in spiced sauce", 160, {"old_price": 200}),
            ],
        },
    },
    {
        "name": "Lake View Pizza", "cat": "Restaurants", "min_order": 0,
        "description": "Wood-fired pizza and pasta near Lake Hora",
        "dlat": -0.003, "dlng": 0.004, "rating": (41, 9),
        "menu": {
            "Pizza": [
                ("Margherita", "Tomato, mozzarella and fresh basil", 450, {"variants": [("Medium", 0), ("Large", 150)]}),
                ("Special Pizza", "Beef, chicken, peppers, olives and mushrooms", 650, {"variants": [("Medium", 0), ("Large", 200)], "stock": 6}),
                ("Tuna Pizza", "Tuna, onion and olives", 550, {"variants": [("Medium", 0), ("Large", 150)]}),
                ("Vegetable Pizza", "Peppers, onion, tomato and mushrooms, no cheese", 420, {"fasting": 1}),
            ],
            "Pasta": [
                ("Pasta Bolognese", "Spaghetti with beef ragu", 320, {}),
                ("Pasta al Tonno", "Spaghetti with tuna and tomato", 300, {"fasting": 1}),
            ],
            "Drinks": [
                ("Soft drink", "Coca-Cola, Fanta or Sprite, 300 ml", 50, {}),
                ("Water 1 L", "Highland or Aquasafe", 40, {}),
            ],
        },
    },
    {
        "name": "Abol Coffee & Juice", "cat": "Cafes & Juice", "min_order": 0,
        "description": "Fresh juice, coffee and light breakfast",
        "dlat": 0.001, "dlng": -0.003, "rating": (28, 6),
        "menu": {
            "Coffee": [
                ("Macchiato", "Espresso with steamed milk", 45, {}),
                ("Traditional buna", "Jebena coffee with popcorn", 60, {}),
                ("Tea with spices", "Black tea with cinnamon and cloves", 35, {"fasting": 1}),
            ],
            "Juice": [
                ("Avocado juice", "Thick avocado with a lime twist", 110, {"fasting": 1}),
                ("Mango juice", "Fresh mango, no added sugar", 100, {"fasting": 1}),
                ("Spris", "Layered avocado, mango and papaya", 130, {"fasting": 1}),
            ],
            "Breakfast": [
                ("Chechebsa", "Flatbread with berbere butter and honey", 150, {}),
                ("Ful", "Fava beans with egg, tomato and bread", 140, {}),
            ],
        },
    },
    {
        "name": "Sweet Home Bakery", "cat": "Bakeries & Cakes", "min_order": 0, "deposit": 1,
        "description": "Birthday cakes to order, fresh bread every morning",
        "dlat": -0.002, "dlng": -0.002, "rating": (0, 0),
        "menu": {
            "Cakes": [
                ("Birthday cake (1 kg)", "Vanilla or chocolate, your message on top", 1800, {"deposit": 50, "lead": 24, "variants": [("Vanilla", 0), ("Chocolate", 200)]}),
                ("Cupcakes (6)", "Mixed flavours with buttercream", 420, {}),
            ],
            "Bread": [
                ("Dabo (whole loaf)", "Traditional round bread, baked daily", 120, {"stock_daily": 10}),
                ("Croissant", "Butter croissant", 60, {}),
            ],
        },
    },
    {
        "name": "Bishoftu Burger House", "cat": "Restaurants", "min_order": 0,
        "description": "Burgers, sandwiches and fries",
        "dlat": 0.004, "dlng": 0.002, "rating": (33, 8), "closed": 1,
        "menu": {
            "Burgers": [
                ("Cheeseburger", "Beef patty, cheese, lettuce and tomato", 350, {}),
                ("Chicken burger", "Crispy chicken with garlic sauce", 330, {}),
            ],
            "Sides": [
                ("French fries", "Large portion", 120, {"fasting": 1}),
            ],
        },
    },
]


def seed():
    """Fill an empty database with demo shops. Safe to call on every start."""
    if db.val("SELECT COUNT(*) FROM shops", default=0):
        return False
    owner = config.ADMIN_IDS[0] if config.ADMIN_IDS else 0
    cats = {r["name_en"]: r["id"] for r in db.q("SELECT id, name_en FROM shop_categories")}
    t = now()
    first = 0
    for sh in SHOPS:
        sid = db.insert(
            "shops", name=sh["name"], category_id=cats.get(sh["cat"], 0), owner_id=owner, phone="0911000000",
            lat=LAT + sh["dlat"], lng=LNG + sh["dlng"], description=sh["description"],
            open_time="00:00", close_time="23:59", is_open=0 if sh.get("closed") else 1, status="active",
            min_order=sh["min_order"], featured=sh.get("featured", 0), deposit_enabled=sh.get("deposit", 0),
            rating_sum=sh["rating"][0], rating_count=sh["rating"][1], payout_info="Demo shop", created_at=t)
        first = first or sid
        for sort, (sec_name, items) in enumerate(sh["menu"].items()):
            sec = db.insert("menu_sections", shop_id=sid, name=sec_name, sort=sort)
            for name, desc, price, o in items:
                stock = {}
                if o.get("stock"):
                    stock = dict(stock_mode="count", stock_qty=o["stock"])
                elif o.get("stock_daily"):
                    stock = dict(stock_mode="daily", daily_limit=o["stock_daily"])
                iid = db.insert(
                    "items", shop_id=sid, section_id=sec, name=name, description=desc, price=price,
                    is_fasting=o.get("fasting", 0), old_price=o.get("old_price", 0),
                    deposit_pct=o.get("deposit", 0), lead_hours=o.get("lead", 0), created_at=t, **stock)
                for vname, delta in o.get("variants", []):
                    db.insert("item_variants", item_id=iid, name=vname, price_delta=delta)

    db.set_setting("featured_shop_id", first)
    db.set_setting("open_hour", 0)  # platform open around the clock for testing
    db.set_setting("close_hour", 24)
    db.insert("banners", title="Test mode", text="Demo shops only, orders are not real", shop_id=0, active=1, created_at=t)
    db.run("INSERT OR IGNORE INTO promos(code, kind, value, max_uses, per_user, active, created_at) "
           "VALUES('DEMO20', 'percent', 20, 0, 0, 1, ?)", (t,))
    db.set_setting("payment_info", "TEST MODE: do not send real money.\n"
                   "Upload any picture as the payment screenshot, then approve it in Manage > Payments.")
    for uid in config.ADMIN_IDS:  # the admin can also deliver, to test the rider screens
        db.run("INSERT OR IGNORE INTO riders(user_id, name, phone, vehicle, status, created_at) "
               "VALUES(?, 'Demo rider (you)', '0911000000', 'Motorbike', 'active', ?)", (uid, t))
    log.info("demo data: %d shops added", len(SHOPS))
    return True
