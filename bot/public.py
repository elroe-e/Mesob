"""Public, sign-in-free pages: shop list and menus. Shareable and readable by search engines."""
from html import escape as h

from flask import Blueprint, Response, abort, redirect, request

from . import config, db
from .services import ratings, stock

pub = Blueprint("public", __name__)

CSS = """:root{--ink:#1b1714;--accent:#e8590c;--hint:#847d75;--line:rgba(23,20,18,.08);--r-s:12px;--r:16px;--r-l:24px}
*{box-sizing:border-box}body{margin:0;font:16px/1.45 "Inter",system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f7f5f2;color:#171412;letter-spacing:-.011em;-webkit-font-smoothing:antialiased}
header{background:rgba(255,255,255,.88);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);padding:12px 16px;box-shadow:0 1px 0 var(--line);position:sticky;top:0;z-index:2;display:flex;gap:10px;align-items:center}
.wm{display:inline-flex;align-items:center;gap:9px;font-weight:800;font-size:20px;letter-spacing:-.035em;color:var(--ink);flex:1}.wm svg{width:30px;height:30px}.wm em{font-style:normal;color:var(--accent)}
a{color:inherit;text-decoration:none}.btn{display:inline-block;background:var(--accent);color:#fff;border-radius:var(--r-s);padding:11px 18px;font-weight:650;box-shadow:0 10px 22px -12px rgba(232,89,12,.65)}
main{max-width:720px;margin:0 auto;padding:12px}.card{background:#fff;border:1px solid var(--line);border-radius:var(--r-l);padding:14px;margin:10px 0;display:flex;gap:12px;align-items:center;box-shadow:0 8px 24px -16px rgba(23,20,18,.18)}
.card img{width:72px;height:72px;border-radius:var(--r);object-fit:cover;background:linear-gradient(145deg,#f4eee7,#e8ddd0)}.grow{flex:1;min-width:0}.sub{color:var(--hint);font-size:14px}
.pill{font-size:12px;font-weight:700;padding:2px 9px;border-radius:99px;background:rgba(47,158,68,.13);color:#2f9e44}.pill.off{background:rgba(217,54,54,.11);color:#d93636}
h2{margin:20px 4px 6px;font-size:12px;color:var(--hint);text-transform:uppercase;letter-spacing:.09em}.price{font-weight:700;white-space:nowrap}
.cats{display:flex;gap:8px;overflow-x:auto;padding:4px 0 8px}.cats a{background:#fff;border-radius:99px;padding:7px 14px;white-space:nowrap;border:1px solid var(--line);font-weight:600;font-size:14px}
.cats a.on{background:var(--ink);color:#fff;border-color:var(--ink)}footer{text-align:center;color:var(--hint);font-size:13px;padding:24px}"""
# Logo: a mesob (woven basket table) with delivery speed lines
MARK = ('<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="#e8590c"/><g transform="translate(2 0)" fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.4"><path d="M10.5 14.5a6.5 6 0 0 1 13 0"/><path d="M17 8.5v-1"/><path d="M9 14.5h16"/><path d="M11 14.8l4.6 4.4-3.6 4.8h10l-3.6-4.8 4.6-4.4"/><path d="M3.5 13h3M3.5 18h3" stroke-opacity=".75" stroke-width="2"/></g></svg>')


def wordmark():
    parts = config.BRAND.split()
    last = parts.pop() if parts else config.BRAND
    return f'<span class="wm">{MARK}<span>{h(" ".join(parts) + " " if parts else "")}<em>{h(last)}</em></span></span>'


@pub.route("/logo.svg")
@pub.route("/favicon.svg")
def logo():
    r = Response(MARK.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" '), mimetype="image/svg+xml")
    r.headers["Cache-Control"] = "public, max-age=86400"
    return r


def _page(title, desc, body, og_img=""):
    brand = h(config.BRAND)
    url = h(config.BASE_URL + request.path)
    img = f'<meta property="og:image" content="{h(config.BASE_URL + og_img)}">' if og_img else ""
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{h(title)}</title><meta name="description" content="{h(desc[:160])}"><meta property="og:title" content="{h(title)}">'
            f'<meta property="og:description" content="{h(desc[:160])}"><meta property="og:type" content="website"><meta property="og:url" content="{url}">{img}'
            f'<link rel="canonical" href="{url}"><link rel="icon" href="/logo.svg" type="image/svg+xml"><meta name="theme-color" content="#e8590c"><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet"><style>{CSS}</style></head><body><header><a href="/shops" style="flex:1">{wordmark()}</a>'
            f'<a class="btn" href="/app">Order</a></header><main>{body}</main><footer><a href="/terms">Terms</a> · <a href="/privacy">Privacy</a><br>{brand}</footer></body></html>')
    r = Response(html, mimetype="text/html")
    r.headers["Cache-Control"] = "public, max-age=60"
    return r


