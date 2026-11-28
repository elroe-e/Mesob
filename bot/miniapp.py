"""Telegram Mini App: JSON API + static page. Auth = Telegram WebApp initData (HMAC-signed by Telegram)."""
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import re
import time
from functools import wraps
from urllib.parse import parse_qsl

from flask import Blueprint, Response, abort, g, jsonify, request, send_from_directory

from . import config, db, runtime
from .core import get_or_create_user
from .i18n import t
from .services import cart, fees, notify, orders as osvc, ratings, stock, wallet
from .tg import TgError
from .util import esc, fmt_dt, now, to_int

log = logging.getLogger("bot.miniapp")
bp = Blueprint("miniapp", __name__)
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
PHOTO_DIR = os.path.join(config.ROOT, "data", "photos")
MAX_AGE = 86400


# ----------------------------------------------------------------------------
# Auth
# ----------------------------------------------------------------------------
def validate_init_data(init_data, token=None, max_age=MAX_AGE):
    """Returns the Telegram user dict if the signature is valid, else None."""
    token = token or config.BOT_TOKEN
    if str(init_data).startswith("web."):  # website session (Telegram Login Widget)
        from .miniapp_web import read_token
        return read_token(init_data)
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        their_hash = pairs.pop("hash", "")
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        mine = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mine, their_hash):
            return None
        if max_age and now() - int(pairs.get("auth_date", 0)) > max_age:
            return None
        return json.loads(pairs["user"])
    except Exception:
        return None


