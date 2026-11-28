"""Update router, per-user conversation state, callback/state/command registries."""
import json
import logging
import time
import traceback

from . import config, db, runtime
from .i18n import t
from .tg import TgError
from .util import now, gen_code, esc

log = logging.getLogger("bot.core")

CB = {}      # callback namespace -> fn(ctx, act, args)
ST = {}      # state name -> fn(ctx, message)
CMD = {}     # "/command" -> fn(ctx, arg)
HOOKS = {}   # "location" | "photo" | "contact" | "text" | "edited_location" -> fn(ctx, message) when no state


def cb(ns):
    def deco(fn):
        CB[ns] = fn
        return fn
    return deco


def state(name):
    def deco(fn):
        ST[name] = fn
        return fn
    return deco


def command(name):
    def deco(fn):
        CMD[name] = fn
        return fn
    return deco


def hook(name):
    def deco(fn):
        HOOKS[name] = fn
        return fn
    return deco


class Denied(Exception):
    pass


# ----------------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------------
class Ctx:
    def __init__(self, tg, user, chat_id, msg=None, cq=None):
        self.tg = tg
        self.user = user
        self.chat_id = chat_id
        self.msg = msg or {}
        self.cq = cq
        self.is_cb = cq is not None
        self.msg_id = (cq or {}).get("message", {}).get("message_id") if cq else None
        self._answered = False

    # --- user / language ----------------------------------------------------
    @property
    def uid(self):
        return self.user["id"]

    @property
    def lang(self):
        return self.user.get("lang") or "en"

    def t(self, key, **kw):
        return t(self.lang, key, **kw)

    def reload(self):
        self.user = db.get("users", self.uid)
        return self.user

    # --- sending -----------------------------------------------------------
    def send(self, text, kb=None, **kw):
        try:
            return self.tg.send_message(self.chat_id, text, kb, **kw)
        except TgError as e:
            log.warning("send failed: %s", e)
            return None

    def show(self, text, kb=None):
        """Edit the callback's message when possible, else send a fresh one."""
        if self.is_cb and self.msg_id:
            try:
                self.tg.edit_message_text(self.chat_id, self.msg_id, text, kb)
                return {"message_id": self.msg_id}
            except TgError:
                self.tg.delete_message(self.chat_id, self.msg_id)
        return self.send(text, kb)

    def show_photo(self, photo, caption, kb=None):
        if self.is_cb and self.msg_id:
            self.tg.delete_message(self.chat_id, self.msg_id)
        try:
            return self.tg.send_photo(self.chat_id, photo, caption, kb)
        except TgError:
            return self.send(caption, kb)

    def toast(self, text=None, alert=False):
        if self.cq and not self._answered:
            self.tg.answer_callback_query(self.cq["id"], text, alert)
            self._answered = True

    # --- conversation state --------------------------------------------------
    @property
    def state_name(self):
        return (self.user.get("state") or "").split(":")[0]

    @property
    def state_arg(self):
        parts = (self.user.get("state") or "").split(":", 1)
        return parts[1] if len(parts) > 1 else ""

    @property
    def sd(self):
        return db.jload(self.user.get("state_data"), {})

    def set_state(self, name, arg="", **data):
        full = f"{name}:{arg}" if arg != "" else name
        db.update("users", "id", self.uid, state=full, state_data=json.dumps(data))
        self.user["state"] = full
        self.user["state_data"] = json.dumps(data)

    def merge_state(self, **data):
        cur = self.sd
        cur.update(data)
        db.update("users", "id", self.uid, state_data=json.dumps(cur))
        self.user["state_data"] = json.dumps(cur)

    def clear_state(self):
        db.update("users", "id", self.uid, state="", state_data="{}")
        self.user["state"] = ""
        self.user["state_data"] = "{}"

    # --- message accessors -----------------------------------------------------
    @property
    def text(self):
        return (self.msg.get("text") or "").strip()

    @property
    def photo(self):
        ph = self.msg.get("photo")
        return ph[-1] if ph else None

    @property
    def location(self):
        return self.msg.get("location")

    @property
    def contact(self):
        return self.msg.get("contact")

    # --- permissions -----------------------------------------------------------
    @property
    def is_admin(self):
        return bool(self.user.get("is_admin")) and self.user.get("admin_role") != "support"

    def require_admin(self):
        if not self.is_admin:
            raise Denied("admin only")


