"""Shows the LED map on your computer, with the same code that runs on the board. No board needed.

  python run_on_computer.py                         now
  python run_on_computer.py --at 2027-01-06T08:00   another Copenhagen time, from the timetable

Then open http://localhost:8000 in a browser. Needs Python 3.9 or newer and nothing else.
"""
import argparse
import gzip
import importlib.util
import json
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CHIP = Path(__file__).resolve().parent / "chip"
sys.path.insert(0, str(CHIP))
sys.dont_write_bytecode = True  # keeps the folder clean for copying to the board
from ledmap import clock  # noqa: E402
from ledmap.app import App  # noqa: E402
from ledmap.lights import limit  # noqa: E402

PAGE = """<!doctype html><meta charset="utf-8"><title>LED map</title>
<style>body{margin:0;background:#0b0b0c;color:#d6d6d2;font:14px sans-serif}
#info{position:fixed;top:12px;left:12px}canvas{display:block;margin:auto}</style>
<div id="info"></div><canvas id="map"></canvas><script>
const canvas = document.getElementById("map"), draw = canvas.getContext("2d");
let leds;
async function next() {
  try {
    const state = await (await fetch("/state")).json();
    const [w, h] = leds.size, k = Math.min(innerWidth / w, innerHeight / h), dpr = devicePixelRatio;
    canvas.width = w * k * dpr; canvas.height = h * k * dpr;
    canvas.style.width = w * k + "px"; canvas.style.height = h * k + "px";
    draw.scale(k * dpr, k * dpr);
    leds.at.forEach(([x, y], i) => {
      // LEDs look far brighter than the same numbers on a screen
      const c = state.colours[i].map(v => Math.round(255 * Math.pow(v / 255, 0.45)));
      draw.fillStyle = `rgb(${c})`;
      draw.beginPath(); draw.arc(x, h - y, 2.2, 0, 7); draw.fill();
    });
    document.getElementById("info").textContent = state.info;
  } catch (e) { document.getElementById("info").textContent = "The program has stopped."; }
  setTimeout(next, 100);
}
fetch("/leds").then(r => r.json()).then(r => { leds = r; next(); });
</script>"""


def load_settings():
    path = CHIP / "settings.py"
    if not path.exists():
        path = CHIP / "settings_example.py"
    spec = importlib.util.spec_from_file_location("settings", path)
    settings = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(settings)
    return settings


def open_url(url, headers):
    answer = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20)
    return gzip.GzipFile(fileobj=answer) if answer.headers.get("Content-Encoding") == "gzip" else answer


def main():
    parser = argparse.ArgumentParser(description="The LED map on your computer")
    parser.add_argument("--at", help="Copenhagen time, such as 2027-01-06T08:00")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    settings = load_settings()
    now = clock.now
    if options.at:
        local = clock.parse((options.at + ":00")[:19] + "Z")
        shift = local - clock.offset(local - 3600) - clock.now()
        now = lambda: clock.now() + shift  # noqa: E731
    app = App(settings.BRIGHTNESS, "" if options.at else settings.CONTACT, open_url, str(CHIP) + "/", now)
    app.work(False)
    size = json.loads((CHIP / "led_map.json").read_text("utf-8"))["board"]
    lock = threading.Lock()

    def background():
        while True:
            app.work(True)
            time.sleep(1)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind = "application/json"
            if self.path == "/leds":
                body = json.dumps({"size": [size["width_mm"], size["height_mm"]], "at": app.network.positions})
            elif self.path == "/state":
                with lock:
                    colours, ma = limit(app.colours(time.time() % 1000 * 2), settings.LIMIT_MA)
                    count = len(app.trains(now()))
                body = json.dumps({"colours": colours, "info": "%d trains, S-trains from %s, about %.1f A" % (
                    count, "live times" if app.source == "live" else "the timetable", ma / 1000)})
            elif self.path == "/":
                kind, body = "text/html; charset=utf-8", PAGE
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_):
            pass

    threading.Thread(target=background, daemon=True).start()
    print(f"Open http://localhost:{options.port} in a browser. Press Ctrl-C to stop.")
    try:
        ThreadingHTTPServer(("127.0.0.1", options.port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
