"""Wallet credit, loyalty points, referrals."""
from .. import db
from ..util import now, eat_dt, esc
from . import notify, ledger


def balance(uid):
    return db.val("SELECT wallet FROM users WHERE id=?", (uid,), default=0)


def points(uid):
    return db.val("SELECT points FROM users WHERE id=?", (uid,), default=0)


def credit(uid, amount, kind, ref=""):
    amount = int(amount)
    if amount <= 0:
        return
    db.run("UPDATE users SET wallet = wallet + ? WHERE id=?", (amount, uid))
    db.insert("wallet_tx", user_id=uid, amount=amount, unit="birr", kind=kind, ref=str(ref), created_at=now())


def debit(uid, amount, kind, ref=""):
    """Returns True if the full amount was debited."""
    amount = int(amount)
    if amount <= 0:
        return True
    cur = db.run("UPDATE users SET wallet = wallet - ? WHERE id=? AND wallet >= ?", (amount, uid, amount))
    if cur.rowcount == 0:
        return False
    db.insert("wallet_tx", user_id=uid, amount=-amount, unit="birr", kind=kind, ref=str(ref), created_at=now())
    return True


def add_points(uid, pts, kind, ref=""):
    pts = int(pts)
    if pts == 0:
        return
    db.run("UPDATE users SET points = MAX(0, points + ?) WHERE id=?", (pts, uid))
    db.insert("wallet_tx", user_id=uid, amount=pts, unit="pts", kind=kind, ref=str(ref), created_at=now())


def points_value_birr(pts):
    per = max(1, db.setting("points_per_birr"))
    return pts // per


def history(uid, limit=10):
    return db.q("SELECT * FROM wallet_tx WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))


# ---------------------------------------------------------------------------
# Referrals
# ---------------------------------------------------------------------------
def apply_referral(new_uid, code):
    """Called on /start ref_CODE for brand new users. Returns inviter id or 0."""
    user = db.get("users", new_uid)
    if not user or user["referred_by"]:
        return 0
    inviter = db.one("SELECT id FROM users WHERE ref_code=?", (code.upper(),))
    if not inviter or inviter["id"] == new_uid:
        return 0
    if db.val("SELECT COUNT(*) FROM orders WHERE customer_id=?", (new_uid,), default=0):
        return 0
    db.update("users", "id", new_uid, referred_by=inviter["id"])
    return inviter["id"]


def _month_start_ts():
    dt = eat_dt()
    first = dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int(first.timestamp())


def reward_referral_if_due(order):
    """Reward both sides after the friend's first delivered order (anti-abuse checks inside)."""
    uid = order["customer_id"]
    user = db.get("users", uid)
    if not user or not user["referred_by"] or user["ref_rewarded"]:
        return
    if db.val("SELECT COUNT(*) FROM orders WHERE customer_id=? AND status='delivered'", (uid,), default=0) != 1:
        return
    inviter = db.get("users", user["referred_by"])
    if not inviter or inviter["blocked"]:
        return
    if user["phone"] and inviter["phone"] and user["phone"] == inviter["phone"]:
        db.insert("flags", user_id=uid, kind="referral_same_phone", detail=f"inviter {inviter['id']}", created_at=now())
        return
    cap = db.setting("ref_monthly_cap")
    given = db.val("SELECT COUNT(*) FROM wallet_tx WHERE user_id=? AND kind='referral_inviter' AND created_at>=?",
                   (inviter["id"], _month_start_ts()), default=0)
    friend_amt, inviter_amt = db.setting("ref_friend_credit"), db.setting("ref_referrer_credit")
    db.update("users", "id", uid, ref_rewarded=1)
    if friend_amt:
        credit(uid, friend_amt, "referral_friend", ref=order["code"])
        ledger.add("platform", 0, order["id"], -friend_amt, "credit_issued")
        notify.key_to_user(uid, "ref_friend_reward", amount=friend_amt)
    if inviter_amt and given < cap:
        credit(inviter["id"], inviter_amt, "referral_inviter", ref=order["code"])
        ledger.add("platform", 0, order["id"], -inviter_amt, "credit_issued")
        notify.key_to_user(inviter["id"], "ref_inviter_reward", amount=inviter_amt, name=esc(user["name"]))
