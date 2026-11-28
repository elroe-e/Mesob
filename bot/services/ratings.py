"""Shop and rider ratings."""
from .. import db
from ..util import now, avg, esc


def has(order_id, kind):
    cached = db.rated_cached(order_id, kind)
    if cached is not None:
        return cached
    return bool(db.one("SELECT 1 AS x FROM ratings WHERE order_id=? AND kind=?", (order_id, kind)))


def submit(order_id, kind, user_id, stars, comment=""):
    """kind: 'shop' | 'rider'. Returns False if already rated."""
    if has(order_id, kind) or not 1 <= int(stars) <= 5:
        return False
    order = db.get("orders", order_id)
    if not order or order["customer_id"] != user_id or order["status"] != "delivered":
        return False
    target = order["shop_id"] if kind == "shop" else order["rider_id"]
    if not target:
        return False
    db.insert("ratings", order_id=order_id, kind=kind, target_id=target, user_id=user_id,
              stars=int(stars), comment=comment[:300], created_at=now())
    if kind == "shop":
        db.run("UPDATE shops SET rating_sum = rating_sum + ?, rating_count = rating_count + 1 WHERE id=?",
               (int(stars), target))
    else:
        db.run("UPDATE riders SET rating_sum = rating_sum + ?, rating_count = rating_count + 1 WHERE user_id=?",
               (int(stars), target))
    if int(stars) <= 2:
        _low_alert(order, kind, int(stars), comment)
    return True


def _low_alert(order, kind, stars, comment):
    """Tell the admin (and the shop) straight away about a bad review."""
    from . import notify
    who = (db.get("shops", order["shop_id"]) or {}).get("name", "") if kind == "shop" else \
        (db.get("riders", order["rider_id"], key="user_id") or {}).get("name", "rider")
    text = f"⚠️ <b>{stars}★ review</b> for {kind} <b>{esc(who)}</b> (order #{order['code']})"
    if comment:
        text += f"\n“{esc(comment[:200])}”"
    notify.admins(text)
    if kind == "shop":
        notify.shop(order["shop_id"], text, owner_only=True)


def first_name(user_id):
    u = db.get("users", user_id) or {}
    return (u.get("name") or "Customer").split()[0][:14]


def public_list(kind, target_id, limit=10, include_hidden=False):
    from ..util import fmt_dt
    return [{"id": r["id"], "stars": r["stars"], "comment": r["comment"] or "", "who": first_name(r["user_id"]),
             "date": fmt_dt(r["created_at"]), "hidden": bool(r["hidden"])}
            for r in recent(kind, target_id, limit, include_hidden)]


def breakdown(kind, target_id):
    rows = db.q("SELECT stars, COUNT(*) AS n FROM ratings WHERE kind=? AND target_id=? AND hidden=0 GROUP BY stars",
                (kind, target_id))
    d = {i: 0 for i in range(1, 6)}
    for r in rows:
        d[r["stars"]] = r["n"]
    return d


def set_comment(order_id, kind, comment):
    db.run("UPDATE ratings SET comment=? WHERE order_id=? AND kind=?", (comment[:300], order_id, kind))


def hide(rating_id):
    r = db.get("ratings", rating_id)
    if not r or r["hidden"]:
        return False
    db.update("ratings", "id", rating_id, hidden=1)
    if r["kind"] == "shop":
        db.run("UPDATE shops SET rating_sum = MAX(0, rating_sum - ?), rating_count = MAX(0, rating_count - 1) WHERE id=?",
               (r["stars"], r["target_id"]))
    else:
        db.run("UPDATE riders SET rating_sum = MAX(0, rating_sum - ?), rating_count = MAX(0, rating_count - 1) "
               "WHERE user_id=?", (r["stars"], r["target_id"]))
    return True


def recent(kind, target_id, limit=8, include_hidden=False):
    extra = "" if include_hidden else "AND hidden=0"
    return db.q(f"SELECT * FROM ratings WHERE kind=? AND target_id=? {extra} ORDER BY id DESC LIMIT ?",
                (kind, target_id, limit))


def shop_avg(shop):
    return avg(shop["rating_sum"], shop["rating_count"])
