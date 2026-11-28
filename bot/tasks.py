"""Scheduler. Call tick() every minute (cron-job.org hitting /cron/<secret>, plus optional background thread)."""
import logging
import sys
import threading
import time

from . import db
from .i18n import t
from .kb import btn, kb
from .services import alerts, backup, broadcasts, dispatch, fraud, notify, orders as osvc, reports
from .util import now, eat_dt, eat_date, esc

log = logging.getLogger("bot.tasks")
_lock = threading.Lock()


def unpaid_timeout():
    cutoff = now() - db.setting("pay_timeout_min") * 60
    for o in db.q("SELECT id FROM orders WHERE status='awaiting_payment' AND created_at<?", (cutoff,)):
        osvc.cancel(o["id"], "Payment not received in time", by="system")


def shop_alerts():
    ts = now()
    for o in db.q("SELECT * FROM orders WHERE status='awaiting_shop'"):
        # scheduled orders wait for the shop until their prep window opens
        if ts - o["paid_at"] >= db.setting("shop_timeout_min") * 60:
            osvc.cancel(o["id"], "Shop did not respond in time", by="system", rejected=True)
            notify.admins(f"⏰ Order #{o['code']} auto-cancelled: shop {o['shop_id']} did not respond.")
            continue
        shop = db.get("shops", o["shop_id"])
        if alerts.due(o, shop, ts):
            db.update("orders", "id", o["id"], last_shop_alert=ts, shop_alerts=o["shop_alerts"] + 1)
            o = db.get("orders", o["id"])
            alerts.send_shop_alert(o)
            alerts.maybe_escalate(o, o["shop_alerts"] - 1)


def no_rider_alerts():
    ts = now()
    wait = db.setting("no_rider_alert_min") * 60
    for o in db.q("SELECT * FROM orders WHERE rider_id=0 AND status IN ('preparing','ready') AND dispatch_at>0 "
                  "AND dispatch_at<=? AND rider_alert_sent=0", (ts - wait,)):
        db.update("orders", "id", o["id"], rider_alert_sent=1)
        notify.admins(f"🛵❗ No rider took order #{o['code']} yet.", kb([btn("🛵 Assign", f"ad:asg:{o['id']}")]))


def late_flags():
    grace = db.setting("late_grace_min") * 60
    for o in db.q("SELECT * FROM orders WHERE status IN ('preparing','ready','picked_up') AND promised_at>0 "
                  "AND late_flag=0 AND promised_at+?<?", (grace, now())):
        db.update("orders", "id", o["id"], late_flag=1)
        notify.admins(f"⏰ Order #{o['code']} is running late.", kb([btn("🧾 Open", f"ad:ord:{o['id']}")]))
        notify.key_to_user(o["customer_id"], "late_sorry", code=o["code"])


def _once_per_day(job, hour, fn):
    d = eat_dt()
    today = eat_date()
    if d.hour < hour:
        return
    row = db.one("SELECT last_date FROM daily_jobs WHERE job=?", (job,))
    if row and row["last_date"] == today:
        return
    db.run("INSERT INTO daily_jobs(job,last_date) VALUES(?,?) ON CONFLICT(job) DO UPDATE SET last_date=excluded.last_date",
           (job, today))
    try:
        fn()
    except Exception:
        log.exception("daily job %s failed", job)


def send_reminders():
    d = eat_dt()
    key = f"{d.month:02d}-{d.day:02d}"
    for r in db.q("SELECT * FROM reminders WHERE remind_on=?", (key,)):
        shop = db.get("shops", r["shop_id"])
        if shop and shop["status"] == "active":
            lang = notify.lang_of(r["user_id"])
            notify.push(r["user_id"], t(lang, "reminder_msg", shop=esc(shop["name"])),
                           kb([btn(t(lang, "btn_order"), f"s:shop:{shop['id']}")]))


def nightly():
    notify.admins(reports.nightly_text())


def cleanup():
    db.run("DELETE FROM updates_seen WHERE created_at<?", (now() - 3 * 86400,))
    db.run("DELETE FROM chat_log WHERE created_at<?", (now() - 30 * 86400,))


def tick():
    if not _lock.acquire(blocking=False):
        return "busy"
    try:
        for fn in (unpaid_timeout, shop_alerts, dispatch.expire_stale, alerts.nudge_rider_offers, no_rider_alerts, late_flags, broadcasts.run_scheduled):
            try:
                fn()
            except Exception:
                log.exception("task %s failed", fn.__name__)
                __import__("bot.core", fromlist=["x"]).report_error("cron " + fn.__name__, sys.exc_info()[1])
        _once_per_day("reminders", 9, send_reminders)
        _once_per_day("nightly", 22, nightly)
        _once_per_day("backup", 2, backup.backup_and_send)
        _once_per_day("cleanup", 3, cleanup)
        _once_per_day("fraud", 4, fraud.scan)
        return "ok"
    finally:
        _lock.release()


def start_background(interval=30):
    def loop():
        while True:
            time.sleep(interval)
            try:
                tick()
            except Exception:
                log.exception("background tick failed")
    th = threading.Thread(target=loop, daemon=True, name="bot-tick")
    th.start()
    return th
