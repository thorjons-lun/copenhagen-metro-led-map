"""Reads led_map.json and finds the way along the LEDs from one station to another."""
import json

OTHER_NAMES = {"Lufthavnen": "Københavns Lufthavn", "Peter Bangs Vej": "Peter Bangsvej"}


def clean(name):
    """'Kongens Nytorv St.(Metro)' -> 'Kongens Nytorv', as led_map.json writes it."""
    name = name.split("(")[0].replace("St.", "").strip()
    return OTHER_NAMES.get(name, name)


class Network:
    def __init__(self, path="led_map.json"):
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        leds = data["leds"]
        self.count = len(leds)
        self.stations = [led["led"] for led in leds if led["kind"] == "station"]
        self.key = {}  # LED -> line, for the line key that is always lit
        for led in leds:
            if led["kind"] == "key":
                self.key[led["led"]] = led["line"]
        self.positions = [(led["x"], led["y"]) for led in leds]
        self.routes, self.stops = {}, {}
        names = {led["led"]: led["station"] for led in leds}
        for line, route in data["routes"].items():
            for direction, way in ((1, route), (-1, route[::-1])):
                self.routes[line, direction] = way
                places = {}
                for i, led in enumerate(way):
                    if names[led]:
                        places.setdefault(names[led], []).append(i)
                self.stops[line, direction] = places
        self._found = {}

    def find(self, line, start, end):
        """(route, i, j): the train goes from route[i] to route[j], with i < j. None if it is not on the map.

        On the M3 loop both ways round are possible, so the shorter one is taken.
        """
        key = (line, start, end)
        if key not in self._found:
            best = None
            for direction in (1, -1):
                places = self.stops.get((line, direction), {})
                for i in places.get(start, ()):
                    for j in places.get(end, ()):
                        if i < j and (best is None or j - i < best[2] - best[1]):
                            best = (self.routes[line, direction], i, j)
            self._found[key] = best
        return self._found[key]
