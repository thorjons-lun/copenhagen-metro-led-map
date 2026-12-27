"""Makes chip/timetable.json, the timetable stored on the board, from Rejseplanen's free file.

  python tools/make_timetable.py GTFS.zip 2027-01-04

Download GTFS.zip from https://www.rejseplanen.info/labs/GTFS.zip (about 50 MB). The date is the
Monday of the week to copy: pick an ordinary week without holidays. Run this again every few months,
then copy the new timetable.json to the board. Runs on a computer, not on the board.
"""
import csv
import io
import json
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "chip"))
from ledmap.network import clean  # noqa: E402

LINES = ("M1", "M2", "M3", "M4", "A", "B", "Bx", "C", "E", "F", "H")
TRAINS = ("1", "2", "109", "401", "402")  # leaves out the night buses that replace M1 and M2


def seconds(clock):
    h, m, s = clock.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def main(path, monday):
    archive = zipfile.ZipFile(path)

    def rows(name):
        return csv.DictReader(io.TextIOWrapper(archive.open(name), "utf-8-sig"))

    dates = [monday + timedelta(days=i) for i in range(7)]
    codes = [d.strftime("%Y%m%d") for d in dates]
    running = [set() for _ in dates]
    for r in rows("calendar.txt"):
        for day, code in enumerate(codes):
            if r["start_date"] <= code <= r["end_date"] and r[dates[day].strftime("%A").lower()] == "1":
                running[day].add(r["service_id"])
    for r in rows("calendar_dates.txt"):
        if r["date"] in codes:
            services = running[codes.index(r["date"])]
            (services.add if r["exception_type"] == "1" else services.discard)(r["service_id"])

    routes = {r["route_id"]: r["route_short_name"] for r in rows("routes.txt")
              if r["route_type"] in TRAINS and r["route_short_name"] in LINES}
    trips = {r["trip_id"]: (routes[r["route_id"]], r["service_id"]) for r in rows("trips.txt")
             if r["route_id"] in routes and any(r["service_id"] in on for on in running)}
    names = {r["stop_id"]: clean(r["stop_name"]) for r in rows("stops.txt")}

    calls = defaultdict(list)
    for r in rows("stop_times.txt"):
        if r["trip_id"] in trips:
            calls[r["trip_id"]].append((int(r["stop_sequence"]), names[r["stop_id"]],
                                        seconds(r["arrival_time"]), seconds(r["departure_time"])))

    patterns = defaultdict(lambda: [[] for _ in dates])  # trips that differ only in when they start
    for trip, (line, service) in trips.items():
        stops = sorted(calls[trip])
        start = stops[0][3]
        key = (line, tuple(s[1] for s in stops), tuple(max(0, s[2] - start) for s in stops),
               tuple(s[3] - start for s in stops))
        for day, on in enumerate(running):
            if service in on:
                patterns[key][day].append(start)

    out = {"source": "Rejseplanen GTFS", "week": monday.isoformat(),
           "patterns": [[*key, [sorted(starts) for starts in days]] for key, days in sorted(patterns.items())]}
    target = ROOT / "chip" / "timetable.json"
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"Wrote {target}: {len(out['patterns'])} patterns, {target.stat().st_size // 1000} kB")
    for day, d in enumerate(dates):
        count = Counter()
        for line, *_, days in out["patterns"]:
            count[line] += len(days[day])
        print(d.strftime("%a"), {line: count[line] for line in LINES})


if __name__ == "__main__":
    main(sys.argv[1], date.fromisoformat(sys.argv[2]))
