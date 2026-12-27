"""Trains from the timetable stored on the board. Needs no internet, only the time."""
import json

from . import clock
from .trips import APPEAR, LINGER, make_legs

# Rejseplanen lets M3 run the loop in 23 minutes, but m.dk says about 28. These seconds from one
# station to the next add up to 28 minutes and agree with the journey times m.dk gives (to about a minute).
M3_STATIONS = ("Østerport", "Marmorkirken", "Kongens Nytorv", "Gammel Strand", "Rådhuspladsen", "København H",
               "Enghave Plads", "Frederiksberg Allé", "Frederiksberg", "Aksel Møllers Have", "Nuuks Plads",
               "Nørrebros Runddel", "Nørrebro", "Skjolds Plads", "Vibenshus Runddel", "Poul Henningsens Plads",
               "Trianglen", "Østerport")
M3_SECONDS = (105, 90, 75, 80, 75, 85, 90, 125, 90, 90, 95, 105, 120, 110, 100, 120, 125)


def slower_m3(stations):
    """Seconds from the first station to each station of an M3 trip.

    A lap here is 27 minutes: with the minute a train stands at København H between laps that makes 28.
    So the number of trains is right too: 28 minutes divided by the time between trains.
    """
    hops = {}
    for n, s in enumerate(M3_SECONDS):
        hops[M3_STATIONS[n], M3_STATIONS[n + 1]] = hops[M3_STATIONS[n + 1], M3_STATIONS[n]] = s
    at, times = 0, [0]
    for n in range(len(stations) - 1):
        at += hops[stations[n], stations[n + 1]]
        times.append(at * 27 // 28)
    return times


def first_from(numbers, value):
    """Index of the first number that is at least `value`, in a sorted list."""
    low, high = 0, len(numbers)
    while low < high:
        middle = (low + high) // 2
        if numbers[middle] < value:
            low = middle + 1
        else:
            high = middle
    return low


class Timetable:
    def __init__(self, network, path="timetable.json"):
        self.network = network
        with open(path, encoding="utf-8") as file:
            self.patterns = json.load(file)["patterns"]
        for pattern in self.patterns:
            if pattern[0] == "M3":
                pattern[2] = pattern[3] = slower_m3(pattern[1])

    def trips(self, now, lines, ahead=180):
        """[(line, legs)] for trains running at some moment from `now` to `ahead` seconds later."""
        found = []
        today = (now + ahead + clock.offset(now)) // clock.DAY  # just before midnight, tomorrow counts
        for day in (today - 1, today):  # last night's trains still run after midnight
            zero, weekday = clock.service_day(day), clock.weekday(day)
            for line, stations, arrivals, departures, days in self.patterns:
                starts = days[weekday]
                if line not in lines or not starts:
                    continue
                n = first_from(starts, now - zero - arrivals[-1] - LINGER)
                while n < len(starts) and starts[n] + zero <= now + ahead + APPEAR:
                    start = starts[n] + zero
                    legs = self._legs(line, stations, arrivals, departures, start, now, ahead)
                    if legs:
                        found.append((line, legs))
                    n += 1
        return found

    def _legs(self, line, stations, arrivals, departures, start, now, ahead):
        """Only the part of the trip around now, to save memory."""
        stops = []
        for n, station in enumerate(stations):
            after = arrivals[n + 1] if n + 1 < len(stations) else arrivals[n] + LINGER
            before = departures[n - 1] if n else departures[n]
            if start + after >= now - 600 and start + before <= now + ahead + 120:
                stops.append((station, start + arrivals[n], start + departures[n]))
        return make_legs(self.network, line, stops)
