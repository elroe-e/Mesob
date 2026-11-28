import os, sys, tempfile
d = tempfile.mkdtemp()
os.environ.update(DB_PATH=d + "/a.db", BACKUP_DIR=d + "/b", ENABLE_BG_THREAD="0", WEBHOOK_SECRET="w", CRON_SECRET="c", ADMIN_IDS="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A
from bot import runtime
from bot.tg import FakeTg
runtime.set_tg(FakeTg())
c = A.app.test_client()
assert c.get("/health").json["ok"]
assert c.post("/webhook/bad", json={}).status_code == 404
upd = {"update_id": 1, "message": {"message_id": 1, "from": {"id": 5, "first_name": "A"}, "chat": {"id": 5, "type": "private"}, "text": "/start"}}
assert c.post("/webhook/w", json=upd).data == b"ok"
assert c.get("/cron/c").data == b"ok"
assert c.get("/cron/x").status_code == 404
print("app ok")
