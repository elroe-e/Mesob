"""Holds the process-wide Telegram client so services can notify people without passing it around."""
from . import config
from .tg import Tg

_state = {"tg": None}


def set_tg(tg):
    _state["tg"] = tg


def get_tg():
    if _state["tg"] is None:
        _state["tg"] = Tg(config.BOT_TOKEN)
    return _state["tg"]