def auth(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        user = validate_init_data(request.headers.get("X-Init-Data", ""))
        if not user:
            return jsonify(error="auth"), 401
        row = get_or_create_user(user)
        if row.get("blocked"):
            return jsonify(error="blocked"), 403
        if not row.get("lang"):
            lang = "am" if (user.get("language_code") or "").startswith("am") else "en"
            db.update("users", "id", row["id"], lang=lang)
            row["lang"] = lang
        g.user = row
        g.uid = row["id"]
        g.lang = row["lang"]
        return fn(*a, **kw)
    return wrapper


def _clean(v):
    """Request values are plain scalars: nested objects are dropped, numbers kept in a sane range, text capped."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, int):
        return v if abs(v) <= 2 ** 53 else 0
    if isinstance(v, float):
        return v if abs(v) <= 1e15 else 0.0
    if isinstance(v, str):
        return v[:20000]
    return None


def body():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return {}
    return {str(k)[:60]: _clean(v) for k, v in list(d.items())[:80]}


def photo_url(file_id):
    return f"/api/photo/{file_id}" if file_id else None


# ----------------------------------------------------------------------------
# Serializers
# ----------------------------------------------------------------------------
def shop_json(s):
    ok, reason = stock.shop_state(s)
    return {"id": s["id"], "name": s["name"], "desc": s["description"] or "", "photo": photo_url(s["logo_file_id"]),
            "open": ok, "reason": reason, "hours": f"{s['open_time']}–{s['close_time']}",
            "rating": round(ratings.shop_avg(s), 1), "rating_count": s["rating_count"], "featured": bool(s["featured"]),
            "min_order": s["min_order"], "scheduling": bool(s["scheduling_enabled"]), "category_id": s["category_id"]}


def item_json(i):
    ok, reason = stock.item_state(i)
    rem = stock.remaining(i)
    variants = db.q("SELECT * FROM item_variants WHERE item_id=? AND deleted=0 ORDER BY id", (i["id"],))
    return {"id": i["id"], "name": i["name"], "desc": i["description"] or "", "price": i["price"],
            "photo": photo_url(i["photo_file_id"]), "fasting": bool(i["is_fasting"]), "ok": ok, "reason": reason,
            "old_price": i["old_price"] if i["old_price"] > i["price"] else 0,
            "left": rem if (rem is not None and rem <= max(i["low_stock"], 3)) else None,
            "deposit_pct": i["deposit_pct"], "lead_hours": i["lead_hours"], "section_id": i["section_id"],
            "variants": [{"id": v["id"], "name": v["name"], "price": i["price"] + v["price_delta"]} for v in variants]}


def cart_json():
    cs = cart.summary(g.uid)
    shop = cs["shop"]
    return {"shop": {"id": shop["id"], "name": shop["name"], "min_order": shop["min_order"],
                     "scheduling": bool(shop["scheduling_enabled"])} if shop else None,
            "lines": [{"id": l["line_id"], "item_id": l["item_id"], "name": l["name"], "variant": l["variant_name"],
                       "qty": l["qty"], "total": l["line_total"], "unit": l["unit_price"], "note": l["line_note"],
                       "photo": photo_url(l["photo_file_id"])} for l in cs["lines"]],
            "subtotal": cs["subtotal"], "count": cs["count"], "note": cs["note"],
            "needs_schedule": osvc.needs_schedule(cs) if cs["lines"] else False}


STEP_KEYS = ["paid", "accepted", "preparing", "onway", "delivered"]


def order_json(o, detail=False):
    shop = db.rget("shops", o["shop_id"])
    out = {"id": o["id"], "code": o["code"], "status": o["status"], "shop": shop["name"], "total": o["total"],
           "created": fmt_dt(o["created_at"], g.lang), "step": osvc.progress_index(o) if o["status"] != "cancelled" else -1,
           "can_cancel": o["status"] in ("awaiting_payment", "payment_review", "awaiting_shop"),
           "can_rate": o["status"] == "delivered" and not ratings.has(o["id"], "shop"),
           "can_rate_rider": o["status"] == "delivered" and bool(o["rider_id"]) and not ratings.has(o["id"], "rider"),
           "pay_auto": bool(db.setting("auto_pay"))}
    if detail:
        items = db.q("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (o["id"],))
        rider = db.get("riders", o["rider_id"], key="user_id") if o["rider_id"] else None
        out.update({
            "items": [{"name": r["name"], "variant": r["variant_name"], "qty": r["qty"], "total": r["unit_price"] * r["qty"],
                       "note": r["note"]} for r in items],
            "subtotal": o["subtotal"], "fee": o["delivery_fee"], "discount": o["discount"], "tip": o["tip"],
            "wallet": o["wallet_used"], "points_birr": wallet.points_value_birr(o["points_used"]),
            "deposit": o["deposit_amount"], "balance": o["balance_due"], "scheduled": fmt_dt(o["scheduled_for"], g.lang) if o["scheduled_for"] else "",
            "pin": o["pin"] if o["status"] in ("preparing", "awaiting_balance", "ready", "picked_up") else "",
            "rider": {"name": rider["name"], "phone": rider["phone"]} if rider else None, "track": track_info(o),
            "cancel_reason": o["cancel_reason"], "payment_info": db.setting("payment_info"),
            "pay_due": (o["deposit_amount"] if o["status"] == "awaiting_payment" else o["balance_due"] if o["status"] == "awaiting_balance" else 0),
        })
    return out


# ----------------------------------------------------------------------------
# Pages
# ----------------------------------------------------------------------------
@bp.route("/app")
def page():
    resp = send_from_directory(WEB_DIR, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/app/manage.js")
def manage_js():
    resp = send_from_directory(WEB_DIR, "manage.js")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# ----------------------------------------------------------------------------
# API
# ----------------------------------------------------------------------------
@bp.route("/api/bootstrap", methods=["POST"])
@auth
def api_bootstrap():
    cats = db.q("SELECT c.*, COUNT(s.id) AS n FROM shop_categories c JOIN shops s ON s.category_id=c.id "
                "AND s.status='active' GROUP BY c.id ORDER BY c.sort")
    fid = db.setting("featured_shop_id")
    feat = db.get("shops", fid) if fid else None
    return jsonify(
        user={"id": g.uid, "name": g.user["name"], "lang": g.lang, "phone": g.user.get("phone") or "",
              "fasting": bool(g.user.get("fasting")), "wallet": wallet.balance(g.uid), "points": wallet.points(g.uid),
              "ref_code": g.user["ref_code"]},
        brand=config.BRAND, bot=config.BOT_USERNAME,
        categories=[{"id": c["id"], "name": c["name_am"] if g.lang == "am" and c["name_am"] else c["name_en"], "n": c["n"]} for c in cats],
        featured=shop_json(feat) if feat and feat["status"] == "active" else None,
        banners=miniapp_ops.active_banners(), staff=miniapp_ops.is_staff(), cart_count=cart.count(g.uid), tip_options=[int(x) for x in str(db.setting("tip_options")).split(",") if x.strip().isdigit()],
        fee={"base": db.setting("base_fee"), "per_km": db.setting("per_km_fee")}, maintenance=bool(db.setting("maintenance")))


@bp.route("/api/lang", methods=["POST"])
@auth
def api_lang():
    d = body()
    if d.get("lang") in ("am", "en"):
        db.update("users", "id", g.uid, lang=d["lang"])
    if "fasting" in d:
        db.update("users", "id", g.uid, fasting=1 if d["fasting"] else 0)
    return jsonify(ok=True)


@bp.route("/api/shops", methods=["POST"])
@auth
def api_shops():
    d = body()
    cid = to_int(d.get("category"), 0)
    q = str(d.get("q") or "").strip()
    sql, args = "SELECT * FROM shops WHERE status='active'", []
    if d.get("favs"):
        sql += " AND id IN (SELECT shop_id FROM favorites WHERE user_id=?)"
        args.append(g.uid)
    if cid > 0:
        sql += " AND category_id=?"
        args.append(cid)
    if q:
        sql += " AND name LIKE ?"
        args.append(f"%{q}%")
    shops = [shop_json(s) for s in db.q(sql, tuple(args))]
    shops.sort(key=lambda s: (not s["featured"], not s["open"], -s["rating"], s["name"].lower()))
    dishes = []
    if q:
        for i in db.q("SELECT i.*, s.name AS shop_name FROM items i JOIN shops s ON s.id=i.shop_id WHERE i.deleted=0 "
                      "AND s.status='active' AND i.name LIKE ? LIMIT 12", (f"%{q}%",)):
            j = item_json(i)
            j["shop_id"], j["shop_name"] = i["shop_id"], i["shop_name"]
            dishes.append(j)
    return jsonify(shops=shops, dishes=dishes)


@bp.route("/api/shop/<int:sid>", methods=["POST"])
@auth
def api_shop(sid):
    s = db.get("shops", sid)
    if not s or s["status"] != "active":
        return jsonify(error="gone"), 404
    fasting = bool(g.user.get("fasting"))
    items = db.q("SELECT * FROM items WHERE shop_id=? AND deleted=0 ORDER BY id", (sid,))
    if fasting:
        items = [i for i in items if i["is_fasting"]]
    secs = db.q("SELECT * FROM menu_sections WHERE shop_id=? ORDER BY sort, id", (sid,))
    pop = db.q("SELECT i.id FROM items i JOIN order_items oi ON oi.item_id=i.id JOIN orders o ON o.id=oi.order_id "
               "WHERE i.shop_id=? AND i.deleted=0 AND o.status='delivered' GROUP BY i.id ORDER BY SUM(oi.qty) DESC LIMIT 4", (sid,))
    pop_ids = {p["id"] for p in pop}
    jitems = [item_json(i) for i in items]
    for j in jitems:
        j["popular"] = j["id"] in pop_ids
    sections = [{"id": x["id"], "name": x["name"]} for x in secs if any(i["section_id"] == x["id"] for i in jitems)]
    if any(i["section_id"] == 0 for i in jitems):
        sections.append({"id": 0, "name": ""})
    fav = bool(db.one("SELECT 1 AS x FROM favorites WHERE user_id=? AND shop_id=?", (g.uid, sid)))
    return jsonify(shop=shop_json(s), sections=sections, items=jitems, fav=fav,
                   link=f"https://t.me/{config.BOT_USERNAME}?start=shop_{sid}")


@bp.route("/api/fav/<int:sid>", methods=["POST"])
@auth
def api_fav(sid):
    if db.one("SELECT 1 AS x FROM favorites WHERE user_id=? AND shop_id=?", (g.uid, sid)):
        db.run("DELETE FROM favorites WHERE user_id=? AND shop_id=?", (g.uid, sid))
        return jsonify(fav=False)
    db.run("INSERT OR IGNORE INTO favorites(user_id, shop_id) VALUES(?,?)", (g.uid, sid))
    return jsonify(fav=True)


# ---- cart --------------------------------------------------------------------
@bp.route("/api/cart", methods=["POST"])
@auth
def api_cart():
    return jsonify(cart_json())


@bp.route("/api/cart/add", methods=["POST"])
@auth
def api_cart_add():
    d = body()
    try:
        iid, vid, qty = int(d.get("item_id")), int(d.get("variant_id") or 0), min(99, max(1, int(d.get("qty") or 1)))
        if not (0 < iid < 2 ** 31 and 0 <= vid < 2 ** 31):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False, "code": "bad_input"})
    if d.get("replace"):
        cart.clear(g.uid)
    code, detail = cart.add(g.uid, iid, vid, qty, str(d.get("note") or "")[:200])
    return jsonify(code=code, detail=detail, cart=cart_json())


@bp.route("/api/cart/change", methods=["POST"])
@auth
def api_cart_change():
    d = body()
    try:
        lid, delta = int(d.get("line_id")), int(d.get("delta"))
        if not (0 < lid < 2 ** 31 and -99 <= delta <= 99):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"ok": False, "code": "bad_input"})
    code = cart.change(g.uid, lid, delta)
    return jsonify(code=code, cart=cart_json())


@bp.route("/api/cart/clear", methods=["POST"])
@auth
def api_cart_clear():
    cart.clear(g.uid)
    return jsonify(cart=cart_json())


@bp.route("/api/cart/note", methods=["POST"])
@auth
def api_cart_note():
    cart.set_note(g.uid, str(body().get("note") or ""))
    return jsonify(cart=cart_json())


# ---- checkout ----------------------------------------------------------------
@bp.route("/api/quote", methods=["POST"])
@auth
def api_quote():
    d = body()
    cs = cart.summary(g.uid)
    if not cs["lines"]:
        return jsonify(error="empty"), 400
    lat, lng = d.get("lat"), d.get("lng")
    out = {"wallet": wallet.balance(g.uid), "points_birr": wallet.points_value_birr(wallet.points(g.uid)),
           "needs_schedule": osvc.needs_schedule(cs)}
    ok, reason = stock.shop_state(cs["shop"], scheduled=False)
    out["asap_ok"] = ok and not out["needs_schedule"]
    out["asap_reason"] = reason
    out["places"] = places_of(g.uid)
    out["slots"] = [{"ts": ts, "label": fmt_dt(ts, g.lang)} for ts in osvc.slots(cs)[:24]] if cs["shop"]["scheduling_enabled"] else []
    if lat is not None and lng is not None:
        q = osvc.quote(g.uid, cs, float(lat), float(lng), d.get("promo", ""), bool(d.get("use_wallet")),
                       bool(d.get("use_points")), max(0, min(100000, int(d.get("tip") or 0))))
        q["points_birr_used"] = wallet.points_value_birr(q["points_used"])
        out["quote"] = q
    return jsonify(out)


@bp.route("/api/order", methods=["POST"])
@auth
def api_order():
    d = body()
    phone = str(d.get("phone") or "").strip()[:20]
    try:
        lat, lng = float(d["lat"]), float(d["lng"])
        tip, sched = int(d.get("tip") or 0), int(d.get("scheduled_for") or 0)
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify(code="bad_input"), 200
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or tip < 0 or tip > 100000:
        return jsonify(code="bad_input"), 200
    if phone:
        db.update("users", "id", g.uid, phone=phone)
    data = {"lat": lat, "lng": lng, "landmark": str(d.get("landmark") or "")[:150], "phone": phone,
            "promo": str(d.get("promo") or "")[:30], "use_wallet": bool(d.get("use_wallet")), "use_points": bool(d.get("use_points")),
            "tip": tip, "scheduled_for": sched}
    code, payload = osvc.create_order(g.uid, data)
    if code != "ok":
        detail = payload if isinstance(payload, (int, str)) else None
        return jsonify(code=code, detail=detail), 200
    order = payload
    if order["status"] == "awaiting_payment":
        from .kb import btn, kb
        amount = order["deposit_amount"]
        notify.push(g.uid, t(g.lang, "pay_instr", code=order["code"], amount=f"{amount} birr", info=db.setting("payment_info"),
                                mins=db.setting("pay_timeout_min")),
                       kb([btn(t(g.lang, "btn_send_screenshot"), f"pay:go:{order['id']}:order")]))
    return jsonify(code="ok", order=order_json(order, detail=True))


@bp.route("/api/orders", methods=["POST"])
@auth
def api_orders():
    rows = db.q("SELECT * FROM orders WHERE customer_id=? ORDER BY (status IN ('delivered','cancelled')), id DESC LIMIT 40",
                (g.uid,))
    db.prefetch_rated([o["id"] for o in rows])
    outs = [order_json(o) for o in rows]
    if rows:
        ids = [o["id"] for o in rows]
        marks = ",".join("?" * len(ids))
        lines = {}
        for r in db.q(f"SELECT order_id, name, qty FROM order_items WHERE order_id IN ({marks}) ORDER BY id", tuple(ids)):
            lines.setdefault(r["order_id"], []).append(r)
        for o, out in zip(rows, outs):
            ls = lines.get(o["id"], [])
            txt = ", ".join(f"{x['qty']}× {x['name']}" for x in ls[:2]) + (f" +{len(ls) - 2}" if len(ls) > 2 else "")
            out["summary"] = txt[:120]
            out["photo"] = photo_url((db.rget("shops", o["shop_id"]) or {}).get("logo_file_id"))
    return jsonify(orders=outs)


@bp.route("/api/order/<int:oid>", methods=["POST"])
@auth
def api_order_detail(oid):
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return jsonify(error="gone"), 404
    return jsonify(order=order_json(o, detail=True))


@bp.route("/api/order/<int:oid>/cancel", methods=["POST"])
@auth
def api_order_cancel(oid):
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return jsonify(error="gone"), 404
    if o["status"] not in ("awaiting_payment", "payment_review", "awaiting_shop"):
        return jsonify(code="late")
    osvc.cancel(oid, t(g.lang, "cancelled_by_you"), by="customer", customer_initiated=True)
    return jsonify(code="ok", order=order_json(db.get("orders", oid), detail=True))


@bp.route("/api/order/<int:oid>/reorder", methods=["POST"])
@auth
def api_reorder(oid):
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return jsonify(error="gone"), 404
    cart.clear(g.uid)
    for r in db.q("SELECT * FROM order_items WHERE order_id=?", (oid,)):
        var = db.one("SELECT id FROM item_variants WHERE item_id=? AND name=? AND deleted=0", (r["item_id"], r["variant_name"])) \
            if r["variant_name"] else None
        cart.add(g.uid, r["item_id"], var["id"] if var else 0, r["qty"], r["note"] or "")
    return jsonify(cart=cart_json())


@bp.route("/api/order/<int:oid>/rate", methods=["POST"])
@auth
def api_rate(oid):
    d = body()
    comment = str(d.get("comment") or "").strip()[:300]
    ok = False
    if d.get("shop"):
        ok = ratings.submit(oid, "shop", g.uid, int(d["shop"]), comment)
    if d.get("rider"):
        ok = ratings.submit(oid, "rider", g.uid, int(d["rider"]), "" if d.get("shop") else comment) or ok
    return jsonify(ok=bool(ok))


@bp.route("/api/wallet", methods=["POST"])
@auth
def api_wallet():
    rows = wallet.history(g.uid, 15)
    return jsonify(balance=wallet.balance(g.uid), points=wallet.points(g.uid), points_birr=wallet.points_value_birr(wallet.points(g.uid)),
                   history=[{"kind": r["kind"], "amount": r["amount"], "unit": r["unit"], "date": fmt_dt(r["created_at"], g.lang)} for r in rows],
                   link=f"https://t.me/{config.BOT_USERNAME}?start=ref_{g.user['ref_code']}",
                   friend=db.setting("ref_friend_credit"), inviter=db.setting("ref_referrer_credit"))


# ---- payment screenshot upload ----------------------------------------------------
MAX_UPLOAD = 8 * 1024 * 1024


def _is_image(data):
    return data[:3] == b"\xff\xd8\xff" or data[:4] == b"\x89PNG" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


@bp.route("/api/order/<int:oid>/payref", methods=["POST"])
@auth
def api_payref(oid):
    """Customer pastes a Telebirr/CBE transaction ID or receipt link."""
    from .services import payments
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return jsonify(error="gone"), 404
    kind = "balance" if o["status"] == "awaiting_balance" else "order"
    if o["status"] not in ("awaiting_payment", "awaiting_balance") or payments.expected_amount(o, kind) <= 0:
        return jsonify(code="not_needed")
    res = payments.submit_ref(o, g.uid, str(body().get("ref") or ""), kind)
    return jsonify(code=res["code"], order=order_json(db.get("orders", oid), detail=True))


@bp.route("/api/order/<int:oid>/pay", methods=["POST"])
@auth
def api_pay(oid):
    from .services import payments
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return jsonify(error="gone"), 404
    kind = "balance" if o["status"] == "awaiting_balance" else "order"
    if o["status"] not in ("awaiting_payment", "awaiting_balance") or payments.expected_amount(o, kind) <= 0:
        return jsonify(code="not_needed")
    f = request.files.get("file")
    data = f.read(MAX_UPLOAD + 1) if f else b""
    if not data or len(data) > MAX_UPLOAD or not _is_image(data):
        return jsonify(code="bad_file")
    try:
        file_id, uniq = runtime.get_tg().upload_photo(g.uid, data, caption="📨 " + t(g.lang, "pay_got"))
    except Exception as e:  # noqa
        log.warning("payment upload failed: %s", e)
        return jsonify(code="upload_failed")
    payments.submit(o, g.uid, file_id, uniq, kind)
    return jsonify(code="ok", order=order_json(db.get("orders", oid), detail=True))


# ---- chat with rider (messages are relayed through the bot chat) ---------------------
def _chat_order(oid):
    o = db.get("orders", oid)
    if not o or o["customer_id"] != g.uid:
        return None
    return o


@bp.route("/api/order/<int:oid>/chat", methods=["POST"])
@auth
def api_chat(oid):
    o = _chat_order(oid)
    if not o:
        return jsonify(error="gone"), 404
    rows = db.q("SELECT * FROM chat_log WHERE order_id=? ORDER BY id DESC LIMIT 30", (oid,))[::-1]
    live = bool(o["rider_id"]) and o["status"] in ("preparing", "ready", "awaiting_balance", "picked_up")
    return jsonify(live=live, messages=[{"mine": r["from_id"] == g.uid, "text": r["text"], "time": fmt_dt(r["created_at"], g.lang)} for r in rows])


@bp.route("/api/order/<int:oid>/chat/send", methods=["POST"])
@auth
def api_chat_send(oid):
    from .kb import btn, kb
    o = _chat_order(oid)
    text = str(body().get("text") or "").strip()[:500]
    if not o or not text:
        return jsonify(code="bad")
    if not o["rider_id"] or o["status"] not in ("preparing", "ready", "awaiting_balance", "picked_up"):
        return jsonify(code="closed")
    db.insert("chat_log", order_id=o["id"], from_id=g.uid, to_id=o["rider_id"], text=text, created_at=now())
    from .i18n import t as tr
    lang = notify.lang_of(o["rider_id"])
    notify.push(o["rider_id"], tr(lang, "chat_from", who=esc(g.user["name"] or "Customer"), code=o["code"], text=esc(text)),
                   kb([btn("↩️ Reply", f"ch:reply:{o['id']}")]))
    return jsonify(code="ok")


# ---- photos ------------------------------------------------------------------
@bp.route("/api/photo/<file_id>")
def api_photo(file_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", file_id):
        abort(404)
    os.makedirs(PHOTO_DIR, exist_ok=True)
    key = hashlib.sha1(file_id.encode()).hexdigest()
    path = os.path.join(PHOTO_DIR, key + ".img")
    if not os.path.exists(path):
        try:
            tg = runtime.get_tg()
            info = tg.get_file(file_id)
            data = tg.download_file(info["file_path"])
        except Exception as e:  # noqa
            log.warning("photo fetch failed: %s", e)
            abort(404)
        with open(path, "wb") as f:
            f.write(data)
    with open(path, "rb") as f:
        data = f.read()
    mime = "image/png" if data[:4] == b"\x89PNG" else "image/webp" if data[8:12] == b"WEBP" else "image/jpeg"
    resp = Response(data, mimetype=mime)
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp
from . import miniapp_manage  # noqa: E402,F401  (registers /api/mg and /api/ad routes)
from . import miniapp_rider  # noqa: E402,F401  (registers /api/rd routes)
from . import miniapp_extra  # noqa: E402,F401  (admin tickets/broadcasts + in-app sign-up)
from . import miniapp_more  # noqa: E402,F401  (problem report, rider map, admin tools, staff)
from . import miniapp_ops  # noqa: E402,F401  (banners, roles, restore, fraud scan)
from . import miniapp_web  # noqa: E402,F401  (website login)
from . import miniapp_next  # noqa: E402,F401  (places, earnings, tracking)
from .miniapp_next import places_of, track_info  # noqa: E402
from . import miniapp_power  # noqa: E402,F401  (control room, search, force actions, audit, scorecards)


@bp.errorhandler(Exception)
def _api_error(e):
    """Log the real error and answer API calls with JSON (the app shows a short message)."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    log.exception("api error on %s", request.path)
    try:
        from .core import report_error
        report_error("app " + (request.url_rule.rule if request.url_rule else request.path), e)
    except Exception:  # noqa
        pass
    if request.path.startswith("/api/"):
        return jsonify(error="server", detail=f"{type(e).__name__}: {e}"[:200]), 500
    raise e
