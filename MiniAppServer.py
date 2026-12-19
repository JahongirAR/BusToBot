import hashlib
import hmac
import json
import mimetypes
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, parse_qs, urlsplit

MAP_URL = (
    "https://yandex.uz/map-widget/v1/"
    "?l=map&ll=69.279737%2C41.311151&z=12"
)
WEB_ROOT = Path(__file__).parent / "MiniApp"
MAX_BODY_SIZE = 64 * 1024


def validate_init_data(init_data, bot_token, now=None):
    if not init_data or not bot_token:
        raise ValueError("Telegram mini app ma’lumotlari tasdiqlanmadi.")
    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    values = dict(pairs)
    if len(values) != len(pairs) or "hash" not in values:
        raise ValueError("Telegram mini app ma’lumotlari tasdiqlanmadi.")
    received_hash = values.pop("hash")
    if not re.fullmatch(r"[0-9a-f]{64}", received_hash):
        raise ValueError("Telegram mini app imzosi noto‘g‘ri.")
    values.pop("signature", None)
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise ValueError("Telegram mini app imzosi noto‘g‘ri.")
    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
        user_id = int(user["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise ValueError("Telegram foydalanuvchisi aniqlanmadi.") from None
    now = int(now if now is not None else time.time())
    if auth_date > now + 300 or now - auth_date > 86400:
        raise ValueError("Mini app sessiyasi eskirgan. Uni qayta oching.")
    return user_id


def _stop_json(stop):
    try:
        latitude = float(stop["stop_lat"])
        longitude = float(stop["stop_lon"])
    except (KeyError, TypeError, ValueError):
        latitude = longitude = None
    return {
        "id": stop["stop_id"],
        "name": stop.get("stop_name", "Noma’lum bekat"),
        "lat": latitude,
        "lon": longitude,
    }


def create_handler(feed, reminder_store, bot_token):
    class MiniAppHandler(BaseHTTPRequestHandler):
        server_version = "BusBotMiniApp/1.0"

        def __init__(self, *args, **kwargs):
            self.feed = feed
            self.reminder_store = reminder_store
            self.bot_token = bot_token
            super().__init__(*args, **kwargs)

        def log_message(self, _format, *args):
            return

        def _send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_error(self, status, message):
            self._send_json(status, {"error": message})

        def _user_id(self):
            return validate_init_data(
                self.headers.get("X-Telegram-Init-Data", ""), self.bot_token
            )

        def _serve_static(self, url_path):
            files = {
                "/": "MiniApp.html",
                "/MiniApp.html": "MiniApp.html",
                "/MiniApp.css": "MiniApp.css",
                "/MiniApp.js": "MiniApp.js",
            }
            filename = files.get(url_path)
            if not filename:
                self._send_error(404, "Sahifa topilmadi.")
                return
            try:
                body = (WEB_ROOT / filename).read_bytes()
            except OSError:
                self._send_error(404, "Mini app fayllari topilmadi.")
                return
            mime_type = mimetypes.guess_type(filename)[0] or "text/plain"
            if mime_type.startswith("text/") or mime_type in {
                "application/javascript",
                "application/json",
            }:
                mime_type += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", mime_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlsplit(self.path)
            if not parsed.path.startswith("/api/"):
                self._serve_static(parsed.path)
                return
            try:
                user_id = self._user_id()
            except ValueError as error:
                self._send_error(401, str(error))
                return
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/bootstrap":
                    result = {"map_url": MAP_URL}
                elif parsed.path == "/api/nearby":
                    latitude = _one(query, "lat")
                    longitude = _one(query, "lon")
                    nearest = self.feed.nearest_stops(
                        latitude, longitude, limit=5
                    )
                    result = {
                        "stops": [
                            {
                                **_stop_json(stop),
                                "distance_km": round(distance, 3),
                            }
                            for distance, stop in nearest
                        ]
                    }
                elif parsed.path == "/api/stops":
                    stops = self.feed.search_stops(
                        _one(query, "q", required=False), limit=30
                    )
                    result = {"stops": [_stop_json(stop) for stop in stops]}
                elif parsed.path == "/api/routes":
                    routes = self.feed.routes_for_stop(_one(query, "stop_id"))
                    result = {
                        "routes": [
                            {
                                "id": route["route_id"],
                                "label": self.feed._route_label(route),
                            }
                            for route in routes
                        ]
                    }
                elif parsed.path == "/api/arrivals":
                    route, stop, arrivals = self.feed.arrivals_for_stop(
                        _one(query, "stop_id"), _one(query, "route_id"), limit=10
                    )
                    result = {
                        "route": self.feed._route_label(route),
                        "stop": stop["stop_name"],
                        "scheduled": True,
                        "arrivals": [
                            {"time": arrival.strftime("%H:%M"), "at": arrival.isoformat()}
                            for arrival, _trip_id in arrivals
                        ],
                    }
                elif parsed.path == "/api/reminders":
                    reminders = []
                    for reminder in self.reminder_store.for_chat(user_id):
                        route = next(
                            (
                                route
                                for route in self.feed.routes
                                if route.get("route_id") == reminder["route_id"]
                            ),
                            None,
                        )
                        stop = self.feed.stops.get(reminder["stop_id"])
                        if route and stop:
                            reminders.append(
                                {
                                    **reminder,
                                    "route": self.feed._route_label(route),
                                    "stop": stop.get("stop_name", ""),
                                }
                            )
                    result = {"reminders": reminders}
                else:
                    self._send_error(404, "API manzili topilmadi.")
                    return
            except ValueError as error:
                self._send_error(400, str(error))
                return
            except Exception:
                self._send_error(500, "So‘rovni bajarib bo‘lmadi.")
                return
            self._send_json(200, result)

        def do_POST(self):
            if urlsplit(self.path).path != "/api/reminders":
                self._send_error(404, "API manzili topilmadi.")
                return
            try:
                user_id = self._user_id()
            except ValueError as error:
                self._send_error(401, str(error))
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                if content_length < 1 or content_length > MAX_BODY_SIZE:
                    raise ValueError("So‘rov hajmi noto‘g‘ri.")
                payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("Eslatma ma’lumotlari noto‘g‘ri.")
                route_id = str(payload.get("route_id", ""))
                stop_id = str(payload.get("stop_id", ""))
                lead_minutes = payload.get("lead_minutes")
                if (
                    not route_id
                    or not stop_id
                    or type(lead_minutes) is not int
                    or not 1 <= lead_minutes <= 180
                ):
                    raise ValueError("Bekat, avtobus va eslatma vaqtini tekshiring.")
                if route_id not in {
                    route["route_id"]
                    for route in self.feed.routes_for_stop(stop_id)
                }:
                    raise ValueError("Tanlangan avtobus bu bekatdan o‘tmaydi.")
                if len(self.reminder_store.for_chat(user_id)) >= 20:
                    raise ValueError("Bir vaqtda ko‘pi bilan 20 ta eslatma saqlash mumkin.")
                reminder_id = self.reminder_store.add(
                    user_id, route_id, stop_id, lead_minutes
                )
            except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
                self._send_error(400, str(error))
                return
            except Exception:
                self._send_error(500, "Eslatmani saqlab bo‘lmadi.")
                return
            self._send_json(201, {"id": reminder_id, "saved": True})

        def do_DELETE(self):
            parsed = urlsplit(self.path)
            prefix = "/api/reminders/"
            if not parsed.path.startswith(prefix):
                self._send_error(404, "API manzili topilmadi.")
                return
            try:
                user_id = self._user_id()
            except ValueError as error:
                self._send_error(401, str(error))
                return
            try:
                reminder_id = int(parsed.path[len(prefix):])
                if reminder_id < 1:
                    raise ValueError
            except ValueError:
                self._send_error(400, "Eslatma raqami noto‘g‘ri.")
                return
            if not self.reminder_store.remove(reminder_id, user_id):
                self._send_error(404, "Eslatma topilmadi.")
                return
            self._send_json(200, {"removed": True})

    return MiniAppHandler


def _one(query, key, required=True):
    value = query.get(key, [""])[0].strip()
    if required and not value:
        raise ValueError(f"{key} maydoni kerak.")
    return value


def start_server(feed, reminder_store, bot_token, host="0.0.0.0", port=8080):
    server = ThreadingHTTPServer(
        (host, int(port)), create_handler(feed, reminder_store, bot_token)
    )
    server.daemon_threads = True
    return server