"""Promo codes: percent / fixed / free_delivery."""
from .. import db
from ..util import now

KINDS = ("percent", "fixed", "free_delivery")


def get(code):
    return db.get("promos", (code or "").strip().upper(), key="code")


def is_first_order(uid):
    return db.val("SELECT COUNT(*) FROM orders WHERE customer_id=? AND status<>'cancelled'", (uid,), default=0) == 0


def validate(code, uid, shop_id, subtotal, fee):
    """Returns (ok, discount_birr, error_key)."""
    p = get(code)
    if not p or not p["active"]:
        return False, 0, "promo_invalid"
    if p["expires_at"] and p["expires_at"] < now():
        return False, 0, "promo_expired"
    if p["max_uses"] and p["uses"] >= p["max_uses"]:
        return False, 0, "promo_used"
    if p["shop_id"] and p["shop_id"] != shop_id:
        return False, 0, "promo_shop"
    if subtotal < p["min_order"]:
        return False, 0, "promo_min"
    if p["first_order_only"] and not is_first_order(uid):
        return False, 0, "promo_first"
    used = db.val("SELECT COUNT(*) FROM promo_uses WHERE code=? AND user_id=?", (p["code"], uid), default=0)
    if p["per_user"] and used >= p["per_user"]:
        return False, 0, "promo_used"
    if p["kind"] == "percent":
        d = int(subtotal * min(100, p["value"]) / 100)
    elif p["kind"] == "fixed":
        d = min(p["value"], subtotal)
    else:  # free_delivery
        d = fee
    return True, int(d), ""


def record_use(code, uid, order_id):
    """Book a use atomically. Returns False if the code ran out or this person already used it
    (two orders placed at the same moment must not both get the discount)."""
    code = code.strip().upper()
    p = get(code)
    cur = db.run("UPDATE promos SET uses = uses + 1 WHERE code=? AND (max_uses=0 OR uses < max_uses)", (code,))
    if cur.rowcount == 0:
        return False
    if p and p["per_user"] and db.val("SELECT COUNT(*) FROM promo_uses WHERE code=? AND user_id=?", (code, uid), default=0) >= p["per_user"]:
        db.run("UPDATE promos SET uses = MAX(0, uses - 1) WHERE code=?", (code,))
        return False
    db.insert("promo_uses", code=code, user_id=uid, order_id=order_id)
    return True


def release_use(order_id):
    rows = db.q("SELECT * FROM promo_uses WHERE order_id=?", (order_id,))
    for r in rows:
        db.run("UPDATE promos SET uses = MAX(0, uses - 1) WHERE code=?", (r["code"],))
    db.run("DELETE FROM promo_uses WHERE order_id=?", (order_id,))


def create(code, kind, value, min_order=0, max_uses=0, days=0, first_only=0, shop_id=0, per_user=1):
    code = code.strip().upper()
    if get(code):
        return False
    db.insert("promos", code=code, kind=kind, value=int(value), min_order=int(min_order),
              max_uses=int(max_uses), per_user=int(per_user), first_order_only=int(first_only),
              shop_id=int(shop_id), expires_at=(now() + days * 86400) if days else 0, created_at=now())
    return True


def describe(p, lang="en"):
    if p["kind"] == "percent":
        what = f"{p['value']}% off"
    elif p["kind"] == "fixed":
        what = f"{p['value']} birr off"
    else:
        what = "free delivery"
    extra = []
    if p["min_order"]:
        extra.append(f"min {p['min_order']}")
    if p["max_uses"]:
        extra.append(f"{p['uses']}/{p['max_uses']} used")
    if p["first_order_only"]:
        extra.append("first order only")
    return what + (f" ({', '.join(extra)})" if extra else "")
