"""Flask entry point: Telegram webhook, scheduler endpoint, health check."""
import logging

from flask import Flask, abort, request, jsonify

from bot import config, core, db, runtime, tasks
from bot.handlers import load_all
from bot.tg import Tg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

COMMANDS = [("start", "Open the app"), ("lang", "Change language"), ("help", "Help & support"), ("id", "Show my Telegram ID")]

app = Flask(__name__)
db.init_db()
if config.DEMO_DATA:
    from bot import demo
    demo.seed()
load_all()
from bot.miniapp import bp as miniapp_bp
app.register_blueprint(miniapp_bp)
from bot.public import pub as public_bp
app.register_blueprint(public_bp)
runtime.set_tg(Tg(config.BOT_TOKEN))
if config.BG_THREAD:
    tasks.start_background()


@app.after_request
def _compress(resp):
    """gzip text responses (JSON/HTML/JS) when the browser accepts it."""
    try:
        if (resp.status_code == 200 and "gzip" in request.headers.get("Accept-Encoding", "")
                and resp.mimetype in ("application/json", "text/html", "application/javascript", "text/javascript", "text/css")
                and "Content-Encoding" not in resp.headers):
            resp.direct_passthrough = False  # static files are sent as streams; read them so we can compress
            data = resp.get_data()
            if len(data) > 300:
                import gzip
                resp.set_data(gzip.compress(data, 5))
                resp.headers["Content-Encoding"] = "gzip"
                resp.headers["Vary"] = "Accept-Encoding"
    except Exception:  # noqa
        pass
    return resp


@app.route("/health")
def health():
    return jsonify(ok=True)


@app.route(f"/webhook/<secret>", methods=["POST"])
def webhook(secret):
    if secret != config.WEBHOOK_SECRET:
        abort(404)
    upd = request.get_json(force=True, silent=True) or {}
    core.process_update(upd)
    return "ok"


@app.route("/cron/<secret>")
def cron(secret):
    if secret != config.CRON_SECRET:
        abort(404)
    return tasks.tick()


@app.route("/setup/<secret>")
def setup(secret):
    """Open once after deploying: registers the webhook and the command menu."""
    if secret != config.CRON_SECRET:
        abort(404)
    tg = runtime.get_tg()
    url = f"{config.BASE_URL}/webhook/{config.WEBHOOK_SECRET}"
    tg.set_webhook(url)
    tg.set_commands(COMMANDS)
    try:
        tg.set_menu_button(f"{config.BASE_URL}/app", "🛍 Order")
    except Exception as e:  # menu button is optional
        log.warning("menu button not set: %s", e)
    return f"Webhook set to {url}\nMini App: {config.BASE_URL}/app"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
