"""Saved delivery places, rider earnings and live-tracking helpers for the Mini App."""
from datetime import timedelta

from flask import g, jsonify

from . import db
from .miniapp import auth, bp, body
from .services import ledger
from .util import eat_date, day_bounds, fmt_dt, haversine_km, now

MAX_PLACES = 5
SPEED_KMH = {"Bicycle": 12, "Bajaj": 18, "Car": 22, "Motorbike": 24}


# ---------------------------------------------------------------- saved places
def places_of(uid):
    return [{"id": a["id"], "label": a["label"], "lat": a["lat"], "lng": a["lng"], "landmark": a["landmark"] or ""}
            for a in db.q("SELECT * FROM addresses WHERE user_id=? ORDER BY id LIMIT ?", (uid, MAX_PLACES))]


@bp.route("/api/places", methods=["POST"])
@auth
def api_places():
    return jsonify(places=places_of(g.uid))


@bp.route("/api/places/save", methods=["POST"])
@auth
def api_places_save():
    d = body()
    label = " ".join(str(d.get("label") or "").split())[:20]
    try:
        lat, lng = float(d.get("lat")), float(d.get("lng"))
    except (TypeError, ValueError):
        return jsonify(code="bad_input")
    if not label or not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return jsonify(code="bad_input")
    land = str(d.get("landmark") or "").strip()[:150]
    old = db.one("SELECT id FROM addresses WHERE user_id=? AND lower(label)=lower(?)", (g.uid, label))
    if old:
        db.run("UPDATE addresses SET lat=?, lng=?, landmark=?, label=? WHERE id=?", (lat, lng, land, label, old["id"]))
    elif db.val("SELECT COUNT(*) FROM addresses WHERE user_id=?", (g.uid,), default=0) >= MAX_PLACES:
        return jsonify(code="limit")
    else:
        db.insert("addresses", user_id=g.uid, label=label, lat=lat, lng=lng, landmark=land)
    return jsonify(code="ok", places=places_of(g.uid))


@bp.route("/api/places/<int:pid>/delete", methods=["POST"])
@auth
def api_places_delete(pid):
    db.run("DELETE FROM addresses WHERE id=? AND user_id=?", (pid, g.uid))
    return jsonify(code="ok", places=places_of(g.uid))


# ---------------------------------------------------------------- live tracking
def track_info(order):
    """Where the rider is and a rough ETA, only while the order is on the way. None otherwise."""
    if order["status"] != "picked_up" or not order["rider_id"]:
        return None
    r = db.get("riders", order["rider_id"], key="user_id")
    if not r or r["lat"] is None or now() - (r["loc_at"] or 0) > 900:
        return {"known": False}
    km = haversine_km(r["lat"], r["lng"], order["lat"], order["lng"])
    speed = SPEED_KMH.get(r["vehicle"], 20)
    return {"known": True, "lat": round(r["lat"], 5), "lng": round(r["lng"], 5), "km": round(km, 1),
            "eta_min": max(1, int(round(km * 1.3 / speed * 60)) + 1), "age": now() - r["loc_at"],
            "dest": {"lat": order["lat"], "lng": order["lng"]}}


