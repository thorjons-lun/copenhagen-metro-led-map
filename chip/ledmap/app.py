"""Decides which trains to show. The same on the board and on a computer.

work() does the slow things (internet, timetable) and belongs in the background.
colours() is quick and is called many times a second.
"""
from . import clock, live
from .lights import Lights
from .network import Network
from .timetable import Timetable
from .trips import locate

METRO = ("M1", "M2", "M3", "M4")
S_TOG = ("A", "B", "Bx", "C", "E", "F", "H")
REPLAN = 60  # seconds between looks in the timetable


class App:
    def __init__(self, brightness, contact, open_url, folder="", now=clock.now):
        self.network = Network(folder + "led_map.json")
        self.timetable = Timetable(self.network, folder + "timetable.json")
        self.lights = Lights(self.network, brightness)
        self.contact, self.open_url, self.now = contact, open_url, now
        self.source = None     # where the S-trains come from: "live" or "timetable"
        self.trips = None      # None until there is something to show
        self._live, self._live_at = None, 0
        self._ask_at, self._fails, self._plan_at, self._shown_at = 0, 0, 0, None
        if not contact:
            print("CONTACT is empty in settings.py, so S-trains follow the timetable, not live times.")

    def work(self, online):
        """Asks for live trains when it is time, and works out the next minutes. Call about once a second."""
        now = self.now()
        fresh = False
        if online and self.contact and now >= self._ask_at:
            fresh = self._ask(now)
        if self._live is not None and not 0 <= now - self._live_at < live.USABLE:
            self._live = None
            fresh = True
        if fresh or self.trips is None or not 0 <= now - self._plan_at < REPLAN:
            self._plan(now)

    def _ask(self, now):
        try:
            stream = self.open_url(*live.request(now, self.contact))
            try:
                found = live.trips(self.network, stream, S_TOG)
            finally:
                stream.close()
            if not found and self.timetable.trips(now, S_TOG, 0):
                raise ValueError("no S-trains in the answer, but the timetable has some")
        except Exception as error:  # whatever went wrong, the timetable takes over
            self._fails += 1
            pause = min(live.EVERY * 2 ** min(self._fails, 5), 1800)  # wait longer after each failure
            self._ask_at = now + pause
            print("Live trains failed:", repr(error), "- next try in", pause, "seconds")
            return False
        self._live, self._live_at, self._fails, self._ask_at = found, now, 0, now + live.EVERY
        return True

    def _plan(self, now):
        if self._live is None:
            source, trips = "timetable", self.timetable.trips(now, METRO + S_TOG)
        else:
            source, trips = "live", self.timetable.trips(now, METRO) + self._live
        self.trips, self._plan_at = trips, now
        if source != self.source:
            print("S-trains now follow", "live times" if source == "live" else "the timetable")
            self.source = source

    def trains(self, now):
        """[(line, route, position on the route)]"""
        found = []
        for line, legs in self.trips or ():
            place = locate(legs, now)
            if place:
                found.append((line,) + place)
        return found

    def colours(self, beat):
        now = self.now()
        if now != self._shown_at:
            self.lights.show(self.trains(now))
            self._shown_at = now
        return self.lights.frame(beat)
