"""SQLite data layer (standard SQL only, so it can be ported to MySQL/PostgreSQL later).

All money is stored as whole birr (integers). All timestamps are UTC epoch seconds.
"""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

from . import config

_local = threading.local()
_write_lock = threading.RLock()


def now():
    return int(time.time())


def _dict_factory(cursor, row):
    return {col[0]: row[i] for i, col in enumerate(cursor.description)}


def conn():
    c = getattr(_local, "conn", None)
    path = config.DB_PATH
    if c is None or getattr(_local, "path", None) != path:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        c = sqlite3.connect(path, timeout=30, isolation_level=None)
        c.row_factory = _dict_factory
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("PRAGMA busy_timeout=30000")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA cache_size=-20000")
        c.execute("PRAGMA temp_store=MEMORY")
        _local.conn = c
        _local.path = path
    return c


def reset_connections():
    """Used by tests after switching DB_PATH."""
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
    _local.conn = None


def q(sql, args=()):
    return conn().execute(sql, args).fetchall()


def one(sql, args=()):
    return conn().execute(sql, args).fetchone()


def val(sql, args=(), default=None):
    row = conn().execute(sql, args).fetchone()
    if not row:
        return default
    v = list(row.values())[0]
    return default if v is None else v


def run(sql, args=()):
    with _write_lock:
        return conn().execute(sql, args)


@contextmanager
def tx():
    """Atomic block: BEGIN IMMEDIATE ... COMMIT (rolls back on error)."""
    with _write_lock:
        c = conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise


def insert(table, **kw):
    cols = ", ".join(kw.keys())
    marks = ", ".join("?" for _ in kw)
    with _write_lock:
        cur = conn().execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(kw.values()))
        return cur.lastrowid


def update(table, key, key_value, **kw):
    if not kw:
        return
    sets = ", ".join(f"{k}=?" for k in kw)
    run(f"UPDATE {table} SET {sets} WHERE {key}=?", tuple(kw.values()) + (key_value,))


def get(table, id_, key="id"):
    return one(f"SELECT * FROM {table} WHERE {key}=?", (id_,))


def jload(text, default=None):
    try:
        return json.loads(text) if text else (default if default is not None else {})
    except Exception:
        return default if default is not None else {}


