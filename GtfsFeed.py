import csv
import io
import math
import zipfile
from datetime import datetime, time as datetime_time, timedelta, timezone
from pathlib import Path


TIMEZONE = timezone(timedelta(hours=5), "Asia/Tashkent")


class GTFSFeed:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(f"GTFS fayli topilmadi: {self.path}")

        with zipfile.ZipFile(self.path) as archive:
            self.routes = self._read_table(archive, "routes.txt")
            self.stops = {
                row["stop_id"]: row for row in self._read_table(archive, "stops.txt")
            }
            self.trips = {
                row["trip_id"]: row for row in self._read_table(archive, "trips.txt")
            }
            self.calendar = self._read_table(archive, "calendar.txt", required=False)
            self.calendar_dates = self._read_table(
                archive, "calendar_dates.txt", required=False
            )
            stop_times = self._read_table(archive, "stop_times.txt")

        self.stop_times_by_trip = {}
        self.trips_by_stop = {}
        for row in stop_times:
            self.stop_times_by_trip.setdefault(row["trip_id"], []).append(row)
            self.trips_by_stop.setdefault(row["stop_id"], []).append(row["trip_id"])
        for rows in self.stop_times_by_trip.values():
            rows.sort(key=lambda row: int(row["stop_sequence"]))

    @staticmethod
    def _read_table(archive, filename, required=True):
        try:
            content = archive.read(filename).decode("utf-8-sig")
        except KeyError:
            if required:
                raise ValueError(f"GTFS arxivida {filename} topilmadi")
            return []
        return list(csv.DictReader(io.StringIO(content)))

    @staticmethod
    def _route_label(route):
        number = route.get("route_short_name", "").strip()
        name = route.get("route_long_name", "").strip()
        return " — ".join(part for part in (number, name) if part) or route["route_id"]

    def _find_route(self, query):
        query = query.strip().casefold()
        if not query:
            raise ValueError("Avtobus yo‘nalishi raqamini kiriting.")
        exact = [
            route
            for route in self.routes
            if query
            in {
                route.get("route_short_name", "").strip().casefold(),
                route.get("route_id", "").strip().casefold(),
            }
        ]
        matches = exact or [
            route
            for route in self.routes
            if query
            and query
            in (
                route.get("route_short_name", "")
                + " "
                + route.get("route_long_name", "")
            ).casefold()
        ]
        if not matches:
            raise ValueError(f"“{query}” yo‘nalishi topilmadi. /routes buyrug‘ini ko‘ring.")
        if len(matches) > 1:
            labels = ", ".join(self._route_label(route) for route in matches[:8])
            raise ValueError(f"Bir nechta yo‘nalish topildi: {labels}. Raqamini aniq kiriting.")
        return matches[0]

    def _active_services(self, service_date):
        weekday = (
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
        )[service_date.weekday()]
        date_text = service_date.strftime("%Y%m%d")
        active = {
            row["service_id"]
            for row in self.calendar
            if row.get(weekday) == "1"
            and row.get("start_date", "") <= date_text <= row.get("end_date", "")
        }
        for row in self.calendar_dates:
            if row.get("date") == date_text:
                if row.get("exception_type") == "1":
                    active.add(row["service_id"])
                elif row.get("exception_type") == "2":
                    active.discard(row["service_id"])
        return active

    def _trips_for_route(self, route_id):
        return [
            (trip_id, trip)
            for trip_id, trip in self.trips.items()
            if trip.get("route_id") == route_id
        ]

    def route_stops(self, route_query, today=None):
        route = self._find_route(route_query)
        today = today or datetime.now(TIMEZONE).date()
        trips = self._trips_for_route(route["route_id"])
        active_ids = self._active_services(today)
        active_trips = [
            (trip_id, trip)
            for trip_id, trip in trips
            if trip.get("service_id") in active_ids
        ]
        selected_trips = active_trips or trips
        if not selected_trips:
            raise ValueError("Bu yo‘nalish uchun qatnovlar topilmadi.")
        itineraries = []
        seen_sequences = set()
        for sample_trip_id, _trip in selected_trips:
            rows = self.stop_times_by_trip.get(sample_trip_id, [])
            stop_ids = tuple(row["stop_id"] for row in rows)
            if stop_ids and stop_ids not in seen_sequences:
                seen_sequences.add(stop_ids)
                itineraries.append(
                    [
                        self.stops[row["stop_id"]]["stop_name"]
                        for row in rows
                        if row["stop_id"] in self.stops
                    ]
                )
        if not itineraries:
            raise ValueError("Yo‘nalish bekatlari GTFS faylida topilmadi.")
        return route, itineraries

    @staticmethod
    def _service_time(value):
        hours, minutes, seconds = (int(part) for part in value.split(":"))
        return timedelta(hours=hours, minutes=minutes, seconds=seconds)

    def arrivals(self, route_query, stop_query, now=None, limit=5):
        route = self._find_route(route_query)
        stop_query = stop_query.strip().casefold()
        if not stop_query:
            raise ValueError("Bekat nomini ham kiriting.")

        matching_stops = [
            stop
            for stop in self.stops.values()
            if stop_query in stop.get("stop_name", "").casefold()
        ]
        exact_stops = [
            stop
            for stop in matching_stops
            if stop_query == stop.get("stop_name", "").strip().casefold()
        ]
        matching_stops = exact_stops or matching_stops
        if not matching_stops:
            raise ValueError(f"“{stop_query}” bekati topilmadi.")
        distinct_names = list(
            dict.fromkeys(stop["stop_name"] for stop in matching_stops)
        )
        if len(distinct_names) > 1:
            names = ", ".join(distinct_names[:5])
            raise ValueError(f"Bekat nomini aniqlashtiring: {names}")
        if len(matching_stops) > 5:
            names = ", ".join(
                dict.fromkeys(stop["stop_name"] for stop in matching_stops[:5])
            )
            raise ValueError(f"Bekat nomini aniqlashtiring. Mos bekatlar: {names}")

        now = now or datetime.now(TIMEZONE)
        stop_ids = {stop["stop_id"] for stop in matching_stops}
        upcoming = self._upcoming_at_stops(stop_ids, route["route_id"], now)
        if not upcoming:
            raise ValueError("Hozircha bu bekat uchun keyingi qatnov topilmadi.")
        return route, matching_stops, upcoming[:limit]

    def _upcoming_at_stops(self, stop_ids, route_id, now, limit=None):
        upcoming = []
        for service_date in (now.date() - timedelta(days=1), now.date()):
            active_ids = self._active_services(service_date)
            service_start = datetime.combine(
                service_date, datetime_time.min, tzinfo=TIMEZONE
            )
            for trip_id, trip in self._trips_for_route(route_id):
                if trip.get("service_id") not in active_ids:
                    continue
                for row in self.stop_times_by_trip.get(trip_id, []):
                    if row.get("stop_id") not in stop_ids:
                        continue
                    arrival = row.get("arrival_time") or row.get("departure_time")
                    if not arrival:
                        continue
                    arrival_at = service_start + self._service_time(arrival)
                    if arrival_at >= now:
                        upcoming.append((arrival_at, trip_id))
        upcoming.sort()
        return upcoming if limit is None else upcoming[:limit]

    def arrivals_for_stop(self, stop_id, route_id, now=None, limit=10):
        route_id = str(route_id)
        stop = self.stops.get(str(stop_id))
        if not stop:
            raise ValueError("Tanlangan bekat topilmadi.")
        route = next(
            (item for item in self.routes if item.get("route_id") == str(route_id)),
            None,
        )
        if not route or route_id not in {
            self.trips[trip_id].get("route_id")
            for trip_id in self.trips_by_stop.get(str(stop_id), [])
            if trip_id in self.trips
        }:
            raise ValueError("Bu avtobus tanlangan bekatdan o‘tmaydi.")
        now = now or datetime.now(TIMEZONE)
        upcoming = self._upcoming_at_stops({str(stop_id)}, route["route_id"], now, limit)
        return route, stop, upcoming

    def nearest_stops(self, latitude, longitude, limit=5):
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            raise ValueError("Joylashuv koordinatalari noto‘g‘ri.") from None
        if (
            not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            raise ValueError("Joylashuv koordinatalari noto‘g‘ri.")
        if type(limit) is not int or limit < 1:
            raise ValueError("Bekatlar soni kamida 1 bo‘lishi kerak.")

        lat1 = math.radians(latitude)
        nearby = []
        for stop in self.stops.values():
            try:
                stop_lat = float(stop["stop_lat"])
                stop_lon = float(stop["stop_lon"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(stop_lat) or not math.isfinite(stop_lon):
                continue
            if not -90 <= stop_lat <= 90 or not -180 <= stop_lon <= 180:
                continue
            lat2 = math.radians(stop_lat)
            delta_lat = lat2 - lat1
            delta_lon = math.radians(stop_lon - longitude)
            haversine = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
            )
            distance_km = 6371.0088 * 2 * math.asin(math.sqrt(min(1, haversine)))
            nearby.append((distance_km, stop))
        nearby.sort(key=lambda item: item[0])
        if not nearby:
            raise ValueError("GTFS faylida koordinatasi bor bekatlar topilmadi.")
        return nearby[:limit]

    def routes_for_stop(self, stop_id):
        if str(stop_id) not in self.stops:
            raise ValueError("Tanlangan bekat topilmadi.")
        route_ids = {
            self.trips[trip_id].get("route_id")
            for trip_id in self.trips_by_stop.get(str(stop_id), [])
            if trip_id in self.trips
        }
        routes = [route for route in self.routes if route.get("route_id") in route_ids]
        return sorted(routes, key=lambda route: self._route_label(route).casefold())

    def search_stops(self, query="", limit=50):
        query = query.strip().casefold()
        matches = [
            stop
            for stop in self.stops.values()
            if not query or query in stop.get("stop_name", "").casefold()
        ]
        return sorted(matches, key=lambda stop: stop.get("stop_name", "").casefold())[:limit]

    def list_routes(self, limit=25, offset=0):
        if type(limit) is not int or limit < 1:
            raise ValueError("Yo‘nalishlar soni kamida 1 bo‘lishi kerak.")
        if type(offset) is not int or offset < 0:
            raise ValueError("Yo‘nalish sahifasi noto‘g‘ri.")
        routes = sorted(
            self.routes,
            key=lambda route: (
                route.get("route_short_name", "").casefold(),
                route.get("route_long_name", "").casefold(),
            ),
        )
        return [
            self._route_label(route)
            for route in routes[offset : offset + limit]
        ]