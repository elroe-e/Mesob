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
# Vercel (test hosting): the code folder is read-only, so data goes to /tmp.
# /tmp is wiped whenever Vercel restarts the app, so data there is NOT permanent.
ON_VERCEL = bool(os.getenv("VERCEL"))
DATA_DIR = os.getenv("DATA_DIR") or ("/tmp/mesob" if ON_VERCEL else os.path.join(ROOT, "data"))
_vercel_url = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "")
BASE_URL = (os.getenv("BASE_URL") or (f"https://{_vercel_url}" if _vercel_url else "")).rstrip("/")
ADMIN_IDS = _ints(os.getenv("ADMIN_IDS", ""))
DB_PATH = _path(os.getenv("DB_PATH"), os.path.join(DATA_DIR, "deliverybot.sqlite3"))
BACKUP_DIR = _path(os.getenv("BACKUP_DIR"), os.path.join(DATA_DIR, "backups"))
BACKUPS_KEEP = int(os.getenv("BACKUPS_KEEP", "14"))
BG_THREAD = os.getenv("ENABLE_BG_THREAD", "0" if ON_VERCEL else "1") == "1"  # serverless: use the /cron URL instead
DEMO_DATA = os.getenv("DEMO_DATA", "0") == "1"  # trials only: fill an empty database with demo shops
TZ_OFFSET_HOURS = 3  # Ethiopia (EAT, UTC+3)
