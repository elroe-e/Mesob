"""Environment-driven configuration. Copy .env.example to .env and fill it in."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:  # optional: python-dotenv
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:  # pragma: no cover
    pass


def _ints(value):
    out = []
    for part in (value or "").replace(" ", "").split(","):
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def _path(value, default):
    p = value or default
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "YourDeliveryBot").lstrip("@")
BRAND = os.getenv("BRAND_NAME", "Mesob Delivery")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "change-me-webhook")
CRON_SECRET = os.getenv("CRON_SECRET", "change-me-cron")
BASE_URL = os.getenv("BASE_URL", "").rstrip("/")
ADMIN_IDS = _ints(os.getenv("ADMIN_IDS", ""))
DB_PATH = _path(os.getenv("DB_PATH"), "data/deliverybot.sqlite3")
BACKUP_DIR = _path(os.getenv("BACKUP_DIR"), "data/backups")
BACKUPS_KEEP = int(os.getenv("BACKUPS_KEEP", "14"))
BG_THREAD = os.getenv("ENABLE_BG_THREAD", "1") == "1"
TZ_OFFSET_HOURS = 3  # Ethiopia (EAT, UTC+3)
