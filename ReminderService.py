import logging
from datetime import datetime, timedelta

from BotService import _telegram_request
from GtfsFeed import TIMEZONE


LOG = logging.getLogger("tashkent_bus_reminders")


def process_due_reminders(feed, store, token, now=None, sender=None):
    now = now or datetime.now(TIMEZONE)
    sender = sender or _telegram_request
    sent = 0
    for reminder in store.active():
        try:
            route, stop, arrivals = feed.arrivals_for_stop(
                reminder["stop_id"], reminder["route_id"], now=now, limit=1
            )
        except ValueError:
            continue
        if not arrivals:
            continue
        arrival_at, _trip_id = arrivals[0]
        arrival_key = arrival_at.isoformat()
        if reminder.get("last_notified_arrival") == arrival_key:
            continue
        notify_at = arrival_at - timedelta(minutes=reminder["lead_minutes"])
        if notify_at > now or arrival_at < now:
            continue
        minutes_left = max(0, int((arrival_at - now).total_seconds() // 60))
        text = (
            f"🚌 {feed._route_label(route)} avtobusi {stop['stop_name']} bekatiga "
            f"taxminan {minutes_left} daqiqada keladi "
            f"({arrival_at.strftime('%H:%M')}). Bu GTFS jadvali bo‘yicha; "
            "jonli GPS prognozi emas."
        )
        try:
            sender(
                token,
                "sendMessage",
                {"chat_id": reminder["chat_id"], "text": text},
            )
        except Exception:
            LOG.exception("Eslatmani Telegram orqali yuborib bo‘lmadi")
            continue
        store.mark_notified(reminder["reminder_id"], arrival_key)
        sent += 1
    return sent