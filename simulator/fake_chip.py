"""A pretend ESP32-S3 that runs chip/main.py unchanged.

It stands in for the parts of MicroPython that a computer does not have: the LED wire, the wifi,
the clock and the restart. Everything the program decides is the real program.
"""
import builtins
import gzip
import io
import json
import os
import runpy
import socket as real_socket
import ssl as real_ssl
import sys
import threading
import time as real_time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

SIMULATOR = Path(__file__).resolve().parent
CHIP = SIMULATOR.parent / "chip"
TICKS = 2 ** 30          # the chip's millisecond counter starts again here, after 12 days
CHIP_EPOCH = 946684800   # the chip counts seconds from the year 2000


class PowerOff(BaseException):
    """Ends the program at its next pause. Not an Exception, so the program cannot catch it."""


def module(name, **contents):
    made = ModuleType(name)
    made.__dict__.update(contents)
    return made


def read_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


class Recording:
    """Answers like Transitous, from a file of real S-trains."""

    def __init__(self):
        data = json.loads((SIMULATOR / "recorded_s_trains.json").read_text("utf-8"))
        self.start, self.end = read_time(data["from"]), read_time(data["until"])
        self._segments = [(read_time(s["departure"]), read_time(s["arrival"]), s) for s in data["segments"]]

    def answer(self, request):
        query = dict(pair.split("=") for pair in request.split()[1].split("?")[1].split("&"))
        start, end = read_time(query["startTime"]), read_time(query["endTime"])
        found = [s for leave, arrive, s in self._segments if arrive >= start and leave <= end]
        body = gzip.compress(json.dumps(found, ensure_ascii=False, separators=(",", ":")).encode())
        return b"HTTP/1.0 200 OK\r\nContent-Encoding: gzip\r\n\r\n" + body


