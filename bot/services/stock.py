"""Item availability, stock reservation, and shop open/closed logic."""
from .. import db
from ..util import now, eat_date, day_bounds, in_window
from . import notify


def sold_today(item_id):
    start, end = day_bounds(eat_date())
    return db.val(
        "SELECT COALESCE(SUM(oi.qty),0) FROM order_items oi JOIN orders o ON o.id=oi.order_id "
        "WHERE oi.item_id=? AND o.status<>'cancelled' AND o.created_at>=? AND o.created_at<?",
        (item_id, start, end), default=0)


def remaining(item):
    """None = unlimited, else units still sellable now."""
    mode = item.get("stock_mode") or "none"
    if mode == "count":
        return max(0, item["stock_qty"])
    if mode == "daily" and item.get("daily_limit"):
        return max(0, item["daily_limit"] - sold_today(item["id"]))
    return None


def item_state(item, qty_wanted=1):
    """Returns (ok, reason) where reason in '', 'unavailable', 'hours', 'sold_out', 'limit'."""
    if item.get("deleted") or not item.get("is_available"):
        return False, "unavailable"
    if item.get("avail_from") and item.get("avail_to") and not in_window(item["avail_from"], item["avail_to"]):
        return False, "hours"
    rem = remaining(item)
    if rem is not None:
        if rem <= 0:
            return False, "sold_out"
        if qty_wanted > rem:
            return False, "limit"
    return True, ""


class OutOfStock(Exception):
    """Someone else took the last units between the quote and the booking."""


def reserve(order_id):
    """Take counted stock for an order. Returns low-stock alerts to send AFTER the transaction.
    Raises OutOfStock (so the whole booking rolls back) if the units are gone."""
    alerts = []
    rows = db.q("SELECT oi.item_id, oi.qty, i.* FROM order_items oi JOIN items i ON i.id=oi.item_id "
                "WHERE oi.order_id=?", (order_id,))
    for r in rows:
        if r["stock_mode"] == "daily" and r["daily_limit"] and sold_today(r["item_id"]) > r["daily_limit"]:
            raise OutOfStock(r["item_id"])
        if r["stock_mode"] == "count":
            cur = db.run("UPDATE items SET stock_qty = stock_qty - ? WHERE id=? AND stock_qty >= ?", (r["qty"], r["item_id"], r["qty"]))
            if cur.rowcount == 0:
                raise OutOfStock(r["item_id"])
            after = max(0, r["stock_qty"] - r["qty"])
            if after <= r["low_stock"] < r["stock_qty"] or after == 0:
                alerts.append((r["shop_id"], f"⚠️ <b>Low stock</b>: {r['name']} has {after} left."))
    return alerts


def send_alerts(alerts):
    for shop_id, text in alerts:
        notify.shop(shop_id, text)


def release(order_id):
    order = db.get("orders", order_id)
    if not order or order["stock_released"]:
        return
    rows = db.q("SELECT oi.item_id, oi.qty, i.stock_mode FROM order_items oi JOIN items i ON i.id=oi.item_id "
                "WHERE oi.order_id=?", (order_id,))
    for r in rows:
        if r["stock_mode"] == "count":
            db.run("UPDATE items SET stock_qty = stock_qty + ? WHERE id=?", (r["qty"], r["item_id"]))
    db.update("orders", "id", order_id, stock_released=1)


# ----------------------------------------------------------------------------
# Shop availability
# ----------------------------------------------------------------------------
def orders_today(shop_id):
    start, end = day_bounds(eat_date())
    return db.val("SELECT COUNT(*) FROM orders WHERE shop_id=? AND status<>'cancelled' "
                  "AND created_at>=? AND created_at<?", (shop_id, start, end), default=0)


def platform_open(ts=None):
    return in_window(f"{db.setting('open_hour'):02d}:00", f"{db.setting('close_hour'):02d}:00", ts)


def shop_state(shop, scheduled=False, ts=None):
    """(ok, reason). Reasons: maintenance, inactive, closed, hours, platform_hours, busy, daily_limit.
    When `scheduled` is True the opening-hours checks are skipped (the slot is validated elsewhere)."""
    if db.setting("maintenance"):
        return False, "maintenance"
    if shop["status"] != "active":
        return False, "inactive"
    if shop["daily_limit"] and orders_today(shop["id"]) >= shop["daily_limit"]:
        return False, "daily_limit"
    if scheduled:
        return True, ""
    if not shop["is_open"]:
        return False, "closed"
    if not in_window(shop["open_time"], shop["close_time"], ts):
        return False, "hours"
    if not platform_open(ts):
        return False, "platform_hours"
    if shop["busy_until"] and shop["busy_until"] > (ts or now()):
        return False, "busy"
    return True, ""


SHOP_REASON_EN = {
    "maintenance": "Service is being updated",
    "inactive": "Shop is not active",
    "closed": "Shop is closed right now",
    "hours": "Shop is outside its opening hours",
    "platform_hours": "Orders are closed for now",
    "busy": "Shop is very busy, try again soon",
    "daily_limit": "Sold out for today",
}
