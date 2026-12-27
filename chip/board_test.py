"""Wiring test for the Copenhagen metro and S-tog LED map (269 LEDs). MicroPython, ESP32-S3.

Copy this file and led_map.json to the board, then run:  import board_test; board_test.run()
"""
import json
import time

from machine import Pin
from neopixel import NeoPixel

PIN = 4                                # through the level shifter to LED 0
ORDER = "GRB"                          # if red and green are swapped, change this to "RGB"
COLOURS = {"M1": (0, 90, 35), "M2": (90, 55, 0), "M3": (100, 8, 4), "M4": (0, 45, 90),
           "A": (0, 60, 90), "B": (20, 85, 8), "Bx": (50, 80, 15), "C": (100, 35, 0), "E": (50, 25, 85),
           "F": (95, 65, 0), "H": (100, 20, 2)}
LIMIT_MA = 2000                        # most current all LEDs together may draw
MA_PER_STEP = 20 / 255                 # about 20 mA for one colour at full brightness
IDLE_MA = 1                            # what an LED draws when dark


class Board:
    def __init__(self, path="led_map.json"):
        with open(path) as fh:
            self.map = json.load(fh)
        self.np = NeoPixel(Pin(PIN, Pin.OUT), len(self.map["leds"]))

    def clear(self):
        self.np.fill((0, 0, 0))

    def set(self, led, colour):
        r, g, b = colour
        self.np[led] = (r, g, b) if ORDER == "GRB" else (g, r, b)      # NeoPixel itself sends GRB

    def show(self):
        """Send the colours, dimmed as far as needed to stay under LIMIT_MA."""
        n = len(self.np)
        total = sum(sum(self.np[i]) for i in range(n)) * MA_PER_STEP
        room = LIMIT_MA - n * IDLE_MA
        if total > room:
            k = room / total
            for i in range(n):
                self.np[i] = tuple(int(v * k) for v in self.np[i])
        self.np.write()


def run():
    b = Board()
    leds = b.map["leds"]
    print("1. LEDs 0 to", len(leds) - 1, "in order. The fault is at the first dark one, or just before it.")
    for l in leds:
        b.clear()
        b.set(l["led"], (60, 60, 60))
        b.show()
        time.sleep_ms(120)
    print("2. Red, green, blue. If red and green are swapped, change ORDER.")
    for c in ((80, 0, 0), (0, 80, 0), (0, 0, 80)):
        for l in leds:
            b.set(l["led"], c)
        b.show()
        time.sleep_ms(1500)
    print("3. Each line, light by light.")
    for line in COLOURS:
        b.clear()
        for i in b.map["routes"][line]:
            print(line, i, leds[i]["station"] or " / ".join(leds[i]["between"]))
            b.set(i, COLOURS[line])
            b.show()
            time.sleep_ms(150)
    print("4. The line key. These lights stay on in the finished map.")
    b.clear()
    for line, i in b.map["key"].items():
        print(line, i)
        b.set(i, COLOURS[line])
        b.show()
        time.sleep_ms(500)
    time.sleep_ms(2000)
    b.clear()
    b.show()
