"""Runs the LED map on the ESP32-S3. Starts by itself when the board gets power."""
import _thread
import gc
import socket
import ssl
import time

import deflate
import machine
import neopixel
import network
import ntptime

import settings
from ledmap.app import App
from ledmap.lights import limit

TIMEOUT = 20           # seconds to wait for a server
SET_CLOCK_EVERY = 6 * 3600 * 1000
STUCK = 10 * 60 * 1000  # restart if the background work has been silent this long
FRAME_MS = 50


def open_url(url, headers):
    """Opens an https address and returns the unpacked answer as a stream.

    The server's certificate is not checked. Nothing secret is sent, and the worst a forged
    answer could do is show wrong trains.
    """
    host, path = url.split("//", 1)[1].split("/", 1)
    raw = socket.socket()
    try:
        raw.settimeout(TIMEOUT)
        raw.connect(socket.getaddrinfo(host, 443, 0, socket.SOCK_STREAM)[0][-1])
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_NONE
        stream = context.wrap_socket(raw, server_hostname=host)
        lines = ["GET /%s HTTP/1.0" % path, "Host: " + host]
        lines += ["%s: %s" % pair for pair in headers.items()]
        stream.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        status = stream.readline().split(None, 2)
        packed = False
        while True:
            line = stream.readline().strip().lower()
            if not line:
                break
            if line.startswith(b"content-encoding:") and b"gzip" in line:
                packed = True
        if len(status) < 2 or status[1] != b"200":
            raise OSError("server answered " + str(status))
        return Answer(raw, deflate.DeflateIO(stream, deflate.GZIP) if packed else stream)
    except Exception:
        raw.close()
        raise


class Answer:
    def __init__(self, raw, stream):
        self.raw, self.read = raw, stream.read

    def close(self):
        self.raw.close()


class Background:
    """Wifi, clock and train data, in a second thread so that the lights keep moving."""

    def __init__(self, app):
        self.app, self.clock_set, self.alive = app, False, time.ticks_ms()
        self._clock_at = 0
        self.wifi = network.WLAN(network.STA_IF)

    def connect(self):
        if self.wifi.isconnected():
            return True
        print("Connecting to wifi", settings.WIFI_NAME)
        try:
            self.wifi.active(False)  # a clean start also clears a failed earlier attempt
            self.wifi.active(True)
            self.wifi.connect(settings.WIFI_NAME, settings.WIFI_PASSWORD)
        except OSError as error:
            print("Wifi:", repr(error))
        for _ in range(20):
            if self.wifi.isconnected():
                print("Wifi connected")
                return True
            time.sleep(1)
        print("No wifi, trying again soon")
        return False

    def set_clock(self):
        if self.clock_set and time.ticks_diff(time.ticks_ms(), self._clock_at) < SET_CLOCK_EVERY:
            return
        try:
            ntptime.settime()
            self.clock_set, self._clock_at = True, time.ticks_ms()
        except Exception as error:
            print("Setting the clock failed:", repr(error))
            time.sleep(15)  # be gentle with the time server

    def step(self):
        self.alive = time.ticks_ms()
        online = self.connect()
        if online:
            self.set_clock()
        if self.clock_set:  # without wifi the clock keeps running and the timetable still works
            self.app.work(online)
        gc.collect()

    def run(self):
        while True:
            try:
                self.step()
            except Exception as error:
                print("Background:", repr(error))
            time.sleep(1)


def main():
    app = App(settings.BRIGHTNESS, settings.CONTACT, open_url)
    pixels = neopixel.NeoPixel(machine.Pin(settings.LED_PIN, machine.Pin.OUT), app.network.count)
    pixels.ORDER = tuple(settings.LED_ORDER.index(c) for c in "RGB")  # where red, green and blue go
    background = Background(app)
    _thread.stack_size(24 * 1024)  # secure connections need more than the usual 4 kB
    _thread.start_new_thread(background.run, ())
    last = [None] * app.network.count
    while True:
        started = time.ticks_ms()
        colours, _ = limit(app.colours(started % 1000000 / 500), settings.LIMIT_MA)
        if app.trips is None and started // 1000 % 2:  # the faint lights blink until the clock is set
            colours = [(0, 0, 0)] * len(colours)
        if colours != last:
            for led, colour in enumerate(colours):
                if colour != last[led]:
                    pixels[led] = colour
            pixels.write()
            last = colours
        if time.ticks_diff(started, background.alive) > STUCK:
            raise RuntimeError("the background work is stuck")
        time.sleep_ms(max(1, FRAME_MS - time.ticks_diff(time.ticks_ms(), started)))


def start():
    try:
        main()
    except Exception as error:  # Ctrl-C still stops the program
        print("Stopped:", repr(error), "- restarting in 60 seconds")
        time.sleep(60)
        machine.reset()


if __name__ == "__main__":
    start()
