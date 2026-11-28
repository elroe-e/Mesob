"""Rider / shop applications: accepting switch, caps and the waiting list.

A waiting applicant is a normal pending application with waitlisted_at > 0 (no new status values).
"""
from .. import db
from ..util import now

_T = {"rider": ("riders", "user_id"), "shop": ("shops", "id")}


def active_count(kind):
    t, _ = _T[kind]
    return db.val(f"SELECT COUNT(*) FROM {t} WHERE status IN ('active','suspended')", default=0)


def accepting(kind):
    if not int(db.setting(f"accept_{kind}s") or 0):
        return False
    cap = int(db.setting(f"{kind}_cap") or 0)
    return not (cap and active_count(kind) >= cap)


def stamp(kind):
    """waitlisted_at value for a brand-new application."""
    return 0 if accepting(kind) else now()


def waiting(kind):
    t, k = _T[kind]
    return db.q(f"SELECT * FROM {t} WHERE status='pending' AND waitlisted_at>0 ORDER BY waitlisted_at, {k}")


def position(kind, key):
    for i, r in enumerate(waiting(kind), 1):
        if r[_T[kind][1]] == key:
            return i
    return 0


def summary(kind):
    t, _ = _T[kind]
    return {"accepting": accepting(kind), "switch": bool(int(db.setting(f"accept_{kind}s") or 0)), "cap": int(db.setting(f"{kind}_cap") or 0),
            "active": active_count(kind), "waiting": len(waiting(kind)),
            "review": db.val(f"SELECT COUNT(*) FROM {t} WHERE status='pending' AND waitlisted_at=0", default=0)}


def promote(kind, n):
    """Move the first n waiting applicants into the normal review queue. Returns their keys."""
    t, k = _T[kind]
    ids = [r[k] for r in waiting(kind)[:max(0, n)]]
    for i in ids:
        db.run(f"UPDATE {t} SET waitlisted_at=0 WHERE {k}=?", (i,))
    return ids
