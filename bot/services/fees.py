"""Delivery distance and fee."""
from .. import db
from ..util import haversine_km, ceil5


def distance_km(shop, lat, lng):
    """Estimated road distance in km (straight line x road factor)."""
    if shop is None or shop.get("lat") is None or lat is None:
        return 0.0
    return round(haversine_km(shop["lat"], shop["lng"], lat, lng) * db.setting("road_factor"), 2)


def zone_for(lat, lng):
    """Most specific (smallest radius) active zone containing the point, or None."""
    if lat is None or lng is None:
        return None
    best = None
    for z in db.q("SELECT * FROM zones WHERE active=1"):
        if haversine_km(z["lat"], z["lng"], lat, lng) <= z["radius_km"] and (best is None or z["radius_km"] < best["radius_km"]):
            best = z
    return best


def is_peak(ts=None):
    from ..util import eat_dt
    if (db.setting("peak_multiplier") or 1.0) <= 1.0:
        return False
    h = eat_dt(ts).hour
    return any(db.setting(a) <= h < db.setting(b) for a, b in (("peak1_from", "peak1_to"), ("peak2_from", "peak2_to")))


def fee_info(dist_km, lat=None, lng=None, ts=None):
    """{fee, zone, peak}: distance fee, zone flat/extra, then peak multiplier."""
    fee = max(db.setting("base_fee") + db.setting("per_km_fee") * dist_km, db.setting("min_fee"))
    z = zone_for(lat, lng)
    if z:
        if z["flat_fee"] > 0:
            fee = z["flat_fee"]
        fee += z["extra_fee"]
    fee *= db.setting("surge_multiplier")
    peak = is_peak(ts)
    if peak:
        fee *= db.setting("peak_multiplier")
    return {"fee": ceil5(fee), "zone": z["name"] if z else "", "peak": peak}


def delivery_fee(dist_km, lat=None, lng=None, ts=None):
    return fee_info(dist_km, lat, lng, ts)["fee"]


def in_range(dist_km):
    return dist_km <= db.setting("max_delivery_km")


def eta_minutes(dist_km):
    """Rough ride time used to promise delivery times."""
    return 8 + int(dist_km * 4)
