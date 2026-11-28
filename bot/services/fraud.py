"""Periodic scan for suspicious customer behaviour. Writes to `flags` (deduplicated)."""
from .. import db
from ..util import now

_DAY = 86400


def _flag(uid, kind, detail):
    if db.one("SELECT 1 AS x FROM flags WHERE user_id=? AND kind=? AND resolved=0", (uid, kind)):
        return 0
    db.insert("flags", user_id=uid, kind=kind, detail=detail[:200], created_at=now())
    return 1


def scan():
    """Returns the number of new flags raised."""
    n = 0
    since = now() - 30 * _DAY
    # one phone number shared by several customer accounts
    for r in db.q("SELECT phone, COUNT(DISTINCT customer_id) AS c FROM orders WHERE created_at>=? AND phone<>'' GROUP BY phone HAVING c>=3", (since,)):
        for u in db.q("SELECT DISTINCT customer_id AS id FROM orders WHERE phone=? AND created_at>=?", (r["phone"], since)):
            n += _flag(u["id"], "shared_phone", f"phone {r['phone']} used by {r['c']} accounts")
    # lots of refunds in two weeks
    for r in db.q("SELECT customer_id AS id, COUNT(*) AS c FROM orders WHERE refunded>0 AND created_at>=? GROUP BY customer_id HAVING c>=3",
                  (now() - 14 * _DAY,)):
        n += _flag(r["id"], "refund_abuse", f"{r['c']} refunded orders in 14 days")
    # many different promo codes
    for r in db.q("SELECT customer_id AS id, COUNT(DISTINCT promo_code) AS c FROM orders WHERE promo_code<>'' AND created_at>=? "
                  "GROUP BY customer_id HAVING c>=4", (now() - 14 * _DAY,)):
        n += _flag(r["id"], "promo_hopper", f"{r['c']} different promo codes in 14 days")
    # burst of orders
    for r in db.q("SELECT customer_id AS id, COUNT(*) AS c FROM orders WHERE created_at>=? GROUP BY customer_id HAVING c>=8", (now() - 3600,)):
        n += _flag(r["id"], "order_burst", f"{r['c']} orders in the last hour")
    return n
