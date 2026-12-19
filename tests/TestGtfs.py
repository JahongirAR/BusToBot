import csv
import io
import os
import hashlib
import hmac
import json
import tempfile
import threading
import time
import unittest
import zipfile
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from unittest.mock import Mock, patch

from BusBot import _get_bot_token, _load_dotenv, _resolve_feed_path, run_bot
from CreateTestGtfs import create_test_feed
from BotService import (
    TelegramAPIError,
    _handle_message,
    _telegram_request,
    run_polling,
)
from GtfsFeed import GTFSFeed
from MiniAppServer import start_server, validate_init_data
from ReminderService import process_due_reminders
from ReminderStore import ReminderStore


class BotTokenTests(unittest.TestCase):
    def test_loads_token_from_dotenv_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(
                "# comment\nTELEGRAM_BOT_TOKEN='file-token'\nGTFS_FILE=feed.zip\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                _load_dotenv(env_path)
                self.assertEqual(os.environ["TELEGRAM_BOT_TOKEN"], "file-token")
                self.assertEqual(os.environ["GTFS_FILE"], "feed.zip")

    def test_environment_value_overrides_dotenv_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text("TELEGRAM_BOT_TOKEN=file-token\n", encoding="utf-8")
            with patch.dict(
                os.environ, {"TELEGRAM_BOT_TOKEN": "process-token"}, clear=True
            ):
                _load_dotenv(env_path)
                self.assertEqual(
                    os.environ["TELEGRAM_BOT_TOKEN"], "process-token"
                )
            with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}, clear=True):
                _load_dotenv(env_path)
                self.assertEqual(os.environ["TELEGRAM_BOT_TOKEN"], "file-token")

    def test_uses_environment_token_without_prompting(self):
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": " env-token "}, clear=True), patch(
            "BusBot._load_dotenv"
        ), patch("BusBot.getpass.getpass") as prompt:
            self.assertEqual(_get_bot_token(), "env-token")

        prompt.assert_not_called()

    def test_prompts_for_token_in_interactive_terminal(self):
        stdin = Mock()
        stdin.isatty.return_value = True
        stderr = Mock()
        stderr.isatty.return_value = True
        with patch.dict(os.environ, {}, clear=True), patch(
            "BusBot._load_dotenv"
        ), patch(
            "BusBot.sys.stdin", stdin
        ), patch("BusBot.sys.stderr", stderr), patch(
            "BusBot.getpass.getpass", return_value="terminal-token"
        ) as prompt:
            token = _get_bot_token()

        self.assertEqual(token, "terminal-token")
        prompt.assert_called_once()

    def test_requires_environment_token_without_interactive_terminal(self):
        stdin = Mock()
        stdin.isatty.return_value = False
        stderr = Mock()
        stderr.isatty.return_value = False
        with patch.dict(os.environ, {}, clear=True), patch(
            "BusBot._load_dotenv"
        ), patch(
            "BusBot.sys.stdin", stdin
        ), patch("BusBot.sys.stderr", stderr), patch(
            "BusBot.getpass.getpass"
        ) as prompt:
            with self.assertRaisesRegex(RuntimeError, r"\.env fayliga"):
                _get_bot_token()

        prompt.assert_not_called()


class BotStartupTests(unittest.TestCase):
    def test_resolves_relative_feed_path_from_project_directory(self):
        with tempfile.TemporaryDirectory() as project_directory:
            with tempfile.TemporaryDirectory() as working_directory:
                project_path = Path(project_directory)
                feed_path = project_path / "tashkent_gtfs.zip"
                feed_path.write_bytes(b"feed")
                with patch(
                    "BusBot.__file__", str(project_path / "BusBot.py")
                ), patch(
                    "BusBot.Path.cwd", return_value=Path(working_directory)
                ):
                    resolved = _resolve_feed_path("tashkent_gtfs.zip")

        self.assertEqual(resolved, feed_path)

    def test_missing_feed_error_explains_how_to_configure_it(self):
        with tempfile.TemporaryDirectory() as project_directory:
            with patch(
                "BusBot.__file__", str(Path(project_directory) / "BusBot.py")
            ):
                with self.assertRaises(FileNotFoundError) as raised:
                    _resolve_feed_path("missing.zip")

        self.assertIn("GTFS_FILE", str(raised.exception))
        self.assertIn("to‘liq yo‘l", str(raised.exception))

    def test_reads_token_from_standard_environment_variable(self):
        with patch.dict(
            os.environ,
            {
                "TELEGRAM_BOT_TOKEN": "test-token",
                "GTFS_FILE": "feed.zip",
                "MINI_APP_URL": "",
                "MINI_APP_PORT": "0",
            },
            clear=True,
        ), ExitStack() as stack:
            feed_factory = stack.enter_context(patch("BusBot.GTFSFeed"))
            resolve_feed_path = stack.enter_context(
                patch("BusBot._resolve_feed_path", return_value="feed.zip")
            )
            stack.enter_context(patch("BusBot.ReminderStore"))
            server_factory = stack.enter_context(patch("BusBot.start_server"))
            stack.enter_context(patch("BusBot.threading.Thread"))
            run_polling = stack.enter_context(patch("BusBot.run_polling"))
            server_factory.return_value.server_address = ("127.0.0.1", 8080)

            run_bot()

        feed_factory.assert_called_once_with("feed.zip")
        resolve_feed_path.assert_called_once_with("feed.zip")
        run_polling.assert_called_once_with(
            feed_factory.return_value, "test-token", None
        )


