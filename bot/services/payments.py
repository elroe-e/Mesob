"""Screenshot payments: submit, admin approve/reject, fraud checks."""
from .. import db
from ..i18n import t
from ..kb import btn, kb
from ..util import now, esc, money
from . import notify, orders

REJECT_REASONS = ["Screenshot is unclear", "Wrong amount", "Payment not received", "Other / please resend"]


def pending_count():
    return db.val("SELECT COUNT(*) FROM payments WHERE status='pending'", default=0)


def expected_amount(order, kind):
    return order["deposit_amount"] if kind == "order" else order["balance_due"]


def submit(order, user_id, file_id, unique_id, kind="order"):
    """Store a payment screenshot and send it to admins for review. Returns payment id."""
    amount = expected_amount(order, kind)
    dup = None
    if unique_id:
        dup = db.one("SELECT p.*, o.code FROM payments p JOIN orders o ON o.id=p.order_id "
                     "WHERE p.file_unique_id=? AND p.status IN ('approved','pending')", (unique_id,))
    pid = db.insert("payments", order_id=order["id"], user_id=user_id, kind=kind, amount=amount,
                    file_id=file_id, file_unique_id=unique_id or "", created_at=now())
    if kind == "order" and order["status"] in ("awaiting_payment",):
        orders.set_status(order["id"], "payment_review")
    shop = db.get("shops", order["shop_id"])
    cust = db.get("users", user_id)
    caption = (f"💳 <b>Payment #{pid}</b> for order #{order['code']} "
               f"({'deposit' if kind == 'order' and order['balance_due'] else 'balance' if kind == 'balance' else 'full'})\n"
               f"👤 {esc(cust['name'])} (id {user_id}) · 🏪 {esc(shop['name'])}\n"
               f"Expected: <b>{amount} birr</b>")
    if dup:
        caption += f"\n\n🚩 <b>Possible duplicate</b>: same image already used for order #{dup['code']}."
        db.insert("flags", user_id=user_id, kind="duplicate_screenshot",
                  detail=f"payment {pid} duplicates payment {dup['id']}", created_at=now())
    markup = kb([btn("✅ Approve", f"ad:pok:{pid}"), btn("❌ Reject", f"ad:prej:{pid}")])
    notify.admin_photo(file_id, caption, markup)
    return pid


def approve(pid, admin_id):
    """Returns 'ok' | 'handled' | 'gone'."""
    p = db.get("payments", pid)
    if not p:
        return "gone"
    cur = db.run("UPDATE payments SET status='approved', reviewer_id=?, reviewed_at=? WHERE id=? AND status='pending'",
                 (admin_id, now(), pid))
    if cur.rowcount == 0:
        return "handled"
    order = db.get("orders", p["order_id"])
    if order and order["status"] not in ("cancelled", "delivered"):
        if p["kind"] == "balance":
            orders.balance_paid(order["id"])
        else:
            orders.mark_paid(order["id"])
    db.audit(admin_id, "payment_approve", f"payment {pid}")
    return "ok"


def reject(pid, admin_id, reason):
    p = db.get("payments", pid)
    if not p:
        return "gone"
    cur = db.run("UPDATE payments SET status='rejected', reviewer_id=?, reviewed_at=?, reason=? "
                 "WHERE id=? AND status='pending'", (admin_id, now(), reason[:200], pid))
    if cur.rowcount == 0:
        return "handled"
    db.run("DELETE FROM payment_refs WHERE payment_id=?", (pid,))  # let the customer try again
    order = db.get("orders", p["order_id"])
    if order and order["status"] == "payment_review":
        orders.set_status(order["id"], "awaiting_payment")
    lang = notify.lang_of(p["user_id"])
    notify.push(p["user_id"], t(lang, "n_payment_rejected", code=order["code"], reason=esc(reason)),
                   kb([btn(t(lang, "btn_send_screenshot"), f"pay:go:{order['id']}:{p['kind']}")]))
    db.audit(admin_id, "payment_reject", f"payment {pid}: {reason}")
    return "ok"


# ---- automatic check by transaction ID / receipt link -----------------------------
def auto_enabled():
    return bool(db.setting("auto_pay"))


def _attempt(user_id, order_id, ref, result):
    db.insert("payment_attempts", user_id=user_id, order_id=order_id, ref=ref[:60], result=result, created_at=now())


def submit_ref(order, user_id, text, kind="order"):
    """Check a transaction ID/link. Returns {'code': ...}:
    ok (approved) | review (sent to a human) | off | slow_down | bad_ref | used | invalid | wrong_amount |
    wrong_receiver | too_old | not_completed."""
    from . import receipts
    if not auto_enabled():
        return {"code": "off"}
    if db.val("SELECT COUNT(*) FROM payment_attempts WHERE user_id=? AND created_at>?", (user_id, now() - 1800), default=0) >= 6:
        return {"code": "slow_down"}
    det = receipts.detect(text)
    if not det:
        _attempt(user_id, order["id"], text or "", "bad_ref")
        return {"code": "bad_ref"}
    provider, ref, _url = det
    amount = expected_amount(order, kind)
    if db.one("SELECT 1 AS x FROM payment_refs WHERE ref=?", (ref,)):
        _attempt(user_id, order["id"], ref, "used")
        db.insert("flags", user_id=user_id, kind="reused_receipt", detail=f"order {order['code']} tried receipt {ref}",
                  created_at=now())
        return {"code": "used"}
    if amount > db.setting("auto_pay_max"):
        res = {"code": "unreadable", "detail": "Above the automatic limit"}
    else:
        res = receipts.verify(text, amount)
    code = res["code"]
    _attempt(user_id, order["id"], ref, code)
    if code in ("ok", "unreadable"):
        pid = db.insert("payments", order_id=order["id"], user_id=user_id, kind=kind, amount=amount, file_id="",
                        file_unique_id="", txn_ref=ref, method="auto" if code == "ok" else "ref",
                        note=(res.get("detail") or "")[:120], created_at=now())
        try:
            db.insert("payment_refs", ref=ref, payment_id=pid, order_id=order["id"], created_at=now())
        except Exception:  # raced with another request using the same receipt
            db.update("payments", "id", pid, status="rejected", reason="receipt already used")
            return {"code": "used"}
        if code == "ok":
            approve(pid, 0)
            db.audit(0, "payment_auto", f"payment {pid} {provider} {ref} {res.get('amount')}")
            return {"code": "ok", "payment": pid}
        if kind == "order" and order["status"] == "awaiting_payment":
            orders.set_status(order["id"], "payment_review")
        shop = db.get("shops", order["shop_id"])
        cust = db.get("users", user_id)
        notify.admins(f"💳 <b>Payment #{pid}</b> for order #{order['code']} — receipt <code>{esc(ref)}</code> "
                      f"({provider}) could not be checked automatically.\n"
                      f"👤 {esc(cust['name'])} · 🏪 {esc(shop['name'])} · Expected <b>{amount} birr</b>\n"
                      "Please check it yourself.",
                      kb([btn("✅ Approve", f"ad:pok:{pid}"), btn("❌ Reject", f"ad:prej:{pid}")]))
        return {"code": "review", "payment": pid}
    return {"code": code}