# ----------------------------------------------------------------------------
# Settings (admin editable). key -> (default, type, description)
# ----------------------------------------------------------------------------
SETTINGS = {
    "base_fee": (30, "int", "Delivery base fee (birr)"),
    "per_km_fee": (10, "int", "Delivery fee per km (birr)"),
    "road_factor": (1.3, "float", "Road distance = straight line x this factor"),
    "min_fee": (30, "int", "Minimum delivery fee (birr)"),
    "max_delivery_km": (15, "float", "Max delivery distance (km)"),
    "surge_multiplier": (1.0, "float", "Delivery fee multiplier (1.0 = normal, 1.5 = rain/peak)"),
    "peak1_from": (12, "int", "Peak window 1 starts (hour, 24h Ethiopia time)"),
    "peak1_to": (14, "int", "Peak window 1 ends (hour, 24h)"),
    "peak2_from": (18, "int", "Peak window 2 starts (hour, 24h)"),
    "peak2_to": (21, "int", "Peak window 2 ends (hour, 24h)"),
    "peak_multiplier": (1.0, "float", "Delivery fee multiplier during peak windows (1.0 = peak pricing off, 1.3 = +30%)"),
    "default_commission_pct": (15, "float", "Default shop commission (%)"),
    "rider_share_pct": (70, "float", "Rider share of the delivery fee (%)"),
    "first_order_discount": (20, "int", "First-order discount (birr, 0 = off)"),
    "points_per_10birr": (1, "int", "Loyalty points earned per 10 birr spent"),
    "points_per_birr": (10, "int", "Points needed for 1 birr of credit"),
    "ref_friend_credit": (30, "int", "Wallet credit for the invited friend (birr)"),
    "ref_referrer_credit": (30, "int", "Wallet credit for the inviter (birr)"),
    "ref_monthly_cap": (10, "int", "Max referral rewards per inviter per month"),
    "open_hour": (7, "int", "Platform opens (hour, Ethiopia time 24h)"),
    "close_hour": (20, "int", "Platform stops taking orders (hour, 24h)"),
    "lead_minutes": (45, "int", "Minimum lead time for scheduled orders (min)"),
    "pay_timeout_min": (30, "int", "Unpaid orders cancel after (min)"),
    "shop_alert_every_min": (2, "int", "Repeat new-order alert to shop every (min)"),
    "shop_timeout_min": (15, "int", "Auto-cancel if shop does not answer (min)"),
    "offer_timeout_s": (60, "int", "Rider has this long to accept an offer (sec)"),
    "rider_max_active": (1, "int", "Orders a rider can carry at once"),
    "no_rider_alert_min": (5, "int", "Alert admin if no rider after (min)"),
    "late_grace_min": (15, "int", "Order is 'late' this many min after promised"),
    "tip_options": ("10,20,50", "str", "Tip buttons (comma separated birr)"),
    "refund_to_wallet": (1, "int", "Refund cancelled paid orders to wallet (1) or manual (0)"),
    "cancel_flag_threshold": (3, "int", "Flag customers with this many cancels in 7 days"),
    "payment_info": (
        "Pay by Telebirr or bank transfer, then send the screenshot here.\n"
        "Telebirr: 09XXXXXXXX (Account name)\nCBE: 1000XXXXXXXXX (Account name)",
        "str", "Payment instructions shown to customers"),
    "auto_pay": (0, "int", "Automatic payment check (1 = on, 0 = manual review only)"),
    "auto_pay_max": (3000, "int", "Orders above this total (birr) always go to manual review"),
    "auto_pay_receivers": ("", "str", "Receiver names / last digits that must appear on the receipt (comma separated)"),
    "auto_pay_cbe_account": ("", "str", "Your CBE account number (last 8 digits are used for CBE receipts)"),
    "auto_pay_max_age_h": (24, "int", "Receipts older than this (hours) are refused"),
    "receipt_url_telebirr": ("https://transactioninfo.ethiotelecom.et/receipt/{ref}", "str", "Telebirr receipt page template"),
    "receipt_url_cbe": ("https://apps.cbe.com.et:100/?id={ref}", "str", "CBE receipt page template"),
    "alert_level": (1, "int", "Order alert strength: 0 gentle, 1 normal, 2 aggressive, 3 maximum"),
    "shop_escalate_after": (3, "int", "Tell admin if a shop ignores this many reminders"),
    "support_text": ("Need help? Tap 'Report a problem' on your order or message us here.", "str", "Help text"),
    "maintenance": (0, "int", "1 = pause new orders"),
    "featured_shop_id": (0, "int", "Shop of the day (shop id, 0 = none)"),
    "accept_riders": (1, "int", "Accepting rider applications (1 = yes, 0 = new applicants join the waiting list)"),
    "accept_shops": (1, "int", "Accepting shop applications (1 = yes, 0 = new applicants join the waiting list)"),
    "rider_cap": (0, "int", "Stop accepting riders once this many are active (0 = no limit)"),
    "shop_cap": (0, "int", "Stop accepting shops once this many are active (0 = no limit)"),
}


_SC = {"path": None, "at": 0.0, "rows": {}}
_SC_TTL = 3.0  # seconds; other worker processes see changes within this time, this process sees them immediately


def _settings_rows():
    import time as _t
    if _SC["path"] != config.DB_PATH or _t.monotonic() - _SC["at"] > _SC_TTL:
        _SC["rows"] = {r["key"]: r["value"] for r in q("SELECT key, value FROM settings")}
        _SC["path"], _SC["at"] = config.DB_PATH, _t.monotonic()
    return _SC["rows"]


def clear_settings_cache():
    _SC["at"] = 0.0


