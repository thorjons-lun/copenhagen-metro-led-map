"""python -m pytest tests     (needs pytest and, for one test, the preview folder beside this one)"""
import io
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

HERE = Path(__file__).resolve().parent
CHIP, PREVIEW = HERE.parent / "chip", HERE.parent.parent / "preview"
sys.path[:0] = [str(CHIP), str(PREVIEW)]
from ledmap import clock, live  # noqa: E402
from ledmap.app import App, S_TOG  # noqa: E402
from ledmap.lights import COLOURS, Lights, limit  # noqa: E402
from ledmap.network import Network  # noqa: E402
from ledmap.timetable import Timetable  # noqa: E402
from ledmap.trips import locate, make_legs  # noqa: E402

NET = Network(CHIP / "led_map.json")
TABLE = Timetable(NET, CHIP / "timetable.json")
SAMPLE = (HERE / "transitous_sample.json").read_bytes()
SAMPLE_AT = clock.parse("2026-12-27T16:37:30Z")
CPH = ZoneInfo("Europe/Copenhagen")


def utc(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=CPH).timestamp())


def test_clock_agrees_with_python():
    for _ in range(20000):
        t = random.randrange(utc("2024-01-01"), utc("2060-01-01"))
        real = datetime.fromtimestamp(t, CPH)
        assert clock.offset(t) == real.utcoffset().total_seconds()
        assert clock.date(t // 86400) == datetime.fromtimestamp(t, timezone.utc).timetuple()[:3]
        assert clock.parse(clock.text(t)) == t
    for day in ("2027-03-28", "2027-10-31", "2027-01-06"):  # both clock changes, and an ordinary day
        noon = utc(day + "T12:00")
        assert clock.service_day(utc(day + "T12:00") // 86400) == noon - 43200


def test_lights_match_the_preview():
    region = pytest.importorskip("metro_map.region")
    from metro_map.layout import SCHEMATIC
    from metro_map.lights import LightMap
    leds = json.loads((CHIP / "led_map.json").read_text("utf-8"))["leds"]
    assert len(NET.key) == 11 and NET.count == 269
    preview = LightMap(layout=region.RegionLayout(drawing=SCHEMATIC["both"]))
    mine, trains = Lights(NET, 0.35), region.MetroAndSTog()
    led_of = {led["preview_number"]: led["led"] for led in leds}
    for hour in range(0, 168, 3):
        now = datetime(2027, 1, 4) + timedelta(hours=hour, seconds=hour * 7)
        running = trains.trains(now)
        mine.show([(t.line, [led_of[p] for p in preview._routes[t.line, t.direction]], preview._index(t))
                   for t in running])
        for beat in (0, 0.7, 1, 2.3, 3.9):
            theirs, ours = preview.frame(running, beat), mine.frame(beat)
            assert [theirs[led["preview_number"]] for led in leds] == ours


@pytest.mark.parametrize("at", ["2027-01-06T08:00", "2027-01-09T13:00", "2027-01-06T23:50", "2027-01-10T02:30"])
def test_timetable_trains_never_jump(at):
    now = utc(at)
    plan = TABLE.trips(now, COLOURS, 1200)
    assert plan
    for line, legs in plan:
        last = None
        for t in range(now, now + 1200, 5):
            place = locate(legs, t)
            if place and last:
                a, b = last[0][last[1]], place[0][place[1]]
                around = [last[0][k % len(last[0])] for k in (last[1] - 1, last[1], last[1] + 1, last[1] + 2, last[1] - 2)]
                assert b in around, (line, a, b)
            last = place
    # a plan made earlier and a new one agree, so nothing changes when the plan is renewed
    for t in range(now + 60, now + 1200, 60):
        def where(plan):
            return sorted((line, place[0][place[1]]) for line, place in
                          ((line, locate(legs, t)) for line, legs in plan) if place)
        assert where(TABLE.trips(t - 60, COLOURS)) == where(TABLE.trips(t, COLOURS))


def test_timetable_counts():
    def count(at, lines):
        t = utc(at)
        return sum(locate(legs, t) is not None for _, legs in TABLE.trips(t, lines))
    assert 45 <= count("2027-01-06T08:00", ("M1", "M2", "M3", "M4")) <= 65
    assert count("2027-01-06T03:00", S_TOG) == 0      # no S-trains on weeknights
    assert count("2027-01-10T03:00", S_TOG) > 0       # but on Saturday night, past midnight


def test_m3_speed_and_number_of_trains():
    def minutes(a, b):  # the shorter way round; a lap is 28 minutes
        full = [(stations, arrivals) for line, stations, arrivals, *_ in TABLE.patterns
                if line == "M3" and len(stations) == 18]
        return min((times[names.index(b)] - times[names.index(a)]) % 1680 for names, times in full) / 60
    for a, b, published in (("Enghave Plads", "Gammel Strand", 4), ("Nørrebro", "Frederiksberg", 6),
                            ("København H", "Skjolds Plads", 14)):  # from m.dk
        assert abs(minutes(a, b) - published) <= 1.2
    for at in ("2027-01-06T08:00", "2027-01-06T12:00", "2027-01-09T13:00"):
        now = utc(at)
        for way in ("Rådhuspladsen", "Enghave Plads"):  # the station after København H, one per direction
            day = (now // 86400 + 3) % 7
            zero = clock.service_day(now // 86400)
            starts = sorted(zero + s for line, stations, *_, days in TABLE.patterns
                            if line == "M3" and stations[:2] == ["København H", way] for s in days[day])
            around = [s for s in starts if now - 1800 <= s < now + 1800]
            gap = 3600 / len(around)
            plan = [legs for line, legs in TABLE.trips(now - 900, ("M3",), 1800)
                    if NET.find("M3", "København H", way)[0] is legs[0][2]]
            shown = [sum(locate(legs, t) is not None for legs in plan) for t in range(now - 900, now + 900, 5)]
            print(at, way, "every", round(gap / 60, 1), "min, trains:", min(shown), "to", max(shown))
            assert abs(sum(shown) / len(shown) - 28 * 60 / gap) < 0.5


def test_live_sample():
    trips = live.trips(NET, io.BytesIO(SAMPLE), S_TOG)
    rows = [s for s in json.loads(SAMPLE) if s["mode"] == "SUBURBAN"]
    assert len(trips) == len({s["trips"][0]["tripId"] for s in rows})
    assert sum(len(legs) for _, legs in trips) == len(rows)  # every station name is on the map
    now = [locate(legs, SAMPLE_AT) for _, legs in trips]
    planned = [locate(legs, SAMPLE_AT) for _, legs in TABLE.trips(SAMPLE_AT, S_TOG)]
    assert abs(sum(map(bool, now)) - sum(map(bool, planned))) <= 6


@pytest.mark.parametrize("size", [1, 7, 100000])
def test_live_answer_in_any_blocks(size):
    class Slow(io.BytesIO):
        def read(self, _):
            return super().read(size)
    assert list(live.segments(Slow(SAMPLE[:3000].rsplit(b',{"trips"', 1)[0] + b"]"))) == json.loads(
        SAMPLE[:3000].rsplit(b',{"trips"', 1)[0] + b"]")
    assert list(live.segments(io.BytesIO(b"[]"))) == []
    with pytest.raises(ValueError):
        list(live.segments(io.BytesIO(SAMPLE[:5000])))


def test_skipped_stations_and_loop():
    route, i, j = NET.find("A", "Birkerød", "Allerød")  # passes Høvelte without stopping
    assert j - i == 4
    for a, b in (("Østerport", "Trianglen"), ("Trianglen", "Østerport"), ("Østerport", "Marmorkirken")):
        assert NET.find("M3", a, b)[2] - NET.find("M3", a, b)[1] == 2
    assert NET.find("A", "Nowhere", "Køge") is None
    assert make_legs(NET, "A", [("Nowhere", 0, 0), ("Køge", 60, 60)]) == []
    assert locate([], 0) is None


def test_falls_back_and_recovers():
    state = {"now": SAMPLE_AT, "answer": SAMPLE, "asked": []}

    def open_url(url, headers):
        state["asked"].append(state["now"])
        assert "me@example.org" in headers["User-Agent"]
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return io.BytesIO(state["answer"])

    app = App(0.35, "me@example.org", open_url, str(CHIP) + "/", lambda: state["now"])

    def run(seconds, online=True):
        for _ in range(seconds):
            app.work(online)
            assert app.trains(state["now"])  # never an empty map
            state["now"] += 1

    run(300)
    assert app.source == "live" and len(state["asked"]) == 2
    state["answer"] = OSError("server down")
    run(300)
    assert app.source == "live"             # the last answer still covers this
    run(3 * 3600)
    assert app.source == "timetable" and len(state["asked"]) < 14  # and it asks less and less often
    state["answer"] = SAMPLE.replace(b"2026-12-27T16", b"2026-12-27T20")
    run(1900)
    assert app.source == "live"
    asked = len(state["asked"])
    run(600, online=False)                  # wifi gone
    assert app.source == "timetable" and len(state["asked"]) == asked
    run(2)
    assert app.source == "live"
    state["answer"] = b"[]"                 # an empty answer in the middle of the day is not believed
    run(900)
    assert app.source == "timetable"


def test_no_contact_no_requests():
    app = App(0.35, "", None, str(CHIP) + "/", lambda: SAMPLE_AT)
    app.work(True)
    assert app.source == "timetable" and app.trains(SAMPLE_AT)


def test_current_limit():
    n = NET.count
    colours, ma = limit([(255, 255, 255)] * n, 2000)
    assert ma == 2000 and n + sum(map(sum, colours)) * 20 / 255 <= 2000
    assert limit([(1, 2, 3)] * n, 2000)[0] == [(1, 2, 3)] * n
    lights, most = Lights(NET, 0.35), 0
    for minute in range(0, 1440, 10):
        t = utc("2027-01-06T00:00") + minute * 60
        lights.show([(line,) + locate(legs, t) for line, legs in TABLE.trips(t, COLOURS) if locate(legs, t)])
        most = max(most, limit(lights.frame(0), 99999)[1])
    print("most current on a weekday, mA:", round(most))
    assert most < 2000

