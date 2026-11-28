"""Website login: Telegram Login Widget -> signed session token (works outside Telegram)."""
import base64
import hashlib
import hmac
import json
import logging

from flask import jsonify

from . import config
from .miniapp import bp, body
from .util import now

log = logging.getLogger("bot.miniapp_web")
SESSION_DAYS = 30
LOGIN_MAX_AGE = 3600
_FIELDS = ("id", "first_name", "last_name", "username", "photo_url", "auth_date")


def _key():
    return hmac.new(b"web-session", (config.BOT_TOKEN or "").encode(), hashlib.sha256).digest()


def verify_widget(d, max_age=LOGIN_MAX_AGE):
    """Checks the hash Telegram's Login Widget attaches. Returns the user dict or None."""
    try:
        their = str(d.get("hash", ""))
        check = "\n".join(f"{k}={d[k]}" for k in sorted(d) if k != "hash")
        secret = hashlib.sha256((config.BOT_TOKEN or "").encode()).digest()
        mine = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not their or not hmac.compare_digest(mine, their):
            return None
        if now() - int(d.get("auth_date", 0)) > max_age:
            return None
        return {"id": int(d["id"]), "first_name": d.get("first_name", ""), "last_name": d.get("last_name", ""),
                "username": d.get("username", "")}
    except Exception:
        return None


def make_token(user, days=SESSION_DAYS):
    p = {k: user.get(k, "") for k in ("id", "first_name", "last_name", "username")}
    p["exp"] = now() + days * 86400
    raw = base64.urlsafe_b64encode(json.dumps(p, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(_key(), raw.encode(), hashlib.sha256).hexdigest()
    return f"web.{raw}.{sig}"


def read_token(tok):
    """Returns the user dict from a valid, unexpired website token, else None."""
    try:
        kind, raw, sig = str(tok).split(".")
        if kind != "web":
            return None
        if not hmac.compare_digest(hmac.new(_key(), raw.encode(), hashlib.sha256).hexdigest(), sig):
            return None
        p = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if int(p["exp"]) < now():
            return None
        return {k: p.get(k, "") for k in ("id", "first_name", "last_name", "username")}
    except Exception:
        return None


@bp.route("/api/web/info")
def web_info():
    return jsonify(bot=config.BOT_USERNAME)


@bp.route("/api/web/login", methods=["POST"])
def web_login():
    user = verify_widget(body())
    if not user:
        return jsonify(error="auth"), 401
    return jsonify(token=make_token(user))
