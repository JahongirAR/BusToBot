import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path


class ReminderStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._session() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    reminder_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL,
                    route_id TEXT NOT NULL,
                    stop_id TEXT NOT NULL,
                    lead_minutes INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_notified_arrival TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS reminders_enabled ON reminders(enabled)"
            )

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _session(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def add(self, chat_id, route_id, stop_id, lead_minutes):
        with self._lock, self._session() as connection:
            cursor = connection.execute(
                """
                INSERT INTO reminders (chat_id, route_id, stop_id, lead_minutes)
                VALUES (?, ?, ?, ?)
                """,
                (str(chat_id), str(route_id), str(stop_id), int(lead_minutes)),
            )
            return cursor.lastrowid

    def add_with_limit(self, chat_id, route_id, stop_id, lead_minutes, limit):
        if type(limit) is not int or limit < 1:
            raise ValueError("Eslatmalar limiti noto‘g‘ri.")
        with self._lock, self._session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            count = connection.execute(
                "SELECT COUNT(*) FROM reminders WHERE chat_id = ? AND enabled = 1",
                (str(chat_id),),
            ).fetchone()[0]
            if count >= limit:
                raise ValueError(
                    f"Bir vaqtda ko‘pi bilan {limit} ta eslatma saqlash mumkin."
                )
            cursor = connection.execute(
                """
                INSERT INTO reminders (chat_id, route_id, stop_id, lead_minutes)
                VALUES (?, ?, ?, ?)
                """,
                (str(chat_id), str(route_id), str(stop_id), int(lead_minutes)),
            )
            return cursor.lastrowid

    def for_chat(self, chat_id):
        with self._lock, self._session() as connection:
            rows = connection.execute(
                """
                SELECT reminder_id, route_id, stop_id, lead_minutes
                FROM reminders WHERE chat_id = ? AND enabled = 1
                ORDER BY reminder_id DESC
                """,
                (str(chat_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def active(self):
        with self._lock, self._session() as connection:
            rows = connection.execute(
                """
                SELECT reminder_id, chat_id, route_id, stop_id, lead_minutes,
                       last_notified_arrival
                FROM reminders WHERE enabled = 1
                ORDER BY reminder_id
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def remove(self, reminder_id, chat_id):
        with self._lock, self._session() as connection:
            cursor = connection.execute(
                "UPDATE reminders SET enabled = 0 WHERE reminder_id = ? AND chat_id = ? AND enabled = 1",
                (int(reminder_id), str(chat_id)),
            )
            return cursor.rowcount == 1

    def mark_notified(self, reminder_id, arrival_key):
        with self._lock, self._session() as connection:
            connection.execute(
                "UPDATE reminders SET last_notified_arrival = ? WHERE reminder_id = ? AND enabled = 1",
                (str(arrival_key), int(reminder_id)),
            )