# ----------------------------------------------------------------------------
# Access helpers
# ----------------------------------------------------------------------------
def shops_of(user_id):
    return db.q(
        "SELECT s.*, 'owner' AS role FROM shops s WHERE s.owner_id=? AND s.status NOT IN ('rejected','removed') "
        "UNION SELECT s.*, 'staff' AS role FROM shops s JOIN shop_staff f ON f.shop_id=s.id "
        "WHERE f.user_id=? AND s.status NOT IN ('rejected','removed') ORDER BY id", (user_id, user_id))


def shop_role(user_id, shop_id):
    s = db.get("shops", shop_id)
    if not s:
        return None
    if s["owner_id"] == user_id:
        return "owner"
    if db.one("SELECT 1 AS x FROM shop_staff WHERE shop_id=? AND user_id=?", (shop_id, user_id)):
        return "staff"
    return None


def rider_of(user_id):
    return db.get("riders", user_id, key="user_id")


# ----------------------------------------------------------------------------
# User bootstrap
# ----------------------------------------------------------------------------
def get_or_create_user(frm):
    uid = frm["id"]
    name = " ".join(x for x in [frm.get("first_name"), frm.get("last_name")] if x) or frm.get("username") or "User"
    user = db.get("users", uid)
    ts = now()
    if not user:
        code = gen_code(6)
        while db.one("SELECT 1 AS x FROM users WHERE ref_code=?", (code,)):
            code = gen_code(6)
        db.insert("users", id=uid, name=name, username=frm.get("username") or "", lang="",
                  is_admin=1 if uid in config.ADMIN_IDS else 0, ref_code=code,
                  created_at=ts, last_active=ts)
        user = db.get("users", uid)
        user["_new"] = True
    else:
        updates = {"last_active": ts, "name": name, "username": frm.get("username") or ""}
        if not user.get("ref_code"):
            code = gen_code(6)
            while db.one("SELECT 1 AS x FROM users WHERE ref_code=?", (code,)):
                code = gen_code(6)
            updates["ref_code"] = code
        if uid in config.ADMIN_IDS and not user["is_admin"]:
            updates["is_admin"] = 1
        stale = ts - (user.get("last_active") or 0) > 60
        changed = any(k != "last_active" and user.get(k) != v for k, v in updates.items())
        if stale or changed:  # skip a DB write on most requests
            db.update("users", "id", uid, **updates)
            user = db.get("users", uid)
    return user


# ----------------------------------------------------------------------------
# Error reporting (rate limited)
# ----------------------------------------------------------------------------
_last_err = {}
_err_times = []          # when alerts were sent (hourly cap)
ERR_WINDOW = 600         # same error at most once per 10 minutes
ERR_PER_HOUR = 8


