"""Turns trains into one (red, green, blue) per LED. Looks the same as the on-screen preview."""
from math import cos, pi

COLOURS = {
    "M1": (0, 200, 60), "M2": (255, 170, 0), "M3": (255, 20, 10), "M4": (0, 130, 255),
    "A": (0, 170, 255), "B": (50, 215, 30), "Bx": (165, 235, 70), "C": (255, 115, 0),
    "E": (120, 70, 255), "F": (255, 205, 0), "H": (255, 45, 10)}
STATION = (26, 24, 20)  # faint white where no train stands
TAIL = (0.22,)          # strength of the light behind a train
KEY = 0.7               # strength of the line key
PULSE_LOW = 0.35        # strength in the dip of the pulse, where trains of one line meet
IDLE_MA = 1             # what one LED draws when dark
MA_PER_STEP = 20 / 255  # about 20 mA for one colour at full strength


class Lights:
    def __init__(self, network, brightness):
        self.brightness = brightness
        self.dark = [(0, 0, 0)] * network.count
        for led in network.stations:
            self.dark[led] = self._dim(STATION, 1)
        for led, line in network.key.items():
            self.dark[led] = self._dim(COLOURS[line], KEY)
        self.show([])

    def _dim(self, colour, strength):
        return tuple([round(c * strength * self.brightness) for c in colour])

    def show(self, trains):
        """Takes the trains as [(line, route, position on the route)]."""
        heads, tails = {}, {}
        for line, route, at in trains:
            lines = heads.setdefault(route[at], {})
            lines[line] = lines.get(line, 0) + 1
            for back, strength in enumerate(TAIL):
                i = at - back - 1
                if i < 0:
                    if route[0] != route[-1]:
                        break
                    i -= 1  # the first and last entries of a loop are one LED
                if strength > tails.get(route[i], (0, 0))[0]:
                    tails[route[i]] = (strength, line)
        still = self.dark[:]
        for led, (strength, line) in tails.items():
            still[led] = self._dim(COLOURS[line], strength)
        changing = []
        for led, lines in heads.items():
            if len(lines) == 1 and sum(lines.values()) == 1:
                still[led] = self._dim(COLOURS[list(lines)[0]], 1)
            else:
                changing.append((led, sorted([(COLOURS[n], count) for n, count in lines.items()])))
        self._still, self._changing = still, changing

    def frame(self, beat):
        """Colours of all LEDs. `beat` counts half seconds and may have decimals."""
        out = self._still[:]
        pulse = PULSE_LOW + (1 - PULSE_LOW) * (1 + cos(pi * beat)) / 2
        for led, colours in self._changing:  # different lines take turns, trains of one line pulse
            colour, count = colours[int(beat) // 2 % len(colours)]
            out[led] = self._dim(colour, pulse if count > 1 else 1)
        return out


def limit(colours, max_ma):
    """Dims all LEDs together if they would draw more than `max_ma`. Returns (colours, mA drawn)."""
    idle = len(colours) * IDLE_MA
    lit = sum([r + g + b for r, g, b in colours]) * MA_PER_STEP
    room = max(0, max_ma - idle)
    if lit <= room:
        return colours, idle + lit
    k = room / lit
    return [(int(r * k), int(g * k), int(b * k)) for r, g, b in colours], max_ma
