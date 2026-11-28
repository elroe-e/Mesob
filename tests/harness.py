import os, sys, tempfile, itertools
tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(tmp, "t.sqlite3")
os.environ["BACKUP_DIR"] = os.path.join(tmp, "bk")
os.environ["ADMIN_IDS"] = "1"
os.environ["BOT_USERNAME"] = "TestBot"
os.environ["ENABLE_BG_THREAD"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot import config, core, db, runtime
from bot.tg import FakeTg
from bot.handlers import load_all
db.init_db(); load_all()
db.set_setting('open_hour', 0); db.set_setting('close_hour', 24)  # tests must not depend on the clock
db.run("CREATE TRIGGER IF NOT EXISTS t_open AFTER INSERT ON shops WHEN NEW.open_time='07:00' AND NEW.close_time='20:00' "
       "BEGIN UPDATE shops SET open_time='00:00', close_time='23:59' WHERE id=NEW.id; END")
tg = FakeTg(); runtime.set_tg(tg)
_uid = itertools.count(1000)

def frm(uid, name=None):
    return {"id": uid, "first_name": name or f"U{uid}", "username": f"u{uid}"}

def msg(uid, text=None, **kw):
    m = {"message_id": next(_uid), "from": frm(uid), "chat": {"id": uid, "type": "private"}, "date": 0}
    if text is not None: m["text"] = text
    m.update(kw)
    core.process_update({"update_id": next(_uid), "message": m}, tg)

def click(uid, data, mid=5):
    core.process_update({"update_id": next(_uid), "callback_query": {
        "id": str(next(_uid)), "from": frm(uid), "data": data,
        "message": {"message_id": mid, "chat": {"id": uid, "type": "private"}}}}, tg)

def loc(uid, lat, lng):
    msg(uid, location={"latitude": lat, "longitude": lng})

def photo(uid, fid="F1", uniq="U1"):
    msg(uid, photo=[{"file_id": fid, "file_unique_id": uniq}])
