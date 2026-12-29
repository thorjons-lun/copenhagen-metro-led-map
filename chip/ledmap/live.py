"""Live S-trains from Transitous (https://transitous.org), a free service run by volunteers.

Zoom 8 makes the answer about 20 kB: it has the S-trains, without the buses and the metro. The metro
has no live times there or anywhere else we found, so it always comes from the stored timetable.
Data sources: https://transitous.org/sources/
"""
import json

from . import clock
from .network import clean
from .trips import make_legs

URL = "https://api.transitous.org/api/v6/map/trips"
AREA = "min=55.52,12.05&max=55.95,12.70"
BEFORE, AHEAD = 180, 600  # seconds of trains to ask for, before and after now
EVERY = 150               # seconds between requests: 576 a day. Please do not go lower.
USABLE = 480              # an answer older than this is not used any more
SPLIT = b'},{"trips":'


def request(now, contact):
    """(address, headers) for all S-trains around now."""
    url = "%s?%s&zoom=8&precision=0&startTime=%s&endTime=%s" % (
        URL, AREA, clock.text(now - BEFORE), clock.text(now + AHEAD))
    return url, {"User-Agent": "copenhagen-led-map/1.0 (%s)" % contact, "Accept-Encoding": "gzip"}


def segments(stream):
    """Reads the answer train by train, which needs far less memory than reading it whole."""
    rest = b""
    while True:
        block = stream.read(2048)
        if not block:
            break
        rest += block
        while True:
            cut = rest.find(SPLIT)
            if cut < 0:
                break
            yield json.loads(rest[:cut + 1].strip().lstrip(b"["))
            rest = rest[cut + 2:]
    rest = rest.strip()
    if not rest.endswith(b"]"):
        raise ValueError("the answer was cut off")
    yield from json.loads(rest if rest.startswith(b"[") else b"[" + rest)


def trips(network, stream, lines):
    """[(line, legs)], in the same form as Timetable.trips()."""
    runs = {}
    for s in segments(stream):
        if s["mode"] != "SUBURBAN":
            continue
        trip = s["trips"][0]
        line = trip.get("routeShortName") or trip.get("displayName")
        if line in lines:
            runs.setdefault((line, trip["tripId"]), []).append(
                (clock.parse(s["departure"]), clock.parse(s["arrival"]),
                 clean(s["from"]["name"]), clean(s["to"]["name"])))
    found = []
    for (line, _), parts in sorted(runs.items()):  # the same order every time, or shared tails would change colour
        parts.sort()
        stops = [(parts[0][2], parts[0][0], parts[0][0])]
        for n, (_, arrive, _, end) in enumerate(parts):
            stops.append((end, arrive, parts[n + 1][0] if n + 1 < len(parts) else arrive))
        legs = make_legs(network, line, stops)
        if legs:
            found.append((line, legs))
    return found
