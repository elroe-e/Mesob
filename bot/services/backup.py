"""Database backups (SQLite online backup API) with rotation."""
import glob
import os
import sqlite3

from .. import config, db, runtime
from ..util import eat_dt
from . import notify


def make_backup():
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    name = f"deliverybot-{eat_dt().strftime('%Y%m%d-%H%M')}.sqlite3"
    path = os.path.join(config.BACKUP_DIR, name)
    src = db.conn()
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
    files = sorted(glob.glob(os.path.join(config.BACKUP_DIR, "deliverybot-*.sqlite3")))
    for old in files[:-config.BACKUPS_KEEP]:
        try:
            os.remove(old)
        except OSError:
            pass
    return path


def backup_and_send(caption="🗄 Daily database backup"):
    path = make_backup()
    tg = runtime.get_tg()
    for aid in notify.admin_ids():
        try:
            tg.send_document(aid, path=path, filename=os.path.basename(path), caption=caption)
        except Exception:
            pass
    return path
