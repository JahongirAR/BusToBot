import json
import logging
import time
import urllib.error
import urllib.request

LOG = logging.getLogger("tashkent_bus_bot")


class TelegramAPIError(RuntimeError):
    def __init__(self, error_code, description):
        self.error_code = error_code
        super().__init__(f"Telegram API xatosi ({error_code}): {description}")


def _telegram_request(token, method, payload):
    url = f"https://api.telegram.org/bot{token}/{method}"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            result = json.loads(error.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            result = {}
        if not isinstance(result, dict):
            result = {}
        description = result.get("description", f"HTTP {error.code}")
        description = str(description).replace(token, "[token]")
        raise TelegramAPIError(
            result.get("error_code", error.code), description
        ) from None
    if not isinstance(result, dict):
        raise RuntimeError("Telegram API noto‘g‘ri javob qaytardi.")
    if not result.get("ok"):
        description = str(result.get("description", "So‘rov bajarilmadi."))
        description = description.replace(token, "[token]")
        raise TelegramAPIError(result.get("error_code", "noma’lum"), description)
    return result["result"]


def _handle_message(feed, text):
    command, _, argument = text.strip().partition(" ")
    command = command.split("@", 1)[0].casefold()
    argument = argument.strip()

    if command in {"/start", "/help"}:
        return (
            "Assalomu alaykum! Toshkent avtobus jadvali botiga xush kelibsiz.\n\n"
            "Open tugmasini bosib mini app va xaritani oching. U yerda bekatni "
            "tanlab, eslatma qo‘shishingiz mumkin.\n\n"
            "/routes — yo‘nalishlar ro‘yxati\n"
            "/route <raqam> — yo‘nalish bekatlari\n"
            "/arrival <raqam> <bekat> — bekatga keyingi qatnovlar\n\n"
            "Kelish vaqtlari GTFS jadvali bo‘yicha; real vaqt GPS prognozi emas."
        )
    if command == "/routes":
        try:
            page = int(argument) if argument else 1
        except ValueError:
            return "Foydalanish: /routes yoki /routes 2"
        if page < 1:
            return "Sahifa raqami 1 yoki undan katta bo‘lishi kerak."
        page_size = 25
        page_count = max(1, (len(feed.routes) + page_size - 1) // page_size)
        if page > page_count:
            return f"Bu sahifa yo‘q. Oxirgi sahifa: {page_count}."
        routes = feed.list_routes(
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        lines = [f"Yo‘nalishlar ({page}/{page_count}):", *routes]
        if page < page_count:
            lines.append(f"\nKeyingi sahifa: /routes {page + 1}")
        return "\n".join(lines)
    if command == "/route":
        if not argument:
            return "Foydalanish: /route 67"
        route, itineraries = feed.route_stops(argument)
        lines = [f"{feed._route_label(route)} yo‘nalishi bekatlari:"]
        for index, stops in enumerate(itineraries, 1):
            lines.append(f"\nQatnov varianti {index}:")
            lines.extend(
                f"{stop_index}. {name}"
                for stop_index, name in enumerate(stops, 1)
            )
        return "\n".join(lines)
    if command == "/arrival":
        route_query, _, stop_query = argument.partition(" ")
        if not route_query or not stop_query:
            return "Foydalanish: /arrival 67 Mustaqillik maydoni"
        route, stops, arrivals = feed.arrivals(route_query, stop_query)
        stop_name = stops[0]["stop_name"]
        lines = [
            f"{feed._route_label(route)} — {stop_name}",
            "Keyingi rejalashtirilgan kelish vaqtlari:",
        ]
        lines.extend(
            f"• {arrival_at.strftime('%H:%M')}"
            for arrival_at, _trip_id in arrivals
        )
        return "\n".join(lines)
    return "Buyruq topilmadi. Yordam uchun /help yuboring."


def run_polling(feed, token, mini_app_url=None):
    try:
        _telegram_request(token, "deleteWebhook", {"drop_pending_updates": False})
    except TelegramAPIError as error:
        if str(error.error_code) == "401":
            raise RuntimeError(
                "TELEGRAM_BOT_TOKEN noto‘g‘ri yoki bekor qilingan."
            ) from None
        LOG.error("Telegram webhookini tozalab bo‘lmadi: %s", error)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        LOG.error(
            "Telegram webhook holatini tekshirishda aloqa xatosi (%s)",
            type(error).__name__,
        )

    if mini_app_url:
        try:
            _telegram_request(
                token,
                "setChatMenuButton",
                {
                    "menu_button": {
                        "type": "web_app",
                        "text": "Open",
                        "web_app": {"url": mini_app_url},
                    }
                },
            )
        except (
            urllib.error.URLError,
            TelegramAPIError,
            RuntimeError,
            TimeoutError,
            json.JSONDecodeError,
        ) as error:
            LOG.error("Mini app menyu tugmasini sozlab bo‘lmadi: %s", error)

    offset = None
    while True:
        try:
            updates = _telegram_request(
                token,
                "getUpdates",
                {"timeout": 30, "offset": offset},
            )
            for update in updates:
                message = update.get("message", {})
                chat_id = message.get("chat", {}).get("id")
                text = message.get("text", "")
                if chat_id and text:
                    try:
                        answer = _handle_message(feed, text)
                    except ValueError as error:
                        answer = str(error)
                    payload = {"chat_id": chat_id, "text": answer}
                    if (
                        text.strip().split(" ", 1)[0].split("@", 1)[0] == "/start"
                        and mini_app_url
                    ):
                        payload["reply_markup"] = {
                            "inline_keyboard": [
                                [
                                    {
                                        "text": "Open",
                                        "web_app": {"url": mini_app_url},
                                    }
                                ]
                            ]
                        }
                    _telegram_request(token, "sendMessage", payload)
                offset = update["update_id"] + 1
        except (
            urllib.error.URLError,
            TelegramAPIError,
            TimeoutError,
            json.JSONDecodeError,
        ) as error:
            if isinstance(error, TelegramAPIError) and str(error.error_code) == "401":
                raise RuntimeError(
                    "TELEGRAM_BOT_TOKEN noto‘g‘ri yoki bekor qilingan."
                ) from None
            LOG.error("Telegram bilan aloqa xatosi: %s", error)
            time.sleep(3)