def setting(key):
    default, typ, _ = SETTINGS[key]
    raw = _settings_rows().get(key)
    if raw is None:
        return default
    try:
        if typ == "int":
            return int(float(raw))
        if typ == "float":
            return float(raw)
    except ValueError:
        return default
    return raw


# ---- per-request read cache (only for building responses; never used before a write in the same request) ----
def _rc():
    from flask import g, has_request_context
    if not has_request_context():
        return None
    d = g.__dict__.get("_rc")
    if d is None:
        d = g._rc = {}
    return d


def rget(table, id, key="id"):
    """db.get() remembered for the rest of the request (list screens read the same user/shop many times)."""
    c = _rc()
    if c is None:
        return get(table, id, key=key)
    k = (table, key, id)
    if k not in c:
        c[k] = get(table, id, key=key)
    return c[k]


def prefetch_items(order_ids):
    """Load the lines of many orders in ONE query; items_of() then answers from memory."""
    c = _rc()
    ids = sorted({int(i) for i in order_ids})
    if c is None or not ids:
        return
    got = {i: [] for i in ids}
    for r in q("SELECT * FROM order_items WHERE order_id IN (%s) ORDER BY id" % ",".join("?" * len(ids)), tuple(ids)):
        got[r["order_id"]].append(r)
    c.setdefault("items", {}).update(got)


