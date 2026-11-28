"""Reports: shop sales, rider earnings, admin dashboard, profit, CSV exports."""
import csv
import io

from .. import db
from ..util import now, eat_date, day_bounds, esc, avg, fmt_dt
from . import ledger, payments

ACTIVE = ("awaiting_payment", "payment_review", "awaiting_shop", "preparing", "awaiting_balance", "ready", "picked_up")


def _since(days):
    start, _ = day_bounds(eat_date())
    return start - (days - 1) * 86400


def shop_report(shop_id, days=1):
    since = _since(days)
    shop = db.get("shops", shop_id)
    rows = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal),0) AS gross, COALESCE(SUM(commission_amt),0) AS comm "
                  "FROM orders WHERE shop_id=? AND status='delivered' AND delivered_at>=?", (shop_id, since))
    cancelled = db.val("SELECT COUNT(*) FROM orders WHERE shop_id=? AND status='cancelled' AND created_at>=?",
                       (shop_id, since), default=0)
    best = db.q("SELECT oi.name, SUM(oi.qty) AS q FROM order_items oi JOIN orders o ON o.id=oi.order_id "
                "WHERE o.shop_id=? AND o.status='delivered' AND o.delivered_at>=? GROUP BY oi.name "
                "ORDER BY q DESC LIMIT 5", (shop_id, since))
    peaks = db.q("SELECT strftime('%H', created_at+10800, 'unixepoch') AS h, COUNT(*) AS n FROM orders "
                 "WHERE shop_id=? AND status<>'cancelled' AND created_at>=? GROUP BY h ORDER BY n DESC LIMIT 3",
                 (shop_id, since))
    lines = [f"📊 <b>{esc(shop['name'])}</b> · last {days} day(s)",
             f"Delivered orders: <b>{rows['n']}</b>   Cancelled: {cancelled}",
             f"Sales: <b>{rows['gross']}</b> birr   Commission: {rows['comm']}",
             f"Your earnings: <b>{rows['gross'] - rows['comm']}</b> birr",
             f"Rating: ★{avg(shop['rating_sum'], shop['rating_count']):.1f} ({shop['rating_count']})"]
    if best:
        lines.append("\n🏆 Best sellers:")
        lines += [f"  {i + 1}. {esc(b['name'])} × {b['q']}" for i, b in enumerate(best)]
    if peaks:
        lines.append("\n⏰ Peak hours: " + ", ".join(f"{p['h']}:00 ({p['n']})" for p in peaks))
    owed = ledger.owed("shop", shop_id)
    lines.append(f"\n💰 Platform owes you: <b>{owed}</b> birr")
    return "\n".join(lines)


def rider_score(r):
    """0-100: rating (40%), acceptance (30%), on-time (30%)."""
    rating = (avg(r["rating_sum"], r["rating_count"]) / 5.0) if r["rating_count"] else 0.8
    offers = r["accepted"] + r["declined"]
    acceptance = (r["accepted"] / offers) if offers else 1.0
    on_time = 1 - (r["late_count"] / r["delivered"]) if r["delivered"] else 1.0
    return int(round(100 * (0.4 * rating + 0.3 * acceptance + 0.3 * max(0, on_time))))


def rider_report(rider_uid):
    r = db.get("riders", rider_uid, key="user_id")
    today = _since(1)
    week = _since(7)

    def earn(since):
        row = db.one("SELECT COUNT(DISTINCT order_id) AS n, COALESCE(SUM(amount),0) AS amt FROM ledger "
                     "WHERE party='rider' AND party_id=? AND created_at>=?", (rider_uid, since))
        return row["n"], row["amt"]
    tn, ta = earn(today)
    wn, wa = earn(week)
    owed = ledger.owed("rider", rider_uid)
    return "\n".join([
        f"💵 <b>Earnings · {esc(r['name'])}</b>",
        f"Today: <b>{ta}</b> birr ({tn} deliveries)",
        f"Last 7 days: <b>{wa}</b> birr ({wn} deliveries)",
        f"Waiting for payout: <b>{owed}</b> birr",
        "",
        f"⭐ Rating: {avg(r['rating_sum'], r['rating_count']):.1f} ({r['rating_count']})",
        f"📈 Performance score: <b>{rider_score(r)}/100</b>",
        f"Delivered: {r['delivered']} · Late: {r['late_count']} · Accepted/declined: {r['accepted']}/{r['declined']}"])