def _img(fid):
    return f'<img src="/api/photo/{h(fid)}" alt="" loading="lazy">' if fid else '<img alt="" src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==">'


@pub.route("/")
def home():
    return redirect("/shops", code=302)


@pub.route("/shops")
def shops():
    cats = db.q("SELECT * FROM shop_categories ORDER BY sort")
    try:
        cid = int(request.args.get("c", 0))
    except ValueError:
        cid = 0
    sql, args = "SELECT * FROM shops WHERE status='active'", []
    if cid:
        sql += " AND category_id=?"
        args.append(cid)
    rows = db.q(sql, tuple(args))
    rows.sort(key=lambda s: (not s["featured"], not stock.shop_state(s)[0], -ratings.shop_avg(s), s["name"].lower()))
    tabs = '<a href="/shops" class="%s">All</a>' % ("" if cid else "on") + "".join(
        f'<a href="/shops?c={c["id"]}" class="{"on" if c["id"] == cid else ""}">{h(c["name_en"])}</a>' for c in cats)
    cards = "".join(
        f'<a class="card" href="/s/{s["id"]}">{_img(s["logo_file_id"])}<div class="grow"><b>{h(s["name"])}</b>'
        f'<div class="sub">{h((s["description"] or "")[:80])}</div><div class="sub">Open {h(s["open_time"])}–{h(s["close_time"])}'
        f'{" · ★ %.1f" % ratings.shop_avg(s) if s["rating_count"] else ""}</div></div>'
        f'<span class="pill {"" if stock.shop_state(s)[0] else "off"}">{"Open" if stock.shop_state(s)[0] else "Closed"}</span></a>' for s in rows)
    return _page(f"{config.BRAND}: order from local shops", "Order food, cakes, drinks and more from local shops, delivered to your door.",
                 f'<div class="cats">{tabs}</div>{cards or "<p class=sub>No shops here yet.</p>"}')


@pub.route("/s/<int:sid>")
def shop(sid):
    s = db.get("shops", sid)
    if not s or s["status"] != "active":
        abort(404)
    ok, _ = stock.shop_state(s)
    items = db.q("SELECT * FROM items WHERE shop_id=? AND deleted=0 ORDER BY id", (sid,))
    secs = db.q("SELECT * FROM menu_sections WHERE shop_id=? ORDER BY sort, id", (sid,))
    out = [f'<div class="card">{_img(s["logo_file_id"])}<div class="grow"><b style="font-size:20px">{h(s["name"])}</b>'
           f'<div class="sub">{h(s["description"] or "")}</div><div class="sub">Open {h(s["open_time"])}–{h(s["close_time"])}'
           f'{" · ★ %.1f (%d)" % (ratings.shop_avg(s), s["rating_count"]) if s["rating_count"] else ""}</div></div>'
           f'<span class="pill {"" if ok else "off"}">{"Open" if ok else "Closed"}</span></div>'
           f'<p><a class="btn" href="/app?shop={sid}">Order from {h(s["name"])}</a></p>']

    def block(title, its):
        if not its:
            return
        if title:
            out.append(f"<h2>{h(title)}</h2>")
        for i in its:
            av = stock.item_state(i)[0]
            out.append(f'<div class="card" style="{"" if av else "opacity:.55"}">{_img(i["photo_file_id"])}<div class="grow"><b>{h(i["name"])}</b>'
                       f'<div class="sub">{h((i["description"] or "")[:100])}</div></div><span class="price">{i["price"]} birr</span></div>')
    for sec in secs:
        block(sec["name"], [i for i in items if i["section_id"] == sec["id"]])
    block("Menu" if secs else "", [i for i in items if i["section_id"] not in {x["id"] for x in secs}])
    desc = f'{s["name"]}: menu and prices. ' + (s["description"] or "Order online for delivery.")
    return _page(f'{s["name"]} | {config.BRAND}', desc, "".join(out), og_img=f'/api/photo/{s["logo_file_id"]}' if s["logo_file_id"] else "")


