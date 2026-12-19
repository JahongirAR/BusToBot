import csv
import io
import sys
import zipfile
from pathlib import Path


DEFAULT_OUTPUT = Path(__file__).resolve().parent / "TestTashkentGtfs.zip"
SERVICE_START_DATE = "20260101"
SERVICE_END_DATE = "20351231"

ROUTES = [
    ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
    ["test-150", "test-agency", "150", "SINOV — Markaz – Yunusobod", "3"],
    ["test-67", "test-agency", "67", "SINOV — Markaz – Minor", "3"],
]

STOPS = [
    ["stop_id", "stop_name", "stop_lat", "stop_lon"],
    ["test-central", "SINOV — Mustaqillik maydoni", "41.311151", "69.279737"],
    ["test-east", "SINOV — Amir Temur xiyoboni", "41.315000", "69.285000"],
    ["test-north", "SINOV — Yunusobod markazi", "41.365000", "69.289000"],
    ["test-minor", "SINOV — Minor", "41.321000", "69.282000"],
]

ROUTE_STOP_IDS = {
    "test-150": ["test-central", "test-east", "test-north"],
    "test-67": ["test-central", "test-minor", "test-north"],
}
STOP_NAMES = {row[0]: row[1] for row in STOPS[1:]}


def _format_time(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def _tables():
    trips = [["route_id", "service_id", "trip_id", "trip_headsign", "direction_id"]]
    stop_times = [
        ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"]
    ]

    for route_id, stop_ids in ROUTE_STOP_IDS.items():
        for direction_id in (0, 1):
            ordered_stops = stop_ids if direction_id == 0 else list(reversed(stop_ids))
            departures = list(range(5 * 60 + 30, 23 * 60 + 31, 30))
            departures.append(25 * 60 if route_id == "test-150" else 25 * 60 + 15)
            for trip_number, start_minutes in enumerate(departures, start=1):
                trip_id = f"{route_id}-{direction_id}-{trip_number:02d}"
                trips.append(
                    [
                        route_id,
                        "test-daily",
                        trip_id,
                        STOP_NAMES[ordered_stops[-1]],
                        str(direction_id),
                    ]
                )
                for sequence, stop_id in enumerate(ordered_stops, start=1):
                    arrival_minutes = start_minutes + (sequence - 1) * 8
                    arrival_time = _format_time(arrival_minutes)
                    stop_times.append(
                        [trip_id, arrival_time, arrival_time, stop_id, str(sequence)]
                    )

    weekdays = ["1"] * 7
    calendar = [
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
        ["test-daily", *weekdays, SERVICE_START_DATE, SERVICE_END_DATE],
    ]
    agency = [
        ["agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"],
        [
            "test-agency",
            "SINOV MA’LUMOTI — haqiqiy operator emas",
            "https://example.com/",
            "Asia/Tashkent",
            "uz",
        ],
    ]

    return {
        "agency.txt": agency,
        "routes.txt": ROUTES,
        "stops.txt": STOPS,
        "trips.txt": trips,
        "stop_times.txt": stop_times,
        "calendar.txt": calendar,
    }


def create_test_feed(output_path=DEFAULT_OUTPUT):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, rows in _tables().items():
            content = io.StringIO(newline="")
            csv.writer(content, lineterminator="\n").writerows(rows)
            archive.writestr(filename, content.getvalue().encode("utf-8"))
    return output_path


if __name__ == "__main__":
    destination = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    print(create_test_feed(destination))