def items_of(order_id):
    c = _rc()
    if c is not None and order_id in c.get("items", {}):
        return c["items"][order_id]
    return q("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_id,))


def prefetch_rated(order_ids):
    c = _rc()
    ids = sorted({int(i) for i in order_ids})
    if c is None or not ids:
        return
    c["rated"] = {(r["order_id"], r["kind"]) for r in q(
        "SELECT order_id, kind FROM ratings WHERE order_id IN (%s)" % ",".join("?" * len(ids)), tuple(ids))}
    c["rated_ids"] = set(ids)


def rated_cached(order_id, kind):
    """True/False if prefetched for this order, else None."""
    c = _rc()
    if c is None or order_id not in c.get("rated_ids", ()):
        return None
    return (order_id, kind) in c["rated"]


def set_setting(key, value):
    run("INSERT INTO settings(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    clear_settings_cache()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT, username TEXT, phone TEXT, lang TEXT DEFAULT '',
  is_admin INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0,
  state TEXT DEFAULT '', state_data TEXT DEFAULT '{}',
  ref_code TEXT, referred_by INTEGER DEFAULT 0, ref_rewarded INTEGER DEFAULT 0,
  wallet INTEGER DEFAULT 0, points INTEGER DEFAULT 0, fasting INTEGER DEFAULT 0,
  cancels INTEGER DEFAULT 0, created_at INTEGER, last_active INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_ref ON users(ref_code);

CREATE TABLE IF NOT EXISTS addresses(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, label TEXT, lat REAL, lng REAL, landmark TEXT);

CREATE TABLE IF NOT EXISTS shop_categories(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name_en TEXT, name_am TEXT, sort INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS shops(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, category_id INTEGER, owner_id INTEGER DEFAULT 0,
  phone TEXT, lat REAL, lng REAL, address_note TEXT, description TEXT,
  logo_file_id TEXT, license_file_id TEXT,
  open_time TEXT DEFAULT '07:00', close_time TEXT DEFAULT '20:00',
  is_open INTEGER DEFAULT 1, status TEXT DEFAULT 'pending',
  commission_pct REAL, min_order INTEGER DEFAULT 0, daily_limit INTEGER DEFAULT 0,
  busy_until INTEGER DEFAULT 0, busy_extra_min INTEGER DEFAULT 0,
  payout_info TEXT, featured INTEGER DEFAULT 0,
  deposit_enabled INTEGER DEFAULT 0, scheduling_enabled INTEGER DEFAULT 1,
  rating_sum INTEGER DEFAULT 0, rating_count INTEGER DEFAULT 0,
  trial_until INTEGER DEFAULT 0, created_at INTEGER);

CREATE TABLE IF NOT EXISTS shop_staff(
  id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER, user_id INTEGER, UNIQUE(shop_id,user_id));

CREATE TABLE IF NOT EXISTS invites(
  code TEXT PRIMARY KEY, kind TEXT, shop_id INTEGER DEFAULT 0, used INTEGER DEFAULT 0,
  created_by INTEGER, created_at INTEGER);

CREATE TABLE IF NOT EXISTS menu_sections(
  id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER, name TEXT, sort INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER, section_id INTEGER DEFAULT 0,
  name TEXT, description TEXT, price INTEGER DEFAULT 0, photo_file_id TEXT,
  is_available INTEGER DEFAULT 1, is_fasting INTEGER DEFAULT 0,
  stock_mode TEXT DEFAULT 'none', stock_qty INTEGER DEFAULT 0, daily_limit INTEGER DEFAULT 0,
  low_stock INTEGER DEFAULT 3, avail_from TEXT DEFAULT '', avail_to TEXT DEFAULT '',
  deposit_pct INTEGER DEFAULT 0, lead_hours INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0,
  old_price INTEGER DEFAULT 0, created_at INTEGER);

CREATE TABLE IF NOT EXISTS item_variants(
  id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER, name TEXT, price_delta INTEGER DEFAULT 0,
  deleted INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS cart_meta(
  user_id INTEGER PRIMARY KEY, shop_id INTEGER, note TEXT DEFAULT '', updated_at INTEGER);

CREATE TABLE IF NOT EXISTS cart_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item_id INTEGER, variant_id INTEGER DEFAULT 0,
  qty INTEGER DEFAULT 1, note TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, customer_id INTEGER, shop_id INTEGER,
  rider_id INTEGER DEFAULT 0, status TEXT,
  subtotal INTEGER DEFAULT 0, delivery_fee INTEGER DEFAULT 0, discount INTEGER DEFAULT 0,
  tip INTEGER DEFAULT 0, wallet_used INTEGER DEFAULT 0, points_used INTEGER DEFAULT 0,
  total INTEGER DEFAULT 0, deposit_amount INTEGER DEFAULT 0, balance_due INTEGER DEFAULT 0,
  promo_code TEXT DEFAULT '', lat REAL, lng REAL, landmark TEXT DEFAULT '', phone TEXT DEFAULT '',
  note TEXT DEFAULT '', pin TEXT, distance_km REAL DEFAULT 0, prep_minutes INTEGER DEFAULT 0,
  dispatch_at INTEGER DEFAULT 0, scheduled_for INTEGER DEFAULT 0,
  created_at INTEGER, paid_at INTEGER DEFAULT 0, accepted_at INTEGER DEFAULT 0,
  ready_at INTEGER DEFAULT 0, picked_at INTEGER DEFAULT 0, delivered_at INTEGER DEFAULT 0,
  cancelled_at INTEGER DEFAULT 0, cancel_reason TEXT DEFAULT '',
  commission_pct REAL DEFAULT 0, commission_amt INTEGER DEFAULT 0, rider_pay INTEGER DEFAULT 0,
  shop_alerts INTEGER DEFAULT 0, last_shop_alert INTEGER DEFAULT 0, pin_attempts INTEGER DEFAULT 0,
  rider_alert_sent INTEGER DEFAULT 0, late_flag INTEGER DEFAULT 0, refunded INTEGER DEFAULT 0,
  stock_released INTEGER DEFAULT 0, promised_at INTEGER DEFAULT 0, reminder_sent INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS ix_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS ix_orders_shop ON orders(shop_id);

CREATE TABLE IF NOT EXISTS order_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, item_id INTEGER, name TEXT,
  variant_name TEXT DEFAULT '', unit_price INTEGER, qty INTEGER, note TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS payments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, user_id INTEGER, kind TEXT,
  amount INTEGER, file_id TEXT, file_unique_id TEXT, status TEXT DEFAULT 'pending',
  reviewer_id INTEGER DEFAULT 0, reason TEXT DEFAULT '', created_at INTEGER, reviewed_at INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS payment_refs(
  ref TEXT PRIMARY KEY, payment_id INTEGER, order_id INTEGER, created_at INTEGER);

CREATE TABLE IF NOT EXISTS payment_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, order_id INTEGER, ref TEXT,
  result TEXT, created_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_pay_attempts ON payment_attempts(user_id, created_at);

CREATE TABLE IF NOT EXISTS riders(
  user_id INTEGER PRIMARY KEY, name TEXT, phone TEXT, vehicle TEXT, status TEXT DEFAULT 'pending',
  online INTEGER DEFAULT 0, lat REAL, lng REAL, loc_at INTEGER DEFAULT 0,
  rating_sum INTEGER DEFAULT 0, rating_count INTEGER DEFAULT 0,
  offered INTEGER DEFAULT 0, accepted INTEGER DEFAULT 0, declined INTEGER DEFAULT 0,
  delivered INTEGER DEFAULT 0, late_count INTEGER DEFAULT 0, created_at INTEGER);

CREATE TABLE IF NOT EXISTS dispatch_offers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, rider_id INTEGER,
  status TEXT DEFAULT 'offered', created_at INTEGER, msg_id INTEGER DEFAULT 0, broadcast INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS ratings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, kind TEXT, target_id INTEGER,
  user_id INTEGER, stars INTEGER, comment TEXT DEFAULT '', created_at INTEGER, hidden INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS promos(
  code TEXT PRIMARY KEY, kind TEXT, value INTEGER DEFAULT 0, min_order INTEGER DEFAULT 0,
  max_uses INTEGER DEFAULT 0, uses INTEGER DEFAULT 0, per_user INTEGER DEFAULT 1,
  expires_at INTEGER DEFAULT 0, first_order_only INTEGER DEFAULT 0, shop_id INTEGER DEFAULT 0,
  active INTEGER DEFAULT 1, created_at INTEGER);

CREATE TABLE IF NOT EXISTS promo_uses(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, user_id INTEGER, order_id INTEGER);

CREATE TABLE IF NOT EXISTS wallet_tx(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, unit TEXT DEFAULT 'birr',
  kind TEXT, ref TEXT DEFAULT '', created_at INTEGER);

CREATE TABLE IF NOT EXISTS favorites(
  user_id INTEGER, shop_id INTEGER, PRIMARY KEY(user_id, shop_id));

CREATE TABLE IF NOT EXISTS reminders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, shop_id INTEGER, order_id INTEGER,
  remind_on TEXT, sent INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, order_id INTEGER DEFAULT 0, kind TEXT,
  text TEXT, photo_file_id TEXT, status TEXT DEFAULT 'open', admin_note TEXT DEFAULT '',
  created_at INTEGER, closed_at INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, party TEXT, party_id INTEGER, order_id INTEGER DEFAULT 0,
  amount INTEGER, kind TEXT, settled INTEGER DEFAULT 0, settlement_id INTEGER DEFAULT 0, created_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_ledger_party ON ledger(party, party_id, settled);

CREATE TABLE IF NOT EXISTS settlements(
  id INTEGER PRIMARY KEY AUTOINCREMENT, party TEXT, party_id INTEGER, amount INTEGER,
  note TEXT DEFAULT '', paid_by INTEGER, created_at INTEGER);

CREATE TABLE IF NOT EXISTS broadcasts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, by_user INTEGER, audience TEXT, text TEXT, total INTEGER DEFAULT 0,
  ok INTEGER DEFAULT 0, fail INTEGER DEFAULT 0, status TEXT DEFAULT 'running', created_at INTEGER, done_at INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS zones(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, lat REAL, lng REAL, radius_km REAL DEFAULT 1,
  extra_fee INTEGER DEFAULT 0, flat_fee INTEGER DEFAULT 0, active INTEGER DEFAULT 1);

CREATE INDEX IF NOT EXISTS ix_items_shop ON items(shop_id, deleted);
CREATE INDEX IF NOT EXISTS ix_sections_shop ON menu_sections(shop_id);
CREATE INDEX IF NOT EXISTS ix_variants_item ON item_variants(item_id);
CREATE INDEX IF NOT EXISTS ix_order_items_order ON order_items(order_id);
CREATE INDEX IF NOT EXISTS ix_order_items_item ON order_items(item_id);
CREATE INDEX IF NOT EXISTS ix_cart_items_user ON cart_items(user_id);
CREATE INDEX IF NOT EXISTS ix_payments_status ON payments(status);
CREATE INDEX IF NOT EXISTS ix_offers_order ON dispatch_offers(order_id, rider_id);
CREATE INDEX IF NOT EXISTS ix_shops_status ON shops(status, category_id);
CREATE INDEX IF NOT EXISTS ix_tickets_status ON tickets(status);
CREATE INDEX IF NOT EXISTS ix_wallet_user ON wallet_tx(user_id);
CREATE INDEX IF NOT EXISTS ix_promo_uses ON promo_uses(code, user_id);
CREATE INDEX IF NOT EXISTS ix_riders_status ON riders(status, online);

CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS msg_overrides(key TEXT, lang TEXT, text TEXT, PRIMARY KEY(key, lang));

CREATE TABLE IF NOT EXISTS chat_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER, from_id INTEGER, to_id INTEGER,
  text TEXT, created_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_chat_order ON chat_log(order_id);

CREATE TABLE IF NOT EXISTS live_tracks(
  order_id INTEGER PRIMARY KEY, chat_id INTEGER, msg_id INTEGER, last_edit INTEGER DEFAULT 0,
  started_at INTEGER);

CREATE TABLE IF NOT EXISTS flags(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT, detail TEXT,
  created_at INTEGER, resolved INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS banners(
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, text TEXT DEFAULT '', emoji TEXT DEFAULT '🎉', shop_id INTEGER DEFAULT 0,
  url TEXT DEFAULT '', active INTEGER DEFAULT 1, starts_at INTEGER DEFAULT 0, ends_at INTEGER DEFAULT 0, sort INTEGER DEFAULT 0,
  created_at INTEGER);

CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, action TEXT, detail TEXT, created_at INTEGER);

CREATE TABLE IF NOT EXISTS updates_seen(update_id INTEGER PRIMARY KEY, created_at INTEGER);
CREATE TABLE IF NOT EXISTS daily_jobs(job TEXT PRIMARY KEY, last_date TEXT);
"""

DEFAULT_CATEGORIES = [
    ("Restaurants", "ምግብ ቤቶች"),
    ("Cafes & Juice", "ካፌ እና ጭማቂ"),
    ("Bakeries & Cakes", "ዳቦ እና ኬክ"),
    ("Flowers & Gifts", "አበባ እና ስጦታ"),
    ("Pharmacies", "መድኃኒት ቤቶች"),
    ("Butchers", "ስጋ ቤቶች"),
    ("Water & Drinks", "ውሃ እና መጠጦች"),
    ("Catering", "ዝግጅት ምግብ"),
]


# Columns added after the first release. init_db() adds them to existing databases automatically.
MIGRATIONS = [
    ("users", "admin_role", "TEXT DEFAULT 'full'"),
    ("broadcasts", "scheduled_for", "INTEGER DEFAULT 0"),
    ("broadcasts", "shop_id", "INTEGER DEFAULT 0"),
    ("items", "old_price", "INTEGER DEFAULT 0"),
    ("payments", "txn_ref", "TEXT DEFAULT ''"),
    ("payments", "method", "TEXT DEFAULT 'screenshot'"),
    ("payments", "note", "TEXT DEFAULT ''"),
    ("shops", "alert_level", "INTEGER DEFAULT -1"),
    ("orders", "shop_msg_id", "INTEGER DEFAULT 0"),
    ("orders", "shop_escalated", "INTEGER DEFAULT 0"),
    ("dispatch_offers", "nudged", "INTEGER DEFAULT 0"),
    ("riders", "phone2", "TEXT DEFAULT ''"),
    ("riders", "area", "TEXT DEFAULT ''"),
    ("riders", "plate", "TEXT DEFAULT ''"),
    ("riders", "id_front", "TEXT DEFAULT ''"),
    ("riders", "id_back", "TEXT DEFAULT ''"),
    ("riders", "selfie", "TEXT DEFAULT ''"),
    ("riders", "license_doc", "TEXT DEFAULT ''"),
    ("riders", "emergency_name", "TEXT DEFAULT ''"),
    ("riders", "emergency_phone", "TEXT DEFAULT ''"),
    ("riders", "guarantor_name", "TEXT DEFAULT ''"),
    ("riders", "guarantor_phone", "TEXT DEFAULT ''"),
    ("riders", "payout_info", "TEXT DEFAULT ''"),
    ("riders", "agreed_at", "INTEGER DEFAULT 0"),
    ("riders", "waitlisted_at", "INTEGER DEFAULT 0"),
    ("riders", "info_req", "TEXT DEFAULT ''"),
    ("riders", "review_note", "TEXT DEFAULT ''"),
    ("shops", "owner_id_file_id", "TEXT DEFAULT ''"),
    ("shops", "storefront_file_id", "TEXT DEFAULT ''"),
    ("shops", "tin", "TEXT DEFAULT ''"),
    ("shops", "waitlisted_at", "INTEGER DEFAULT 0"),
    ("shops", "info_req", "TEXT DEFAULT ''"),
    ("shops", "review_note", "TEXT DEFAULT ''"),
]


def _migrate():
    for table, col, ddl in MIGRATIONS:
        cols = [r["name"] for r in q(f"PRAGMA table_info({table})")]
        if col not in cols:
            run(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


# Created after migrations so they can use columns added by migrations.
EXTRA_INDEXES = """
CREATE INDEX IF NOT EXISTS ix_orders_rider ON orders(rider_id, status);
CREATE INDEX IF NOT EXISTS ix_orders_created ON orders(created_at);
CREATE INDEX IF NOT EXISTS ix_orders_delivered ON orders(status, delivered_at);
CREATE INDEX IF NOT EXISTS ix_orders_code ON orders(code);
CREATE INDEX IF NOT EXISTS ix_orders_shop_status ON orders(shop_id, status, created_at);
CREATE INDEX IF NOT EXISTS ix_orders_cust_created ON orders(customer_id, created_at);
CREATE INDEX IF NOT EXISTS ix_ratings_target ON ratings(kind, target_id, hidden, created_at);
CREATE INDEX IF NOT EXISTS ix_ratings_order ON ratings(order_id, kind);
CREATE INDEX IF NOT EXISTS ix_ledger_order ON ledger(order_id);
CREATE INDEX IF NOT EXISTS ix_payments_order ON payments(order_id);
CREATE INDEX IF NOT EXISTS ix_users_active ON users(last_active);
CREATE INDEX IF NOT EXISTS ix_broadcasts_status ON broadcasts(status, scheduled_for);
"""


def init_db():
    with _write_lock:
        conn().executescript(SCHEMA)
        _migrate()
        conn().executescript(EXTRA_INDEXES)
        clear_settings_cache()
        if not val("SELECT COUNT(*) FROM shop_categories", default=0):
            for i, (en, am) in enumerate(DEFAULT_CATEGORIES):
                insert("shop_categories", name_en=en, name_am=am, sort=i)
        for admin_id in config.ADMIN_IDS:
            row = one("SELECT id FROM users WHERE id=?", (admin_id,))
            if row:
                run("UPDATE users SET is_admin=1 WHERE id=?", (admin_id,))
            else:
                insert("users", id=admin_id, name="Admin", is_admin=1, lang="en",
                       created_at=now(), last_active=now())


def audit(user_id, action, detail=""):
    insert("audit_log", user_id=user_id, action=action, detail=str(detail)[:500], created_at=now())
