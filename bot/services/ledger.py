"""Who owes whom. Positive amounts for a shop/rider = we owe them; platform entries = our revenue/cost."""
from .. import db
from ..util import now


def add(party, party_id, order_id, amount, kind):
    if not amount:
        return
    db.insert("ledger", party=party, party_id=party_id, order_id=order_id, amount=int(amount),
              kind=kind, created_at=now())


def record_delivery(order):
    """Book the money split for a delivered order."""
    oid = order["id"]
    shop_share = order["subtotal"] - order["commission_amt"]
    add("shop", order["shop_id"], oid, shop_share, "order")
    if order["rider_id"]:
        add("rider", order["rider_id"], oid, order["rider_pay"], "delivery")
        add("rider", order["rider_id"], oid, order["tip"], "tip")
    add("platform", 0, oid, order["commission_amt"], "commission")
    add("platform", 0, oid, order["delivery_fee"] - order["rider_pay"], "delivery_margin")
    promo = db.get("promos", order["promo_code"], key="code") if order.get("promo_code") else None
    if promo and promo["shop_id"] and promo["shop_id"] == order["shop_id"]:
        add("shop", order["shop_id"], oid, -order["discount"], "shop_promo")  # shop-funded promo
    else:
        add("platform", 0, oid, -order["discount"], "discount")


def owed(party, party_id):
    return db.val("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE party=? AND party_id=? AND settled=0",
                  (party, party_id), default=0)


def unsettled():
    """[{party, party_id, name, amount}] for shops and riders we still owe."""
    rows = db.q("SELECT party, party_id, SUM(amount) AS amount FROM ledger "
                "WHERE settled=0 AND party IN ('shop','rider') GROUP BY party, party_id HAVING SUM(amount)<>0 "
                "ORDER BY party, party_id")
    for r in rows:
        if r["party"] == "shop":
            row = db.get("shops", r["party_id"])
            r["name"] = row["name"] if row else f"shop {r['party_id']}"
        else:
            row = db.get("riders", r["party_id"], key="user_id")
            r["name"] = row["name"] if row else f"rider {r['party_id']}"
    return rows


def settle(party, party_id, paid_by, note=""):
    amount = owed(party, party_id)
    if amount == 0:
        return 0
    sid = db.insert("settlements", party=party, party_id=party_id, amount=amount, note=note,
                    paid_by=paid_by, created_at=now())
    db.run("UPDATE ledger SET settled=1, settlement_id=? WHERE party=? AND party_id=? AND settled=0",
           (sid, party, party_id))
    db.audit(paid_by, "settle", f"{party}:{party_id} {amount}")
    return amount
