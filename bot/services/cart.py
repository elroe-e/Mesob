"""Shopping cart (one shop per cart)."""
from .. import db
from ..util import now
from . import stock

LINE_SQL = (
    "SELECT c.id AS line_id, c.item_id, c.variant_id, c.qty, c.note AS line_note, "
    "i.name, i.price, i.shop_id, i.deposit_pct, i.lead_hours, i.is_fasting, i.photo_file_id, "
    "COALESCE(v.name,'') AS variant_name, COALESCE(v.price_delta,0) AS price_delta "
    "FROM cart_items c JOIN items i ON i.id=c.item_id "
    "LEFT JOIN item_variants v ON v.id=c.variant_id WHERE c.user_id=? ORDER BY c.id")


def meta(uid):
    return db.get("cart_meta", uid, key="user_id")


def lines(uid):
    out = []
    for r in db.q(LINE_SQL, (uid,)):
        r["unit_price"] = r["price"] + r["price_delta"]
        r["line_total"] = r["unit_price"] * r["qty"]
        out.append(r)
    return out


def summary(uid):
    ls = lines(uid)
    m = meta(uid)
    shop = db.get("shops", m["shop_id"]) if m and ls else None
    return {
        "shop": shop,
        "lines": ls,
        "subtotal": sum(l["line_total"] for l in ls),
        "count": sum(l["qty"] for l in ls),
        "note": (m or {}).get("note", ""),
    }


def count(uid):
    return db.val("SELECT COALESCE(SUM(qty),0) FROM cart_items WHERE user_id=?", (uid,), default=0)


def clear(uid):
    db.run("DELETE FROM cart_items WHERE user_id=?", (uid,))
    db.run("DELETE FROM cart_meta WHERE user_id=?", (uid,))


def _qty_of_item(uid, item_id):
    return db.val("SELECT COALESCE(SUM(qty),0) FROM cart_items WHERE user_id=? AND item_id=?",
                  (uid, item_id), default=0)


def add(uid, item_id, variant_id=0, qty=1, note=""):
    """Returns (code, detail). code: ok | other_shop | gone | shop_<reason> | sold_out | limit | hours | unavailable"""
    item = db.get("items", item_id)
    if not item or item["deleted"]:
        return "gone", None
    shop = db.get("shops", item["shop_id"])
    ok, reason = stock.shop_state(shop, scheduled=bool(shop["scheduling_enabled"]))
    if not ok:
        return f"shop_{reason}", None
    m = meta(uid)
    if m and m["shop_id"] != item["shop_id"] and count(uid) > 0:
        return "other_shop", None
    wanted = _qty_of_item(uid, item_id) + qty
    ok, reason = stock.item_state(item, wanted)
    if not ok:
        return reason, stock.remaining(item)
    existing = db.one("SELECT id FROM cart_items WHERE user_id=? AND item_id=? AND variant_id=? AND note=?",
                      (uid, item_id, variant_id or 0, note or ""))
    if existing:
        db.run("UPDATE cart_items SET qty=qty+? WHERE id=?", (qty, existing["id"]))
    else:
        db.insert("cart_items", user_id=uid, item_id=item_id, variant_id=variant_id or 0, qty=qty, note=note or "")
    db.run("INSERT INTO cart_meta(user_id, shop_id, note, updated_at) VALUES(?,?,?,?) "
           "ON CONFLICT(user_id) DO UPDATE SET shop_id=excluded.shop_id, updated_at=excluded.updated_at",
           (uid, item["shop_id"], "", now()))
    return "ok", None


def change(uid, line_id, delta):
    line = db.one("SELECT * FROM cart_items WHERE id=? AND user_id=?", (line_id, uid))
    if not line:
        return "gone"
    new_qty = line["qty"] + delta
    if new_qty <= 0:
        db.run("DELETE FROM cart_items WHERE id=?", (line_id,))
    else:
        if delta > 0:
            item = db.get("items", line["item_id"])
            ok, reason = stock.item_state(item, _qty_of_item(uid, line["item_id"]) + delta)
            if not ok:
                return reason
        db.run("UPDATE cart_items SET qty=? WHERE id=?", (new_qty, line_id))
    if count(uid) == 0:
        clear(uid)
    return "ok"


def set_note(uid, note):
    db.run("UPDATE cart_meta SET note=? WHERE user_id=?", (note[:300], uid))


def validate(uid):
    """Re-check every line before checkout. Returns list of problems (item name, reason)."""
    problems = []
    seen = {}
    for l in lines(uid):
        seen[l["item_id"]] = seen.get(l["item_id"], 0) + l["qty"]
    for item_id, qty in seen.items():
        item = db.get("items", item_id)
        ok, reason = stock.item_state(item, qty)
        if not ok:
            problems.append((item["name"], reason))
    return problems
