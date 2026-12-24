"""Selling: what a company that sells Odoo Solutions to its customers does in its panel.

    gate.py           selling needs the hub's lease; without it, read-only after SALES_LEASE_GRACE_HOURS
    team.py           the approval layers of orders and their members, demo specialists, suggestion leads
    orders.py         a customer's order and its approval chain: finance layers, then technical layers
    install.py        installing the sold modules after the last approval, uninstalling them at the end (jobs)
    subscriptions.py  until when a customer may use what it bought; reminders and the end (backup first)
    demos.py          "Book a demo": the request queue, free specialists, bookings, reminders, the .ics file
    products_hook.py  the one place a demo instance is asked of the Products feature, when it is there
    store_report.py   the progress of the orders the hub's store pushed, reported back to it (with the panel's
                      subscription id), sent again by the timer when the hub could not take it
    suggestions.py    the Suggestions board of the company's own people
    brand.py          the company's name and logo on the e-mails its customers get
    notify.py         the e-mails (mail/catalog_sales.py)
    hours.py          working hours, slots and the end of a day in a time zone

The API is in web/v1/orders.py, demo_requests.py, subscriptions.py and suggestions.py; docs/PANEL_API.md lists it.
run_forever() is the timer: started once in the panel's leader process (background.py).
"""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)
TICK_SECONDS = 60
WAKE = threading.Event()


def listen() -> None:
    """Follow the jobs that create demo instances (called once when the panel starts)."""
    from sudoo.core import jobs

    from . import demos

    jobs.on_end(demos.job_ended)


def run_forever() -> None:
    """Every minute: demo reminders; every SUBSCRIPTION_CHECK_MINUTES: subscription reminders and ends, and the store's
    progress reports and the sales on hold the hub did not take. Each round
    is safe to run twice (what it sends and starts is claimed in the storage first)."""
    from sudoo.config import settings  # late: config.py imports hours.py of this package
    from sudoo.products import status as product_status

    from . import demos, provision, store_report, subscriptions

    last = 0.0
    while True:
        try:
            demos.remind()
        except Exception:  # noqa: BLE001 - the loop survives anything; the next round tries again
            log.exception("demo reminders")
        try:
            provision.advance()  # instances for approved orders, installs, the orders waiting for capacity
        except Exception:  # noqa: BLE001
            log.exception("order provisioning")
        try:
            demos.mail_ready()  # "Your demo is ready", once per demo (also sent at once when its creation ends)
        except Exception:  # noqa: BLE001
            log.exception("demo ready e-mails")
        if time.monotonic() - last >= int(settings.subscription_check_minutes) * 60:
            last = time.monotonic()
            try:
                subscriptions.sweep()
            except Exception:  # noqa: BLE001
                log.exception("subscriptions")
            try:
                store_report.resend()
            except Exception:  # noqa: BLE001
                log.exception("store reports")
            try:
                product_status.settle_sales()
            except Exception:  # noqa: BLE001
                log.exception("sales on hold")
        WAKE.wait(TICK_SECONDS)
        WAKE.clear()