class FakeChip:
    def __init__(self, start=None, speed=1, recording=None, contact=None, strip="GRB", program="main.py"):
        self.wifi_on, self.server_on = True, True   # switches on the page
        self.log = deque(maxlen=200)
        self.wire = b""                             # the last bytes sent to the LEDs
        self.pin, self.writes, self.requests, self.restarts = None, 0, 0, -1
        self.strip, self.program, self.recording = strip, program, recording
        self._contact, self._speed = contact, speed
        self._began, self._start = real_time.monotonic(), real_time.time() if start is None else start
        self._power, self._thread = None, None
        self._modules = {}

    # The world outside the chip

    def true_time(self):
        return self._start + (real_time.monotonic() - self._began) * self._speed

    def print(self, *words, **_):
        self.log.append(" ".join(map(str, words)))
        builtins.print("[chip]", *words)

    # Power

    def power_on(self):
        self.restarts += 1
        self._power = threading.Event()  # set when the power goes; each start gets its own
        self._thread = threading.Thread(target=self._run, args=(self._power,), daemon=True)
        self._thread.start()

    def power_off(self):
        self._power.set()
        self._thread.join(5)
        self.wire = bytes(len(self.wire))

    def _run(self, power):
        while not power.is_set():
            restart = threading.Event()  # machine.reset() stops both threads of the program
            try:
                self._start_program(power, restart)
                return
            except PowerOff:
                if power.is_set():
                    return
                self.restarts += 1
                self.print("--- restart ---")
            finally:
                restart.set()

    def _start_program(self, power, restart):
        modules = self._make_modules(power, restart)
        for name in [n for n in sys.modules if n == "ledmap" or n.startswith("ledmap.")]:
            del sys.modules[name]  # a restarted chip remembers nothing
        real = {name: sys.modules.get(name) for name in modules}
        sys.modules.update(modules)
        sys.path.insert(0, str(CHIP))
        os.chdir(CHIP)
        try:
            # The real modules come back as soon as the program has imported the fake ones.
            space = runpy.run_path(str(CHIP / self.program), {"print": self.print}, "chip_program")
            for name in list(sys.modules):
                if name.startswith("ledmap."):
                    sys.modules[name].print = self.print
        finally:
            sys.path.remove(str(CHIP))
            for name, module_ in real.items():
                if module_ is None:
                    del sys.modules[name]
                else:
                    sys.modules[name] = module_
        if "start" in space:
            space["start"]()
        else:
            space["run"]()

    # The modules that MicroPython has and Python lacks, or that must behave like on the chip

    def _make_modules(chip, power, restart):  # noqa: N805
        booted = real_time.monotonic()
        clock = {"offset": None}  # the chip starts in the year 2000 until it asks a time server

        def pause(seconds):
            end = real_time.monotonic() + seconds
            while True:
                if power.is_set() or restart.is_set():
                    raise PowerOff
                left = end - real_time.monotonic()
                if left <= 0:
                    return
                real_time.sleep(min(left, 0.2))

        def seconds():
            if clock["offset"] is None:
                return int(real_time.monotonic() - booted)
            return int(chip.true_time() - CHIP_EPOCH)

        def ticks_diff(a, b):
            return (a - b + TICKS // 2) % TICKS - TICKS // 2

        time = module(
            "time", time=seconds, sleep=pause, sleep_ms=lambda ms: pause(ms / 1000), ticks_diff=ticks_diff,
            ticks_ms=lambda: int((real_time.monotonic() - booted) * 1000) % TICKS,
            gmtime=lambda s: real_time.gmtime(s + CHIP_EPOCH))

        def settime():
            if not chip.wifi_on:
                raise OSError(-202)
            clock["offset"] = True

        def reset():
            raise PowerOff

        class Pin:
            OUT = 3

            def __init__(self, number, mode=None):
                self.number = number

            def init(self, mode):
                pass

        class NeoPixel:
            """Same byte order rules as MicroPython's own driver."""
            ORDER = (1, 0, 2, 3)

            def __init__(self, pin, n):
                self.pin, self.n, self.buf = pin, n, bytearray(n * 3)

            def __len__(self):
                return self.n

            def __setitem__(self, i, colour):
                if not 0 <= i < self.n:
                    raise IndexError("LED %d does not exist" % i)
                for part in range(3):
                    self.buf[i * 3 + self.ORDER[part]] = colour[part]

            def __getitem__(self, i):
                return tuple(self.buf[i * 3 + self.ORDER[part]] for part in range(3))

            def fill(self, colour):
                for i in range(self.n):
                    self[i] = colour

            def write(self):
                if power.is_set() or restart.is_set():
                    raise PowerOff
                chip.pin, chip.wire = self.pin.number, bytes(self.buf)
                chip.writes += 1

        class WLAN:
            def __init__(self, interface=0):
                self.joined = False

            def active(self, on=None):
                if on is False:
                    self.joined = False

            def connect(self, name, password):
                self.joined = True

            def isconnected(self):
                return self.joined and chip.wifi_on

        def thread(function, arguments):
            def run():
                try:
                    function(*arguments)
                except PowerOff:
                    pass
            threading.Thread(target=run, daemon=True).start()

        settings_file = CHIP / ("settings.py" if (CHIP / "settings.py").exists() else "settings_example.py")
        settings = module("settings", **runpy.run_path(str(settings_file)))
        if chip._contact is not None:
            settings.CONTACT = chip._contact
        return {
            "time": time, "machine": module("machine", Pin=Pin, reset=reset),
            "neopixel": module("neopixel", NeoPixel=NeoPixel), "network": module("network", WLAN=WLAN, STA_IF=0),
            "ntptime": module("ntptime", settime=settime), "settings": settings,
            "_thread": module("_thread", stack_size=lambda size: None, start_new_thread=thread),
            "deflate": module("deflate", GZIP=1, DeflateIO=lambda stream, kind: gzip.GzipFile(fileobj=stream)),
            "socket": module("socket", socket=lambda: Socket(chip), SOCK_STREAM=1, getaddrinfo=chip._look_up),
            "ssl": module("ssl", SSLContext=SSLContext, PROTOCOL_TLS_CLIENT=16, CERT_NONE=0)}

    def _look_up(self, host, port, *_):
        if not self.wifi_on:
            raise OSError(-202)
        return [(2, 1, 0, "", (host, port))]


class Socket:
    """A real connection, or the recording, with the page's switches in between."""

    def __init__(self, chip):
        self.chip, self.real, self.wait = chip, None, None

    def settimeout(self, seconds):
        self.wait = seconds

    def connect(self, address):
        if not self.chip.wifi_on or not self.chip.server_on:
            raise OSError(113)
        self.chip.requests += 1
        if not self.chip.recording:
            self.real = real_socket.create_connection(address, self.wait)

    def close(self):
        if self.real:
            self.real.close()


class SSLContext:
    verify_mode = None

    def __init__(self, protocol):
        pass

    def wrap_socket(self, raw, server_hostname):
        if raw.chip.recording:
            return Replay(raw.chip.recording)
        context = real_ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, real_ssl.CERT_NONE  # as on the chip
        raw.real = context.wrap_socket(raw.real, server_hostname=server_hostname)
        stream = raw.real.makefile("rwb", 0)
        reader = io.BufferedReader(stream)
        reader.write = raw.real.sendall
        return reader


class Replay(io.BytesIO):
    def __init__(self, recording):
        super().__init__()
        self.recording = recording

    def write(self, request):
        super().__init__(self.recording.answer(request.decode()))