class TelegramConnectionTests(unittest.TestCase):
    def test_polling_removes_webhook_and_retries_api_errors(self):
        calls = []

        def telegram_request(_token, method, _payload):
            calls.append(method)
            if method == "getUpdates":
                raise TelegramAPIError(500, "Temporary Telegram API error")
            return True

        class StopRetry(Exception):
            pass

        with patch("BotService._telegram_request", side_effect=telegram_request), patch(
            "BotService.time.sleep", side_effect=StopRetry
        ):
            with self.assertRaises(StopRetry):
                run_polling(None, "test-token")

        self.assertEqual(calls, ["deleteWebhook", "getUpdates"])

    def test_polling_retries_update_if_message_delivery_fails(self):
        offsets = []
        send_attempts = []
        update = {
            "update_id": 41,
            "message": {"chat": {"id": 7}, "text": "/help"},
        }

        def telegram_request(_token, method, payload):
            if method == "getUpdates":
                offsets.append(payload["offset"])
                if len(offsets) <= 2:
                    return [update]
                raise TelegramAPIError(500, "Stop polling test")
            if method == "sendMessage":
                send_attempts.append(payload)
                if len(send_attempts) == 1:
                    raise TelegramAPIError(500, "Temporary delivery failure")
                return True
            return True

        class StopRetry(Exception):
            pass

        with patch("BotService._telegram_request", side_effect=telegram_request), patch(
            "BotService.time.sleep", side_effect=[None, StopRetry]
        ):
            with self.assertRaises(StopRetry):
                run_polling(None, "test-token")

        self.assertEqual(offsets, [None, None, 42])
        self.assertEqual(len(send_attempts), 2)

    def test_invalid_token_fails_before_polling(self):
        calls = []

        def telegram_request(_token, method, _payload):
            calls.append(method)
            raise TelegramAPIError(401, "Unauthorized")

        with patch("BotService._telegram_request", side_effect=telegram_request):
            with self.assertRaisesRegex(RuntimeError, "TELEGRAM_BOT_TOKEN"):
                run_polling(None, "invalid-token")

        self.assertEqual(calls, ["deleteWebhook"])

    def test_http_error_does_not_expose_bot_token(self):
        token = "123456:secret-token"
        url = f"https://api.telegram.org/bot{token}/getMe"
        error = HTTPError(
            url,
            401,
            "Unauthorized",
            None,
            io.BytesIO(b'{"ok":false,"error_code":401,"description":"Unauthorized"}'),
        )
        with patch("BotService.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(TelegramAPIError) as raised:
                _telegram_request(token, "getMe", {})

        self.assertNotIn(token, str(raised.exception))
        self.assertIn("401", str(raised.exception))


class GTFSFeedTests(unittest.TestCase):
    @staticmethod
    def _init_data(token, user_id):
        fields = {
            "auth_date": str(int(time.time())),
            "user": json.dumps({"id": user_id}, separators=(",", ":")),
        }
        check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(fields.items())
        )
        secret_key = hmac.new(
            b"WebAppData", token.encode("utf-8"), hashlib.sha256
        ).digest()
        fields["hash"] = hmac.new(
            secret_key, check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return urlencode(fields)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.feed_path = Path(self.temp_dir.name) / "feed.zip"
        tables = {
            "routes.txt": [
                ["route_id", "route_short_name", "route_long_name"],
                ["route-67", "67", "Chorsu — Yunusobod"],
                *[
                    [f"route-{number}", str(number), f"Yo‘nalish {number}"]
                    for number in range(68, 93)
                ],
            ],
            "stops.txt": [
                ["stop_id", "stop_name", "stop_lat", "stop_lon"],
                ["chorsu", "Chorsu", "41.311151", "69.279737"],
                ["minor", "Minor", "41.315", "69.28"],
            ],
            "trips.txt": [
                ["route_id", "service_id", "trip_id"],
                ["route-67", "daily", "trip-1"],
                ["route-67", "daily", "trip-2"],
                ["route-67", "daily", "trip-overnight"],
            ],
            "calendar.txt": [
                [
                    "service_id",
                    "monday",
                    "tuesday",
                    "wednesday",
                    "thursday",
                    "friday",
                    "saturday",
                    "sunday",
                    "start_date",
                    "end_date",
                ],
                ["daily", "1", "1", "1", "1", "1", "1", "1", "20240101", "20241231"],
            ],
            "stop_times.txt": [
                ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
                ["trip-1", "09:10:00", "09:10:00", "chorsu", "1"],
                ["trip-1", "09:15:00", "09:15:00", "minor", "2"],
                ["trip-2", "09:40:00", "09:40:00", "chorsu", "1"],
                ["trip-overnight", "25:15:00", "25:15:00", "chorsu", "1"],
            ],
        }
        with zipfile.ZipFile(self.feed_path, "w") as archive:
            for name, rows in tables.items():
                content = StringIO()
                csv.writer(content).writerows(rows)
                archive.writestr(name, content.getvalue())
        self.feed = GTFSFeed(self.feed_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_arrivals_include_gtfs_times_over_midnight(self):
        now = datetime(
            2024, 1, 8, 0, 30, tzinfo=timezone(timedelta(hours=5), "Asia/Tashkent")
        )
        route, stops, arrivals = self.feed.arrivals("67", "Chorsu", now=now)

        self.assertEqual(route["route_id"], "route-67")
        self.assertEqual(stops[0]["stop_name"], "Chorsu")
        self.assertEqual(
            [arrival.strftime("%Y-%m-%d %H:%M") for arrival, _ in arrivals[:3]],
            ["2024-01-08 01:15", "2024-01-08 09:10", "2024-01-08 09:40"],
        )

    def test_route_command_shows_itinerary(self):
        response = _handle_message(self.feed, "/route 67")

        self.assertIn("Chorsu", response)
        self.assertIn("Minor", response)

    def test_route_command_paginates_long_route_lists(self):
        first_page = _handle_message(self.feed, "/routes")
        second_page = _handle_message(self.feed, "/routes 2")

        self.assertIn("Yo‘nalishlar (1/2)", first_page)
        self.assertIn("Keyingi sahifa: /routes 2", first_page)
        self.assertIn("Yo‘nalishlar (2/2)", second_page)

    def test_missing_stop_returns_actionable_error(self):
        with self.assertRaisesRegex(ValueError, "bekati topilmadi"):
            self.feed.arrivals("67", "Bunday bekat yo‘q")

    def test_nearest_stops_are_sorted_by_distance(self):
        nearest = self.feed.nearest_stops(41.3149, 69.28, limit=2)

        self.assertEqual([stop["stop_name"] for _, stop in nearest], ["Minor", "Chorsu"])

    def test_selected_stop_returns_serving_routes_and_scheduled_arrivals(self):
        now = datetime(
            2024, 1, 8, 9, 0, tzinfo=timezone(timedelta(hours=5), "Asia/Tashkent")
        )

        routes = self.feed.routes_for_stop("chorsu")
        route, stop, arrivals = self.feed.arrivals_for_stop(
            "chorsu", "route-67", now=now
        )

        self.assertEqual([item["route_id"] for item in routes], ["route-67"])
        self.assertEqual(route["route_id"], "route-67")
        self.assertEqual(stop["stop_name"], "Chorsu")
        self.assertEqual(
            [arrival.strftime("%H:%M") for arrival, _ in arrivals[:2]],
            ["09:10", "09:40"],
        )

    def test_reminder_sends_once_when_lead_time_is_reached(self):
        database = Path(self.temp_dir.name) / "BusReminders.sqlite3"
        store = ReminderStore(database)
        reminder_id = store.add("123", "route-67", "chorsu", 10)
        now = datetime(
            2024, 1, 8, 9, 1, tzinfo=timezone(timedelta(hours=5), "Asia/Tashkent")
        )
        sent = []

        def capture_message(token, method, payload):
            sent.append((token, method, payload))

        self.assertEqual(
            process_due_reminders(
                self.feed, store, "test-token", now=now, sender=capture_message
            ),
            1,
        )
        self.assertEqual(
            process_due_reminders(
                self.feed,
                store,
                "test-token",
                now=now + timedelta(minutes=1),
                sender=capture_message,
            ),
            0,
        )
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2]["chat_id"], "123")
        self.assertIn("09:10", sent[0][2]["text"])
        self.assertFalse(store.remove(reminder_id, "456"))
        self.assertTrue(store.remove(reminder_id, "123"))

    def test_reminder_limit_is_atomic_for_concurrent_adds(self):
        store = ReminderStore(Path(self.temp_dir.name) / "LimitedReminders.sqlite3")
        barrier = threading.Barrier(3)
        results = []

        def add_reminder():
            barrier.wait()
            try:
                store.add_with_limit("123", "route-67", "chorsu", 10, limit=1)
                results.append("added")
            except ValueError:
                results.append("limited")

        workers = [threading.Thread(target=add_reminder) for _ in range(2)]
        for worker in workers:
            worker.start()
        barrier.wait()
        for worker in workers:
            worker.join(timeout=3)

        self.assertEqual(sorted(results), ["added", "limited"])
        self.assertEqual(len(store.for_chat("123")), 1)

    def test_telegram_init_data_signature_and_expiry(self):
        token = "123456:example-token"
        auth_date = 1704704400
        user_json = json.dumps({"id": 123, "first_name": "Test"}, separators=(",", ":"))
        data_check_string = f"auth_date={auth_date}\nuser={user_json}"
        secret_key = hmac.new(
            b"WebAppData", token.encode("utf-8"), hashlib.sha256
        ).digest()
        digest = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        init_data = urlencode(
            {"auth_date": auth_date, "user": user_json, "hash": digest}
        )

        self.assertEqual(validate_init_data(init_data, token, now=auth_date), 123)
        with self.assertRaisesRegex(ValueError, "imzosi"):
            validate_init_data(init_data.replace("123", "124"), token, now=auth_date)
        with self.assertRaisesRegex(ValueError, "imzosi"):
            validate_init_data(init_data.replace(digest, "😊"), token, now=auth_date)
        with self.assertRaisesRegex(ValueError, "eskirgan"):
            validate_init_data(init_data, token, now=auth_date + 86401)

    def test_http_api_authenticates_users_and_scopes_reminders(self):
        token = "123456:example-token"
        store = ReminderStore(Path(self.temp_dir.name) / "ApiReminders.sqlite3")
        server = start_server(self.feed, store, token, host="127.0.0.1", port=0)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        user_headers = {"X-Telegram-Init-Data": self._init_data(token, 123)}
        other_headers = {"X-Telegram-Init-Data": self._init_data(token, 456)}

        try:
            with urlopen(base_url) as response:
                app_page = response.read().decode("utf-8")
            self.assertIn("Yandex Maps avtobuslar xaritasi", app_page)
            self.assertIn("yandex.uz/map-widget/v1/", app_page)

            with self.assertRaises(HTTPError) as response:
                urlopen(f"{base_url}/api/bootstrap")
            self.assertEqual(response.exception.code, 401)
            response.exception.close()

            with urlopen(
                Request(f"{base_url}/api/nearby?lat=41.3149&lon=69.28", headers=user_headers)
            ) as response:
                nearby = json.loads(response.read().decode("utf-8"))
            self.assertEqual(nearby["stops"][0]["name"], "Minor")

            request = Request(
                f"{base_url}/api/reminders",
                data=json.dumps(
                    {"stop_id": "chorsu", "route_id": "route-67", "lead_minutes": 10}
                ).encode("utf-8"),
                headers=user_headers,
                method="POST",
            )
            with urlopen(request) as response:
                reminder_id = json.loads(response.read().decode("utf-8"))["id"]

            with urlopen(
                Request(f"{base_url}/api/reminders", headers=other_headers)
            ) as response:
                self.assertEqual(
                    json.loads(response.read().decode("utf-8"))["reminders"], []
                )
            with self.assertRaises(HTTPError) as response:
                urlopen(
                    Request(
                        f"{base_url}/api/reminders/{reminder_id}",
                        headers=other_headers,
                        method="DELETE",
                    )
                )
            self.assertEqual(response.exception.code, 404)
            response.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=2)


class TestGtfsFixtureTests(unittest.TestCase):
    def test_generated_test_feed_supports_routes_stops_and_arrivals(self):
        with tempfile.TemporaryDirectory() as directory:
            feed_path = create_test_feed(Path(directory) / "test-feed.zip")
            feed = GTFSFeed(feed_path)
            now = datetime(
                2026,
                12,
                20,
                0,
                15,
                tzinfo=timezone(timedelta(hours=5), "Asia/Tashkent"),
            )

            route, itineraries = feed.route_stops("150", today=now.date())
            nearest = feed.nearest_stops(41.311151, 69.279737, limit=1)
            _route, stops, arrivals = feed.arrivals(
                "150", "SINOV — Mustaqillik maydoni", now=now
            )

        self.assertEqual(route["route_short_name"], "150")
        self.assertEqual(len(itineraries), 2)
        self.assertEqual(nearest[0][1]["stop_id"], "test-central")
        self.assertEqual(stops[0]["stop_id"], "test-central")
        self.assertEqual(
            arrivals[0][0].strftime("%Y-%m-%d %H:%M"), "2026-12-20 01:00"
        )


if __name__ == "__main__":
    unittest.main()
