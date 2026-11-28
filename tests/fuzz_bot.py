import re, glob, random, json, traceback, logging
from harness import *
from bot import core
random.seed(7)
errs = {}
_orig = core.report_error
def rep(key, e=None, *a, **k):
    tb = traceback.extract_tb(e.__traceback__)[-1] if e is not None and getattr(e, "__traceback__", None) else None
    errs.setdefault((str(key)[:50], f"{tb.filename.split('/')[-1]}:{tb.lineno} {tb.line[:70]}" if tb else "", type(e).__name__ if e else ""), 0)
core.report_error = rep
import bot.core as C
logging.disable(logging.CRITICAL)
# --- gather callback prefixes
src = "".join(open(f).read() for f in glob.glob("../bot/**/*.py", recursive=True))
pref = sorted(set(re.findall(r'(?:callback|cb|on_cb|register_cb|@cb)\(\s*"([a-z_]+:?)', src)) | set(re.findall(r'"([a-z]{2,3}:[a-z_]*)', src)))
pref = [p for p in pref if len(p) <= 14][:400]
print("prefixes", len(pref))
# --- roles
import time
shop_owner, rider, admin = 5001, 5002, 1
db.run("INSERT OR IGNORE INTO users(id,name,lang,created_at) VALUES(?,?,?,?)", (shop_owner, "Owner", "en", 1))
db.run("INSERT OR IGNORE INTO users(id,name,lang,created_at) VALUES(?,?,?,?)", (rider, "Rider", "en", 1))
db.run("INSERT OR IGNORE INTO users(id,name,lang,created_at) VALUES(?,?,?,?)", (5003, "Blocked", "en", 1))
try:
    db.run("UPDATE users SET blocked=1 WHERE id=5003")
except Exception: pass
users = [admin, shop_owner, rider, 5003, 6001, 6002]
args = ["", "0", "1", "-1", "999999999999999999999", "x", "💥", "a:b:c", "1:2:3:4", "' OR 1=1--", "<b>", "\x00", "9" * 400, "1.5", "nan"]
texts = ["", " ", "/start", "/start shop_1", "/start shop_x", "/start ref_1", "/lang", "/help", "/id", "/admin", "/cancel", "/menu", "/start " + "x" * 300,
         "hello", "ሰላም", "💥" * 300, "<script>", "0911223344", "-5", "99999999999", "1e400", "‮", "a" * 5000, "/shop", "/rider", "/orders", "/unknown"]
def attempt(fn, *a, **k):
    try: fn(*a, **k)
    except Exception as e: errs.setdefault(("RAISED", f"{fn.__name__}", type(e).__name__ + ": " + str(e)[:80]), 0)
n = 0
for u in users:
    for t in texts: attempt(msg, u, t); n += 1
    for p in pref:
        for a in random.sample(args, 3):
            attempt(click, u, p + a); n += 1
        attempt(click, u, p); n += 1
    attempt(loc, u, 8.75, 38.98); attempt(loc, u, 999, 999); attempt(photo, u); attempt(msg, u, contact={"phone_number": "abc", "user_id": u}); n += 4
    attempt(msg, u, document={"file_id": "d", "file_name": "x" * 400}); attempt(msg, u, sticker={"file_id": "s"}); attempt(msg, u, voice={"file_id": "v"})
for upd in [{"update_id": 1}, {"update_id": 2, "edited_message": {"message_id": 1, "from": frm(6001), "chat": {"id": 6001, "type": "private"}, "text": "x", "date": 0}},
            {"update_id": 3, "message": {"message_id": 1, "chat": {"id": -100, "type": "group"}, "from": frm(6001), "text": "/start", "date": 0}},
            {"update_id": 4, "channel_post": {"message_id": 1, "chat": {"id": -100, "type": "channel"}, "text": "hi", "date": 0}},
            {"update_id": 5, "inline_query": {"id": "1", "from": frm(6001), "query": "x", "offset": ""}},
            {"update_id": 6, "message": {"message_id": 1, "chat": {"id": 6001, "type": "private"}, "date": 0}},
            {"update_id": 7, "callback_query": {"id": "1", "from": frm(6001), "data": None}},
            {"update_id": 8, "callback_query": {"id": "1", "data": "x"}},
            {"update_id": 9, "message": {"message_id": 1, "from": {"id": 6001}, "chat": {"id": 6001, "type": "private"}, "text": "/start", "date": 0}},
            {"update_id": 10, "my_chat_member": {"chat": {"id": 6001, "type": "private"}, "from": frm(6001), "new_chat_member": {"status": "kicked"}}},
            [], None, "str", {"message": None}, {"message": {"from": None}}]:
    attempt(core.process_update, upd, tg); n += 1
print("events:", n)
for k in sorted(errs): print("ERR", k)
print("distinct errors:", len(errs))
