"""Import every handler module so its decorators register callbacks, states, commands and hooks."""


def load_all():
    from . import customer_browse, customer_order, shop, rider, registration, admin  # noqa: F401
    from .. import strings  # noqa: F401