def dashboard():
    counts = {s: c for s, c in ((r["status"], r["n"]) for r in db.q(
        "SELECT status, COUNT(*) AS n FROM orders WHERE status IN (%s) GROUP BY status" % ",".join("?" * len(ACTIVE)), ACTIVE))}
    start, end = day_bounds(eat_date())
    today = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal+delivery_fee-discount),0) AS gmv, "
                   "COALESCE(SUM(commission_amt),0) AS comm FROM orders WHERE status='delivered' AND delivered_at>=? "
                   "AND delivered_at<?", (start, end))
    late = db.val("SELECT COUNT(*) FROM orders WHERE status IN ('preparing','ready','picked_up') AND promised_at>0 "
                  "AND promised_at+?<?", (db.setting("late_grace_min") * 60, now()), default=0)
    riders_online = db.val("SELECT COUNT(*) FROM riders WHERE status='active' AND online=1", default=0)
    riders_total = db.val("SELECT COUNT(*) FROM riders WHERE status='active'", default=0)
    pend_pay = payments.pending_count()
    pend_shops = db.val("SELECT COUNT(*) FROM shops WHERE status='pending'", default=0)
    pend_riders = db.val("SELECT COUNT(*) FROM riders WHERE status='pending'", default=0)
    tickets = db.val("SELECT COUNT(*) FROM tickets WHERE status='open'", default=0)
    flags = db.val("SELECT COUNT(*) FROM flags WHERE resolved=0", default=0)
    active = sum(counts.values())
    names = {"awaiting_payment": "awaiting payment", "payment_review": "payment review",
             "awaiting_shop": "awaiting shop", "preparing": "preparing", "awaiting_balance": "awaiting balance",
             "ready": "ready", "picked_up": "on the way"}
    lines = ["📊 <b>Dashboard</b>", "",
             f"Active orders: <b>{active}</b>" + (f"  (⏰ late: {late})" if late else "")]
    lines += [f"   · {names[s]}: {counts[s]}" for s in ACTIVE if counts.get(s)]
    lines += ["",
              f"Riders online: <b>{riders_online}</b>/{riders_total}",
              f"Today: <b>{today['n']}</b> delivered · sales {today['gmv']} birr · commission {today['comm']}",
              "",
              f"💳 Payments to review: <b>{pend_pay}</b>",
              f"🏪 Shop applications: {pend_shops} · 🛵 Rider applications: {pend_riders}",
              f"🎫 Open tickets: {tickets} · 🚩 Open flags: {flags}"]
    return "\n".join(lines)


def profit(days=7):
    since = _since(days)
    kinds = db.q("SELECT kind, COALESCE(SUM(amount),0) AS amt FROM ledger WHERE party='platform' AND created_at>=? "
                 "GROUP BY kind", (since,))
    k = {r["kind"]: r["amt"] for r in kinds}
    o = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(subtotal),0) AS sales, COALESCE(SUM(delivery_fee),0) AS fees "
               "FROM orders WHERE status='delivered' AND delivered_at>=?", (since,))
    net = sum(k.values())
    return "\n".join([
        f"📈 <b>Profit · last {days} day(s)</b>",
        f"Delivered orders: <b>{o['n']}</b>  ·  Food sales: {o['sales']}  ·  Delivery fees: {o['fees']}",
        "",
        f"Commission: {k.get('commission', 0)}",
        f"Delivery margin (fee − rider pay): {k.get('delivery_margin', 0)}",
        f"Discounts given: {k.get('discount', 0)}",
        f"Credits issued (referrals): {k.get('credit_issued', 0)}",
        f"<b>Net platform income: {net} birr</b>"])


def settlement_text():
    rows = ledger.unsettled()
    if not rows:
        return "✅ Nothing to settle right now."
    shops = [r for r in rows if r["party"] == "shop"]
    riders = [r for r in rows if r["party"] == "rider"]
    lines = ["💸 <b>Weekly settlement: what you owe</b>"]
    if shops:
        lines.append("\n🏪 Shops")
        lines += [f"  {esc(r['name'])}: <b>{r['amount']}</b> birr" for r in shops]
    if riders:
        lines.append("\n🛵 Riders")
        lines += [f"  {esc(r['name'])}: <b>{r['amount']}</b> birr" for r in riders]
    lines.append(f"\nTotal: <b>{sum(r['amount'] for r in rows)}</b> birr")
    return "\n".join(lines)


def nightly_text():
    return dashboard() + "\n\n" + profit(1)


# ----------------------------------------------------------------------------
# CSV
# ----------------------------------------------------------------------------
def _csv(headers, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def csv_orders(days=30):
    since = _since(days)
    rows = db.q("SELECT o.code, o.created_at, s.name AS shop, o.customer_id, o.rider_id, o.status, o.subtotal, "
                "o.delivery_fee, o.discount, o.tip, o.total, o.commission_amt, o.rider_pay, o.promo_code "
                "FROM orders o JOIN shops s ON s.id=o.shop_id WHERE o.created_at>=? ORDER BY o.id", (since,))
    return _csv(["code", "created", "shop", "customer", "rider", "status", "subtotal", "delivery_fee", "discount",
                 "tip", "total", "commission", "rider_pay", "promo"],
                [[r["code"], fmt_dt(r["created_at"]), r["shop"], r["customer_id"], r["rider_id"], r["status"],
                  r["subtotal"], r["delivery_fee"], r["discount"], r["tip"], r["total"], r["commission_amt"],
                  r["rider_pay"], r["promo_code"]] for r in rows])


def csv_ledger():
    rows = db.q("SELECT * FROM ledger ORDER BY id")
    return _csv(["id", "party", "party_id", "order_id", "amount", "kind", "settled", "created"],
                [[r["id"], r["party"], r["party_id"], r["order_id"], r["amount"], r["kind"], r["settled"],
                  fmt_dt(r["created_at"])] for r in rows])


def csv_users():
    rows = db.q("SELECT id, name, username, phone, lang, wallet, points, blocked, created_at FROM users ORDER BY id")
    return _csv(["id", "name", "username", "phone", "lang", "wallet", "points", "blocked", "joined"],
                [[r["id"], r["name"], r["username"], r["phone"], r["lang"], r["wallet"], r["points"], r["blocked"],
                  fmt_dt(r["created_at"] or 0)] for r in rows])
