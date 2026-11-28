"""Minimal Telegram Bot API client (requests). A drop-in fake is provided for tests."""
import json
import logging
import time

import requests

log = logging.getLogger("bot.tg")


class TgError(Exception):
    def __init__(self, code, desc, method=""):
        super().__init__(f"{method}: {code} {desc}")
        self.code = code
        self.desc = desc or ""

    @property
    def blocked(self):
        d = self.desc.lower()
        return self.code == 403 or "bot was blocked" in d or "chat not found" in d or "user is deactivated" in d

    @property
    def not_modified(self):
        return "message is not modified" in self.desc.lower()


class Tg:
    def __init__(self, token):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}/"
        self.session = requests.Session()

    # -- low level ---------------------------------------------------------
    def call(self, method, files=None, **params):
        params = {k: v for k, v in params.items() if v is not None}
        try:
            if files:
                data = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()}
                r = self.session.post(self.base + method, data=data, files=files, timeout=(5, 30))
            else:
                r = self.session.post(self.base + method, json=params, timeout=(5, 10))
            payload = r.json()
        except requests.RequestException as e:
            raise TgError(0, f"network error: {e}", method)
        if not payload.get("ok"):
            raise TgError(payload.get("error_code", 0), payload.get("description", ""), method)
        return payload.get("result")

    # -- messages ----------------------------------------------------------
    def send_message(self, chat_id, text, kb=None, parse_mode="HTML", **kw):
        return self.call("sendMessage", chat_id=chat_id, text=text, reply_markup=kb,
                         parse_mode=parse_mode, disable_web_page_preview=True, **kw)

    def edit_message_text(self, chat_id, message_id, text, kb=None, parse_mode="HTML"):
        try:
            return self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                             reply_markup=kb, parse_mode=parse_mode, disable_web_page_preview=True)
        except TgError as e:
            if e.not_modified:
                return None
            raise

    def edit_reply_markup(self, chat_id, message_id, kb=None):
        try:
            return self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
                             reply_markup=kb or {"inline_keyboard": []})
        except TgError as e:
            if e.not_modified:
                return None
            raise

    def delete_message(self, chat_id, message_id):
        try:
            return self.call("deleteMessage", chat_id=chat_id, message_id=message_id)
        except TgError:
            return None

    def answer_callback_query(self, cq_id, text=None, alert=False):
        try:
            return self.call("answerCallbackQuery", callback_query_id=cq_id, text=text, show_alert=alert)
        except TgError:
            return None

    def send_photo(self, chat_id, photo, caption=None, kb=None, parse_mode="HTML"):
        return self.call("sendPhoto", chat_id=chat_id, photo=photo, caption=caption,
                         reply_markup=kb, parse_mode=parse_mode)

    def upload_photo(self, chat_id, data, caption=None, filename="photo.jpg"):
        """Send raw image bytes; returns (file_id, file_unique_id) of the largest size Telegram stored."""
        msg = self.call("sendPhoto", files={"photo": (filename, data)}, chat_id=chat_id, caption=caption, parse_mode="HTML")
        best = max(msg["photo"], key=lambda p: p.get("file_size", 0) or p.get("width", 0))
        return best["file_id"], best.get("file_unique_id", "")

    def send_location(self, chat_id, lat, lng, live_period=None, kb=None):
        return self.call("sendLocation", chat_id=chat_id, latitude=lat, longitude=lng,
                         live_period=live_period, reply_markup=kb)

    def edit_live_location(self, chat_id, message_id, lat, lng):
        return self.call("editMessageLiveLocation", chat_id=chat_id, message_id=message_id,
                         latitude=lat, longitude=lng)

    def stop_live_location(self, chat_id, message_id):
        try:
            return self.call("stopMessageLiveLocation", chat_id=chat_id, message_id=message_id)
        except TgError:
            return None

    def send_document(self, chat_id, path=None, data=None, filename="file", caption=None):
        if data is None:
            with open(path, "rb") as f:
                data = f.read()
        return self.call("sendDocument", files={"document": (filename, data)}, chat_id=chat_id, caption=caption)

    # -- admin / setup -----------------------------------------------------
    def set_webhook(self, url, secret_token=None):
        return self.call("setWebhook", url=url, secret_token=secret_token,
                         allowed_updates=["message", "edited_message", "callback_query"],
                         drop_pending_updates=False)

    def set_commands(self, commands):
        return self.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands])

    def get_file(self, file_id):
        return self.call("getFile", file_id=file_id)

    def download_file(self, file_path):
        r = self.session.get(f"https://api.telegram.org/file/bot{self.token}/{file_path}", timeout=(5, 20))
        if r.status_code != 200:
            raise TgError(r.status_code, "download failed", "file")
        return r.content

    def set_menu_button(self, url, text="Open"):
        return self.call("setChatMenuButton", menu_button={"type": "web_app", "text": text, "web_app": {"url": url}})

    def get_me(self):
        return self.call("getMe")


class FakeTg(Tg):
    """Records every call; no network. Used by the test-suite and dry runs."""

    def __init__(self):
        super().__init__("fake")
        self.calls = []
        self._mid = 1000
        self.fail_for = set()  # chat ids that behave like 'bot was blocked'

    def call(self, method, files=None, **params):
        params = {k: v for k, v in params.items() if v is not None}
        cid = params.get("chat_id")
        if cid in self.fail_for and method.startswith(("send", "edit")):
            raise TgError(403, "Forbidden: bot was blocked by the user", method)
        self._mid += 1
        self.calls.append({"method": method, "files": bool(files), **params})
        if method == "sendPhoto" and files:
            blob = files["photo"][1]
            import hashlib
            h = hashlib.md5(blob).hexdigest()
            return {"message_id": self._mid, "chat": {"id": cid},
                    "photo": [{"file_id": "FAKEUP" + h, "file_unique_id": "U" + h, "file_size": len(blob)}]}
        if method in ("sendMessage", "sendPhoto", "sendLocation", "sendDocument"):
            return {"message_id": self._mid, "chat": {"id": cid}}
        return True

    def get_file(self, file_id):
        return {"file_path": "photos/fake.jpg"}

    def download_file(self, file_path):
        return b"\xff\xd8\xff\xd9"

    # -- test helpers --------------------------------------------------------
    def sent(self, chat_id=None, method="sendMessage"):
        return [c for c in self.calls if c["method"] == method and (chat_id is None or c.get("chat_id") == chat_id)]

    def last_text(self, chat_id=None):
        for c in reversed(self.calls):
            if c["method"] in ("sendMessage", "editMessageText") and (chat_id is None or c.get("chat_id") == chat_id):
                return c.get("text", "")
        return ""

    def last_kb(self, chat_id=None):
        for c in reversed(self.calls):
            if c["method"] in ("sendMessage", "editMessageText", "sendPhoto") and (chat_id is None or c.get("chat_id") == chat_id):
                return c.get("reply_markup")
        return None

    def clear(self):
        self.calls.clear()
