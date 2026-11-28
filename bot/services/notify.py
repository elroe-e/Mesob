"""Sending messages to people (customers, shop teams, riders, admins) safely."""
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from .. import db, runtime
from ..i18n import t
from ..tg import FakeTg, TgError

log = logging.getLogger("bot.notify")


_lanes = []
_lane_lock = threading.Lock()


def _lane(uid):
    """One single-threaded lane per (uid % 3): messages to the same person stay in order, none can block the web worker."""
    with _lane_lock:
        if not _lanes:
            _lanes.extend(ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"notify{i}") for i in range(3))
    return _lanes[int(uid) % 3]


def _background_ok():
    return not isinstance(runtime.get_tg(), FakeTg) and os.getenv("NOTIFY_SYNC", "1" if os.getenv("VERCEL") else "0") != "1"  # serverless freezes background threads


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:  # noqa
        log.exception("background notify failed")


def push(uid, text, kb=None):
    """Fire-and-forget version of to_user (use when the caller does not need the message id)."""
    if not _background_ok():
        return to_user(uid, text, kb)
    _lane(uid).submit(_safe, to_user, uid, text, kb)


def push_photo(uid, file_id, caption, kb=None):
    if not _background_ok():
        return photo_to(uid, file_id, caption, kb)
    _lane(uid).submit(_safe, photo_to, uid, file_id, caption, kb)


def to_user(uid, text, kb=None):
    try:
        return runtime.get_tg().send_message(uid, text, kb)
    except TgError as e:
        log.warning("notify %s failed: %s", uid, e)
        return None


def photo_to(uid, file_id, caption, kb=None):
    try:
        return runtime.get_tg().send_photo(uid, file_id, caption, kb)
    except TgError as e:
        log.warning("photo to %s failed: %s", uid, e)
        return to_user(uid, caption, kb)


def lang_of(uid):
    row = db.get("users", uid)
    return (row or {}).get("lang") or "en"


def key_to_user(uid, key, kb=None, **kw):
    return to_user(uid, t(lang_of(uid), key, **kw), kb)


def admin_ids():
    return [r["id"] for r in db.q("SELECT id FROM users WHERE is_admin=1")]


def admins(text, kb=None):
    for aid in admin_ids():
        to_user(aid, text, kb)


def push_admins(text, kb=None):
    """Background version of admins(): never slows the caller down."""
    for aid in admin_ids():
        push(aid, text, kb)


def admin_photo(file_id, caption, kb=None):
    for aid in admin_ids():
        photo_to(aid, file_id, caption, kb)


def shop_team(shop_id, owner_only=False):
    shop = db.get("shops", shop_id)
    if not shop:
        return []
    ids = [shop["owner_id"]] if shop["owner_id"] else []
    if not owner_only:
        ids += [r["user_id"] for r in db.q("SELECT user_id FROM shop_staff WHERE shop_id=?", (shop_id,))]
    return list(dict.fromkeys(i for i in ids if i))


def shop(shop_id, text, kb=None, owner_only=False):
    sent = 0
    for uid in shop_team(shop_id, owner_only):
        if to_user(uid, text, kb):
            sent += 1
    return sent
