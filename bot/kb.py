"""Inline / reply keyboard builders."""
from .i18n import t


def btn(text, data):
    return {"text": text, "callback_data": data}


def link(text, url):
    return {"text": text, "url": url}


def webapp(text, url):
    return {"text": text, "web_app": {"url": url}}


def kb(*rows):
    rows = [[b for b in r if b] for r in rows if r]
    return {"inline_keyboard": [r for r in rows if r]}


def reply_kb(rows, one_time=True, placeholder=None):
    out = {"keyboard": rows, "resize_keyboard": True, "one_time_keyboard": one_time}
    if placeholder:
        out["input_field_placeholder"] = placeholder
    return out


def loc_btn(text):
    return {"text": text, "request_location": True}


def contact_btn(text):
    return {"text": text, "request_contact": True}


REMOVE = {"remove_keyboard": True}


def nav_row(lang, page, has_prev, has_next, cb_fmt):
    """cb_fmt like 's:list:3:{p}' -> prev/next buttons."""
    row = []
    if has_prev:
        row.append(btn(t(lang, "btn_prev"), cb_fmt.format(p=page - 1)))
    if has_next:
        row.append(btn(t(lang, "btn_next"), cb_fmt.format(p=page + 1)))
    return row


def back_home(lang, back=None):
    row = []
    if back:
        row.append(btn(t(lang, "btn_back"), back))
    row.append(btn(t(lang, "btn_home"), "m:home"))
    return row


def stars_row(prefix):
    """prefix like 'rt:shop:12' -> 1..5 stars"""
    return [btn("⭐" * i if i <= 3 else f"{i}⭐", f"{prefix}:{i}") for i in range(1, 6)]
