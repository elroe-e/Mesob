"""Audiences, sending and scheduling for admin announcements."""
import logging
import os
import threading
import time

from .. import db
from ..util import esc, now
from . import notify

log = logging.getLogger("bot.broadcasts")
_DAY = 86400


def _q(sql, args=()):
    return [r["id"] for r in db.q(sql, args)]


def _simple(sql):
    return lambda: _q(sql)


AUDIENCES = {
    "all": ("Everyone", _simple("SELECT id FROM users WHERE blocked=0")),
    "customers": ("Customers who ordered", _simple("SELECT DISTINCT u.id FROM users u JOIN orders o ON o.customer_id=u.id WHERE u.blocked=0")),
    "riders": ("Riders", _simple("SELECT u.id FROM users u JOIN riders r ON r.user_id=u.id WHERE r.status='active' AND u.blocked=0")),
    "shops": ("Shop owners & staff", _simple(
        "SELECT u.id FROM users u WHERE u.blocked=0 AND (u.id IN (SELECT owner_id FROM shops WHERE status='active') "
        "OR u.id IN (SELECT f.user_id FROM shop_staff f JOIN shops s ON s.id=f.shop_id WHERE s.status='active'))")),
    "inactive": ("Customers inactive 30+ days", lambda: _q(
        "SELECT u.id FROM users u WHERE u.blocked=0 AND EXISTS(SELECT 1 FROM orders o WHERE o.customer_id=u.id AND o.status='delivered') "
        "AND (SELECT MAX(created_at) FROM orders o WHERE o.customer_id=u.id)<?", (now() - 30 * _DAY,))),
    "top": ("Top 20 customers (90 days)", lambda: _q(
        "SELECT o.customer_id AS id FROM orders o JOIN users u ON u.id=o.customer_id WHERE o.status='delivered' AND o.delivered_at>=? "
        "AND u.blocked=0 GROUP BY o.customer_id ORDER BY SUM(o.total) DESC LIMIT 20", (now() - 90 * _DAY,))),
    "never": ("Joined but never ordered", lambda: _q(
        "SELECT u.id FROM users u WHERE u.blocked=0 AND u.created_at<? AND NOT EXISTS(SELECT 1 FROM orders o WHERE o.customer_id=u.id) "
        "AND u.id NOT IN (SELECT user_id FROM riders) AND u.id NOT IN (SELECT owner_id FROM shops)", (now() - _DAY,))),
}


def audience_name(aud):
    if aud == "me":
        return "Only me (test)"
    if aud.startswith("shop:"):
        s = db.get("shops", _sid(aud))
        return f"Customers of {s['name']}" if s else aud
    return AUDIENCES.get(aud, (aud,))[0]


def _sid(aud):
    try:
        return int(aud.split(":", 1)[1])
    except (IndexError, ValueError):
        return 0


def valid(aud):
    if aud in AUDIENCES or aud == "me":
        return True
    return aud.startswith("shop:") and bool(db.get("shops", _sid(aud)))


def audience_ids(aud, me):
    if aud == "me":
        return [me]
    if aud.startswith("shop:"):
        return _q("SELECT DISTINCT u.id FROM users u JOIN orders o ON o.customer_id=u.id WHERE o.shop_id=? AND u.blocked=0", (_sid(aud),))
    return AUDIENCES[aud][1]()


def run(bid, ids, text):
    ok = fail = 0
    for i, uid in enumerate(ids, 1):
        if notify.to_user(uid, text):
            ok += 1
        else:
            fail += 1
        if i % 15 == 0:
            db.update("broadcasts", "id", bid, ok=ok, fail=fail)
        time.sleep(0.04)
    db.update("broadcasts", "id", bid, ok=ok, fail=fail, status="done", done_at=now())


def launch(bid, ids, text, sync=False):
    safe = esc(text)
    if sync or os.environ.get("BROADCAST_SYNC") == "1":
        run(bid, ids, safe)
    else:
        threading.Thread(target=run, args=(bid, ids, safe), daemon=True).start()


def run_scheduled():
    """Called every cron tick: send announcements whose time has come (each exactly once)."""
    for b in db.q("SELECT * FROM broadcasts WHERE status='scheduled' AND scheduled_for<=? ORDER BY id LIMIT 3", (now(),)):
        if db.run("UPDATE broadcasts SET status='running' WHERE id=? AND status='scheduled'", (b["id"],)).rowcount != 1:
            continue
        try:
            ids = audience_ids(b["audience"], b["by_user"]) if valid(b["audience"]) else []
        except Exception:
            log.exception("scheduled broadcast %s audience failed", b["id"])
            ids = []
        db.update("broadcasts", "id", b["id"], total=len(ids))
        if not ids:
            db.update("broadcasts", "id", b["id"], status="done", done_at=now())
            continue
        launch(b["id"], ids, b["text"])