def report_error(where, exc):
    """Log, record in the audit log (for the Overview warning) and alert the admins, rate limited."""
    tb = traceback.format_exc()
    log.error("error in %s: %s\n%s", where, exc, tb)
    try:
        if db.val("SELECT COUNT(*) FROM audit_log WHERE action='error' AND created_at>?", (int(time.time()) - 86400,), default=0) < 300:
            db.audit(0, "error", f"{where}: {type(exc).__name__}: {str(exc)[:200]}")
    except Exception:  # noqa
        pass
    key = f"{where}:{type(exc).__name__}"
    now_ = time.time()
    if now_ - _last_err.get(key, 0) < ERR_WINDOW:
        return
    _last_err[key] = now_
    _err_times[:] = [t for t in _err_times if now_ - t < 3600]
    if len(_err_times) >= ERR_PER_HOUR:
        return
    _err_times.append(now_)
    try:
        from .services import notify
        more = " (more errors are being held back this hour, see Admin > More > Audit log)" if len(_err_times) == ERR_PER_HOUR else ""
        notify.push_admins(f"⚠️ <b>Error</b> in <code>{esc(where)}</code>\n<code>{esc(type(exc).__name__)}: {esc(str(exc))[:300]}</code>{more}")
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Update processing
# ----------------------------------------------------------------------------
def process_update(upd, tg=None):
    if not isinstance(upd, dict):
        return
    tg = tg or runtime.get_tg()
    runtime.set_tg(tg)
    uid = upd.get("update_id")
    if uid is not None:
        cur = db.run("INSERT OR IGNORE INTO updates_seen(update_id, created_at) VALUES(?,?)", (uid, now()))
        if cur.rowcount == 0:
            return  # Telegram retry; already handled
    ctx = None
    try:
        if "callback_query" in upd:
            ctx = _on_callback(tg, upd["callback_query"])
        elif "message" in upd:
            ctx = _on_message(tg, upd["message"])
        elif "edited_message" in upd:
            _on_edited(tg, upd["edited_message"])
    except Denied:
        if ctx:
            ctx.toast("Not allowed", True)
    except Exception as e:  # noqa
        report_error("process_update", e)
        try:
            chat = None
            if "callback_query" in upd:
                chat = upd["callback_query"]["from"]["id"]
                tg.answer_callback_query(upd["callback_query"]["id"], "Error, please try again", True)
            elif "message" in upd:
                chat = upd["message"]["chat"]["id"]
            if chat:
                user = db.get("users", chat) or {}
                tg.send_message(chat, t(user.get("lang") or "en", "error_generic"))
        except Exception:
            pass


def _gate(ctx):
    """Blocked users and maintenance mode. Returns True if the update should stop."""
    if ctx.user.get("blocked") and not ctx.is_admin:
        ctx.toast()
        ctx.send(ctx.t("blocked"))
        return True
    return False


def _on_callback(tg, cq):
    frm = cq.get("from")
    if not isinstance(frm, dict) or "id" not in frm:
        return None
    user = get_or_create_user(frm)
    ctx = Ctx(tg, user, cq["message"]["chat"]["id"] if cq.get("message") else frm["id"], cq=cq)
    if _gate(ctx):
        return ctx
    data = cq.get("data") or ""
    ns, _, rest = data.partition(":")
    act, _, argstr = rest.partition(":")
    args = argstr.split(":") if argstr else []
    fn = CB.get(ns)
    if not fn:
        ctx.toast()
        return ctx
    try:
        fn(ctx, act, args)
    except (IndexError, ValueError):
        # an old or damaged button (missing or non-numeric parts): say so instead of raising an alert
        log.info("stale callback %r from %s", data[:60], ctx.uid)
        ctx.toast(ctx.t("stale_button"), True)
    finally:
        ctx.toast()
    return ctx


def _on_message(tg, m):
    if not isinstance(m, dict) or (m.get("chat") or {}).get("type") != "private":
        return None
    if not isinstance(m.get("from"), dict) or "id" not in m["from"]:
        return None
    user = get_or_create_user(m["from"])
    ctx = Ctx(tg, user, m["chat"]["id"], msg=m)
    if _gate(ctx):
        return ctx
    text = ctx.text
    if text.startswith("/"):
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        fn = CMD.get(cmd)
        if fn:
            fn(ctx, arg.strip())
            return ctx
    if user.get("state"):
        fn = ST.get(ctx.state_name)
        if fn:
            fn(ctx, m)
            return ctx
        ctx.clear_state()
    for kind in ("location", "contact", "photo"):
        if m.get(kind) and HOOKS.get(kind):
            HOOKS[kind](ctx, m)
            return ctx
    if HOOKS.get("text"):
        HOOKS["text"](ctx, m)
    return ctx


def _on_edited(tg, m):
    """Live-location updates arrive as edited messages."""
    if m.get("chat", {}).get("type") != "private" or not m.get("location"):
        return
    user = get_or_create_user(m["from"])
    ctx = Ctx(tg, user, m["chat"]["id"], msg=m)
    if HOOKS.get("edited_location"):
        HOOKS["edited_location"](ctx, m)
