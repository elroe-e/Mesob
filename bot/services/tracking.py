"""Relay the rider's live location to the customer (one live-location message per order)."""
import logging

from .. import db, runtime
from ..tg import TgError
from ..util import now

log = logging.getLogger("bot.tracking")
LIVE_PERIOD = 7200      # seconds the customer's live map stays active
EDIT_EVERY = 8          # min seconds between map edits


def _active_order(rider_uid):
    return db.one("SELECT * FROM orders WHERE rider_id=? AND status='picked_up' ORDER BY id DESC LIMIT 1",
                  (rider_uid,))


def _send_new(order, lat, lng):
    tg = runtime.get_tg()
    try:
        msg = tg.send_location(order["customer_id"], lat, lng, live_period=LIVE_PERIOD)
    except TgError as e:
        log.warning("live location send failed: %s", e)
        return
    db.run("INSERT INTO live_tracks(order_id, chat_id, msg_id, last_edit, started_at) VALUES(?,?,?,?,?) "
           "ON CONFLICT(order_id) DO UPDATE SET msg_id=excluded.msg_id, last_edit=excluded.last_edit",
           (order["id"], order["customer_id"], msg["message_id"], now(), now()))


def start(order_id):
    order = db.get("orders", order_id)
    if not order or not order["rider_id"]:
        return
    rider = db.get("riders", order["rider_id"], key="user_id")
    if rider and rider["lat"] is not None:
        _send_new(order, rider["lat"], rider["lng"])


def on_rider_location(rider_uid, lat, lng):
    """Called for every location message / live-location edit from a rider."""
    db.run("UPDATE riders SET lat=?, lng=?, loc_at=? WHERE user_id=?", (lat, lng, now(), rider_uid))
    order = _active_order(rider_uid)
    if not order:
        return
    track = db.get("live_tracks", order["id"], key="order_id")
    if not track:
        _send_new(order, lat, lng)
        return
    if now() - track["last_edit"] < EDIT_EVERY:
        return
    try:
        runtime.get_tg().edit_live_location(track["chat_id"], track["msg_id"], lat, lng)
        db.update("live_tracks", "order_id", order["id"], last_edit=now())
    except TgError as e:
        if "not modified" in e.desc.lower():
            return
        db.run("DELETE FROM live_tracks WHERE order_id=?", (order["id"],))
        _send_new(order, lat, lng)


def stop(order_id):
    track = db.get("live_tracks", order_id, key="order_id")
    if track:
        runtime.get_tg().stop_live_location(track["chat_id"], track["msg_id"])
        db.run("DELETE FROM live_tracks WHERE order_id=?", (order_id,))


def where_is(order_id):
    """Last known rider position (lat, lng) or None."""
    order = db.get("orders", order_id)
    if not order or not order["rider_id"]:
        return None
    r = db.get("riders", order["rider_id"], key="user_id")
    if r and r["lat"] is not None and now() - r["loc_at"] < 1800:
        return r["lat"], r["lng"]
    return None
