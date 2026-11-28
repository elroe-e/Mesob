"""Small helpers: time (Ethiopia), Ethiopian calendar, distance, formatting."""
import html
import math
import random
import string
import time
from datetime import datetime, timedelta, timezone

from . import config

EAT = timezone(timedelta(hours=config.TZ_OFFSET_HOURS))


def now():
    return int(time.time())


def eat_dt(ts=None):
    return datetime.fromtimestamp(ts if ts is not None else now(), EAT)


def eat_date(ts=None):
    return eat_dt(ts).strftime("%Y-%m-%d")


def day_bounds(date_str):
    """(start_ts, end_ts) of an Ethiopia-time calendar day."""
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=EAT)
    start = int(d.timestamp())
    return start, start + 86400


def ts_from_eat(y, m, d, hh=0, mm=0):
    return int(datetime(y, m, d, hh, mm, tzinfo=EAT).timestamp())


def hm_to_min(hm, default=0):
    try:
        h, m = str(hm).split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return default


def min_to_hm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def valid_hm(text):
    try:
        h, m = text.strip().split(":")
        return 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        return False


def in_window(open_hm, close_hm, ts=None):
    """True if the Ethiopia-time clock is inside [open, close). Handles overnight windows."""
    dt = eat_dt(ts)
    cur = dt.hour * 60 + dt.minute
    o, c = hm_to_min(open_hm, 0), hm_to_min(close_hm, 1440)
    if o == c:
        return True
    if o < c:
        return o <= cur < c
    return cur >= o or cur < c


def haversine_km(lat1, lng1, lat2, lng2):
    if None in (lat1, lng1, lat2, lng2):
        return 0.0
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def maps_link(lat, lng):
    return f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"


def esc(text):
    return html.escape(str(text if text is not None else ""), quote=False)


def gen_code(n=6, alphabet=string.ascii_uppercase + string.digits):
    alphabet = alphabet.replace("O", "").replace("0", "").replace("I", "").replace("1", "")
    return "".join(random.choice(alphabet) for _ in range(n))


def gen_pin():
    return f"{random.randint(0, 9999):04d}"


def paginate(seq, page, per=6):
    page = max(0, int(page))
    total = len(seq)
    start = page * per
    chunk = seq[start:start + per]
    return chunk, page > 0, start + per < total


def to_int(text, default=None):
    try:
        return int(float(str(text).replace(",", "").strip()))
    except Exception:
        return default


# ----------------------------------------------------------------------------
# Ethiopian calendar + clock (display only)
# ----------------------------------------------------------------------------
ETH_MONTHS_AM = ["መስከረም", "ጥቅምት", "ህዳር", "ታህሳስ", "ጥር", "የካቲት", "መጋቢት",
                 "ሚያዝያ", "ግንቦት", "ሰኔ", "ሐምሌ", "ነሐሴ", "ጳጉሜ"]
ETH_MONTHS_EN = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit", "Megabit",
                 "Miazia", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"]


def _jdn_gregorian(y, m, d):
    a = (14 - m) // 12
    yy = y + 4800 - a
    mm = m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045


def gregorian_to_ethiopian(y, m, d):
    jdn = _jdn_gregorian(y, m, d)
    r = (jdn - 1723856) % 1461
    n = r % 365 + 365 * (r // 1460)
    year = 4 * ((jdn - 1723856) // 1461) + r // 365 - r // 1460
    month = n // 30 + 1
    day = n % 30 + 1
    return year, month, day


def eth_clock(dt):
    """Ethiopian 12-hour clock: 7:00 AM == 1:00 in the morning."""
    h = dt.hour
    eth_hour = (h - 6) % 12 or 12
    if 6 <= h < 12:
        period = "ጠዋት"
    elif 12 <= h < 18:
        period = "ቀን"
    elif 18 <= h < 24:
        period = "ማታ"
    else:
        period = "ሌሊት"
    return f"{eth_hour}:{dt.minute:02d} {period}"


def fmt_dt(ts, lang="en"):
    dt = eat_dt(ts)
    if lang == "am":
        y, m, d = gregorian_to_ethiopian(dt.year, dt.month, dt.day)
        return f"{ETH_MONTHS_AM[m - 1]} {d}, {y} · {eth_clock(dt)}"
    return dt.strftime("%b %d, %H:%M")


def fmt_date(ts, lang="en"):
    dt = eat_dt(ts)
    if lang == "am":
        y, m, d = gregorian_to_ethiopian(dt.year, dt.month, dt.day)
        return f"{ETH_MONTHS_AM[m - 1]} {d}, {y}"
    return dt.strftime("%b %d, %Y")


def money(n, lang="en"):
    n = int(round(n or 0))
    return f"{n:,} ብር" if lang == "am" else f"{n:,} birr"


def stars(avg, count, lang="en"):
    if not count:
        return "new" if lang != "am" else "አዲስ"
    return f"★{avg:.1f} ({count})"


def avg(total, count):
    return (total / count) if count else 0.0


def ceil5(x):
    return int(math.ceil(x / 5.0) * 5)