@pub.route("/robots.txt")
def robots():
    return Response(f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /app\nSitemap: {config.BASE_URL}/sitemap.xml\n", mimetype="text/plain")


@pub.route("/sitemap.xml")
def sitemap():
    urls = [f"{config.BASE_URL}/shops", f"{config.BASE_URL}/terms", f"{config.BASE_URL}/privacy"] + [f"{config.BASE_URL}/s/{s['id']}" for s in db.q("SELECT id FROM shops WHERE status='active'")]
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{h(u)}</loc></url>" for u in urls) + "</urlset>"
    return Response(xml, mimetype="application/xml")


UPDATED = "27 November 2026"


def _doc(title, sections):
    body = "".join(f"<h2>{h(t)}</h2>" + "".join(f"<p>{h(x)}</p>" for x in ps) for t, ps in sections)
    return _page(f"{title} | {config.BRAND}", f"{title} for {config.BRAND}.",
                 f'<div class="card" style="display:block"><h1 style="margin:0 0 4px">{h(title)}</h1><div class="sub">Last updated {UPDATED}</div>{body}</div>')


@pub.route("/terms")
def terms():
    b = config.BRAND
    return _doc("Terms of use", [
        ("Who we are", [f"{b} connects customers with local shops and independent riders. Shops prepare the food or goods; riders deliver them. We run the ordering, payment checking and support."]),
        ("Ordering", ["Prices, availability and opening hours are set by each shop and can change. An order is confirmed once the shop accepts it and any required payment is verified.",
                      "Please give a correct delivery location and phone number. If we cannot reach you or find the address, the order may be cancelled and you may still owe the cost of food that was already prepared."]),
        ("Payment", ["You pay by Telebirr or bank transfer and send us the receipt, or with wallet credit. Payments are checked by our system and by our team. A wrong or reused receipt is rejected.",
                     "Delivery fees and any service fee are shown before you place the order."]),
        ("Cancellations and refunds", ["You can cancel before the shop starts preparing. After that, cancellation may not be possible.",
                                      "If something is wrong with your order, report it from the order screen. Our team reviews each case and decides on a refund, credit or replacement."]),
        ("Rules for everyone", ["No abuse, threats or fake orders. We may suspend accounts that misuse the service, abuse promotions or break these rules."]),
        ("Shops and riders", ["Shops and riders apply, are reviewed and may be declined or removed. They agree to our shop and rider rules, including honest pricing, careful handling of food and cash, and respectful behaviour.",
                              "Riders are independent partners, not employees."]),
        ("Changes and contact", ["We may update these terms. Continued use means you accept the current version. Questions: message our bot and tap Help, or report a problem from any order."]),
    ])


@pub.route("/privacy")
def privacy():
    b = config.BRAND
    return _doc("Privacy policy", [
        ("What we collect", ["From your Telegram account: your Telegram ID, name and username. From you: phone number, delivery locations and notes, saved places, and your orders, ratings and messages with riders or support.",
                             "For payments: the receipt screenshots or reference numbers you send us.",
                             "For riders and shops that apply: ID photos, a selfie, licenses, contact and payout details, which you choose to give us."]),
        ("Why", ["To take and deliver your orders, check payments, give support, prevent fraud and run the service."]),
        ("Who can see it", ["Shops see what they need to prepare your order. The rider sees your name, phone and delivery location while delivering your order.",
                            "ID photos and similar documents are visible only to our authorised administrators and are never shown to customers or the public.",
                            "We do not sell your data."]),
        ("How long we keep it", ["Order records are kept so receipts, refunds and statements stay correct. Documents from applicants who are declined or removed can be deleted on request."]),
        ("Your choices", [f"You can ask us to correct or delete your data by messaging {b} through the bot. Some records, such as past orders and payments, may need to be kept for accounting."]),
        ("Security", ["Access to administration is limited and logged. Telegram sign-in is used instead of passwords."]),
        ("Contact", ["Use the Help option in the bot or report a problem from any order."]),
    ])
