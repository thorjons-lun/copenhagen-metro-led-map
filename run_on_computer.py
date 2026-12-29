"""Simulator: runs the program for the chip on your computer and shows the LEDs in your browser.

  python run_on_computer.py                          now, with the settings in chip/settings.py
  python run_on_computer.py --recorded               40 minutes of recorded live S-trains, no internet needed
  python run_on_computer.py --at 2027-01-06T08:00    another Copenhagen time, from the timetable
  python run_on_computer.py --wiring-test            the wiring test instead of the trains

Add --speed 20 to --at or --recorded to make time run 20 times as fast.
Then open http://localhost:8000. Needs Python 3.9 or newer and nothing else.
"""
import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # keeps the folder clean for copying to the board
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "chip"))
from ledmap import clock  # noqa: E402
from simulator.fake_chip import FakeChip, Recording  # noqa: E402

LIMIT_MA = 2000   # what the board's wiring and power supply are planned for
DARK_MA, STEP_MA = 1, 20 / 255


def leds_from_wire(wire, order):
    """What the LEDs make of the bytes on the wire: (red, green, blue) each."""
    r, g, b = (order.index(c) for c in "RGB")
    return [(wire[i + r], wire[i + g], wire[i + b]) for i in range(0, len(wire), 3)]


def board():
    data = json.loads((HERE / "chip" / "led_map.json").read_text("utf-8"))
    leds = data["leds"]
    names = [led["station"] or (led["line"] + " in the line key" if led["kind"] == "key"
                                else "between " + " and ".join(led["between"])) for led in leds]
    return {"size": [data["board"]["width_mm"], data["board"]["height_mm"]],
            "at": [[led["x"], led["y"]] for led in leds], "names": names,
            "key": {led["led"]: led["line"] for led in leds if led["kind"] == "key"}, "routes": list(data["routes"].values())}


def state(chip):
    leds = leds_from_wire(chip.wire, chip.strip)
    now = int(chip.true_time())
    local = clock.text(now + clock.offset(now))
    return {"leds": leds, "ma": round(len(leds) * DARK_MA + sum(map(sum, leds)) * STEP_MA), "limit": LIMIT_MA,
            "time": local[:10] + " " + local[11:19], "wifi": chip.wifi_on, "server": chip.server_on,
            "writes": chip.writes, "requests": chip.requests, "pin": chip.pin, "log": list(chip.log)[-14:]}


def handler(chip):
    class Handler(BaseHTTPRequestHandler):
        def answer(self, body, kind="application/json"):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            if self.path == "/":
                self.answer((HERE / "simulator" / "page.html").read_text("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/board":
                self.answer(json.dumps(board()))
            elif self.path == "/state":
                self.answer(json.dumps(state(chip)))
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/wifi":
                chip.wifi_on = not chip.wifi_on
            elif self.path == "/server":
                chip.server_on = not chip.server_on
            elif self.path == "/power":
                chip.power_off()
                time.sleep(1)
                chip.power_on()
            else:
                return self.send_error(404)
            self.answer("{}")

        def log_message(self, *_):
            pass

    return Handler


def make_chip(options):
    start, contact, recording = None, None, None
    if options.recorded:
        recording = Recording()
        start, contact = recording.start + 120, "simulator"
    elif options.at:
        local = clock.parse((options.at + ":00")[:19] + "Z")
        start, contact = local - clock.offset(local - 3600), ""  # live trains are only known for now
    speed = options.speed if start is not None else 1
    return FakeChip(start, speed, recording, contact, options.strip,
                    "board_test.py" if options.wiring_test else "main.py")


def main():
    parser = argparse.ArgumentParser(description="Simulator for the LED map")
    parser.add_argument("--recorded", action="store_true", help="use recorded live S-trains")
    parser.add_argument("--at", help="Copenhagen time, such as 2027-01-06T08:00")
    parser.add_argument("--speed", type=int, choices=range(1, 61), default=1, metavar="1-60")
    parser.add_argument("--wiring-test", action="store_true", help="run chip/board_test.py")
    parser.add_argument("--strip", choices=("GRB", "RGB"), default="GRB",
                        help="colour order of the LEDs you pretend to have")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    chip = make_chip(options)
    server = ThreadingHTTPServer(("127.0.0.1", options.port), handler(chip))
    chip.power_on()
    print(f"Open http://localhost:{options.port} in a browser. Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