# ---------------------------------------------------------------- rider earnings
@bp.route("/api/rd/earnings", methods=["POST"])
@auth
def rd_earnings():
    r = db.get("riders", g.uid, key="user_id")
    if not r or r["status"] not in ("active", "suspended"):
        return jsonify(error="forbidden"), 403
    today = eat_date()
    d0 = day_bounds(today)[0]
    rows = db.q("SELECT delivered_at, rider_pay, tip FROM orders WHERE rider_id=? AND status='delivered' AND delivered_at>=? ORDER BY delivered_at",
                (g.uid, d0 - 29 * 86400))
    days = {}
    for o in rows:
        k = eat_date(o["delivered_at"])
        e = days.setdefault(k, {"n": 0, "pay": 0, "tips": 0})
        e["n"] += 1
        e["pay"] += o["rider_pay"]
        e["tips"] += o["tip"]

    def span(n):
        keys = [(day_bounds(today)[0] - i * 86400) for i in range(n)]
        ks = {eat_date(k) for k in keys}
        t = {"n": 0, "pay": 0, "tips": 0}
        for k, v in days.items():
            if k in ks:
                for f in t:
                    t[f] += v[f]
        t["total"] = t["pay"] + t["tips"]
        return t
    daily = [{"date": k, "n": days[k]["n"], "total": days[k]["pay"] + days[k]["tips"], "tips": days[k]["tips"]}
             for k in sorted(days, reverse=True)[:14]]
    pays = db.q("SELECT amount, note, created_at FROM settlements WHERE party='rider' AND party_id=? ORDER BY id DESC LIMIT 15", (g.uid,))
    return jsonify(today=span(1), week=span(7), month=span(30), daily=daily, owed=ledger.owed("rider", g.uid),
                   delivered=r["delivered"], payouts=[{"amount": p["amount"], "note": p["note"] or "", "at": fmt_dt(p["created_at"])} for p in pays])


# ---------------------------------------------------------------- shop sales report
@bp.route("/api/mg/shop/<int:sid>/insights", methods=["POST"])
@auth
def mg_shop_insights(sid):
    from .core import shop_role
    from .miniapp_manage import is_admin
    from .util import eat_dt
    s = db.get("shops", sid)
    if not s or not (shop_role(g.uid, sid) == "owner" or is_admin()):
        return jsonify(error="forbidden"), 403
    days = 7 if body().get("days") != 30 else 30
    since = day_bounds(eat_date())[0] - (days - 1) * 86400
    orders = db.q("SELECT id, customer_id, subtotal, commission_amt, delivered_at, discount FROM orders "
                  "WHERE shop_id=? AND status='delivered' AND delivered_at>=? ORDER BY delivered_at", (sid, since))
    cancelled = db.val("SELECT COUNT(*) FROM orders WHERE shop_id=? AND status='cancelled' AND cancelled_at>=?", (sid, since), default=0)
    sales = sum(o["subtotal"] for o in orders)
    comm = sum(o["commission_amt"] for o in orders)
    by_day, hours = {}, [0] * 24
    for o in orders:
        k = eat_date(o["delivered_at"])
        e = by_day.setdefault(k, {"n": 0, "sales": 0})
        e["n"] += 1
        e["sales"] += o["subtotal"]
        hours[eat_dt(o["delivered_at"]).hour] += 1
    cust = {}
    for o in orders:
        cust[o["customer_id"]] = cust.get(o["customer_id"], 0) + 1
    ids = [o["id"] for o in orders]
    top = []
    if ids:
        ph = ",".join("?" * len(ids))
        top = [{"name": r["name"], "qty": r["qty"], "sales": r["sales"]} for r in db.q(
            f"SELECT name, SUM(qty) AS qty, SUM(qty*unit_price) AS sales FROM order_items WHERE order_id IN ({ph}) "
            "GROUP BY item_id, name ORDER BY qty DESC, sales DESC LIMIT 8", tuple(ids))]
    peak = max(range(24), key=lambda i: hours[i]) if orders else None
    return jsonify(days=days, orders=len(orders), cancelled=cancelled, sales=sales, commission=comm, net=sales - comm,
                   avg=int(sales / len(orders)) if orders else 0, customers=len(cust), repeat=sum(1 for v in cust.values() if v > 1),
                   daily=[{"date": k, "n": v["n"], "sales": v["sales"]} for k, v in sorted(by_day.items(), reverse=True)],
                   hours=hours, peak=peak, top=top, rating=round(s["rating_sum"] / s["rating_count"], 1) if s["rating_count"] else 0,
                   rating_count=s["rating_count"])
