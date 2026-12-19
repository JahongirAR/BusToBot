import getpass
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from BotService import run_polling
from GtfsFeed import GTFSFeed
from MiniAppServer import start_server
from ReminderService import process_due_reminders
from ReminderStore import ReminderStore


LOG = logging.getLogger("tashkent_bus_bot")


def _load_dotenv(path=None):
    env_path = Path(path) if path else Path(__file__).with_name(".env")
    if not env_path.is_file():
        return
    with env_path.open(encoding="utf-8") as env_file:
        for line_number, line in enumerate(env_file, 1):
            entry = line.strip()
            if not entry or entry.startswith("#"):
                continue
            if entry.startswith("export "):
                entry = entry[7:].lstrip()
            if "=" not in entry:
                raise ValueError(f".env faylida {line_number}-qator noto‘g‘ri.")
            name, value = (part.strip() for part in entry.split("=", 1))
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                raise ValueError(f".env faylida {line_number}-qator noto‘g‘ri.")
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            elif value.startswith(("'", '"')) or value.endswith(("'", '"')):
                raise ValueError(f".env faylida {line_number}-qator noto‘g‘ri.")
            if not os.environ.get(name):
                os.environ[name] = value


def _get_bot_token():
    _load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if token:
        return token
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN ni .env fayliga yozing yoki muhit "
            "o‘zgaruvchisida sozlang."
        )
    token = getpass.getpass("Telegram bot tokenini kiriting (kiritish yashiriladi): ").strip()
    if not token:
        raise RuntimeError("Telegram bot tokeni kiritilmadi.")
    return token


def _resolve_feed_path(feed_path):
    path = Path(feed_path).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(
            f"GTFS fayli topilmadi: {path}. GTFS ZIP faylini loyiha papkasiga "
            "joylang yoki .env faylida GTFS_FILE qiymatiga mavjud faylning "
            "to‘liq yo‘lini ko‘rsating."
        )
    return path


def _reminder_loop(feed, store, token):
    while True:
        try:
            process_due_reminders(feed, store, token)
        except Exception:
            LOG.exception("Eslatmalarni tekshirishda xatolik")
        time.sleep(15)


def run_bot():
    token = _get_bot_token()
    feed_path = _resolve_feed_path(os.getenv("GTFS_FILE", "tashkent_gtfs.zip"))
    mini_app_url = os.getenv("MINI_APP_URL", "").strip()
    if mini_app_url:
        parsed_url = urlsplit(mini_app_url)
        if (
            parsed_url.scheme != "https"
            or not parsed_url.netloc
            or parsed_url.path not in {"", "/"}
        ):
            raise RuntimeError(
                "MINI_APP_URL Telegram uchun HTTPS domenining bosh sahifasi bo‘lishi kerak."
            )
        mini_app_url = f"https://{parsed_url.netloc}/"

    feed = GTFSFeed(feed_path)
    reminder_store = ReminderStore(
        os.getenv("REMINDERS_DB", "BusReminders.sqlite3")
    )
    server = start_server(
        feed,
        reminder_store,
        token,
        host=os.getenv("MINI_APP_HOST", "0.0.0.0"),
        port=int(os.getenv("MINI_APP_PORT", "8080")),
    )
    threading.Thread(
        target=server.serve_forever,
        name="MiniAppServer",
        daemon=True,
    ).start()
    threading.Thread(
        target=_reminder_loop,
        args=(feed, reminder_store, token),
        name="ReminderWorker",
        daemon=True,
    ).start()
    LOG.info("Bot ishga tushdi; GTFS fayli: %s", feed_path)
    LOG.info(
        "Mini app serveri %s:%s da ishga tushdi",
        server.server_address[0],
        server.server_address[1],
    )
    if not mini_app_url:
        LOG.warning(
            "Telegram Open tugmasi uchun MINI_APP_URL HTTPS manzilini sozlang."
        )
    run_polling(feed, token, mini_app_url or None)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_bot()