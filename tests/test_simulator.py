"""Runs chip/main.py on the pretend chip, 60 times as fast as real time. Takes about half a minute."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from run_on_computer import LIMIT_MA, leds_from_wire, state  # noqa: E402
from simulator.fake_chip import FakeChip, Recording  # noqa: E402


@pytest.fixture
def chip():
    made = []

    def make(*arguments, **options):
        made.append(FakeChip(*arguments, **options))
        made[0].power_on()
        return made[0]
    yield make
    made[0].power_off()


def wait(chip, true, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = state(chip)
        assert now["ma"] <= LIMIT_MA
        if now["leds"] and true(now):
            return now
        time.sleep(0.05)
    raise AssertionError("did not happen; the chip printed: " + "\n".join(chip.log))


def last_source(now):
    return [line for line in now["log"] if line.startswith("S-trains now follow")][-1:]


LIVE, TABLE = ["S-trains now follow live times"], ["S-trains now follow the timetable"]


def test_live_trains_faults_and_recovery(chip):
    recording = Recording()
    c = chip(recording.start + 120, 60, recording, "simulator")
    now = wait(c, lambda s: last_source(s) == LIVE)
    assert c.pin == 4 and len(now["leds"]) == 269
    bright = wait(c, lambda s: sum(max(led) > 60 for led in s["leds"]) > 60)
    assert bright["leds"][258:262] == [(0, 49, 15), (62, 42, 0), (62, 5, 2), (0, 32, 62)]  # the key: M1 to M4

    c.server_on = False
    wait(c, lambda s: any("Live trains failed" in line for line in s["log"]))
    now = wait(c, lambda s: last_source(s) == TABLE)
    assert sum(max(led) > 60 for led in now["leds"]) > 40  # the map stays full of trains
    c.server_on = True
    wait(c, lambda s: last_source(s) == LIVE, 25)


def test_no_wifi_then_power_cut(chip):
    c = chip(1799218800, 1, None, "")  # 2027-01-06 08:00 in Copenhagen
    wait(c, lambda s: last_source(s) == TABLE)
    c.wifi_on = False
    time.sleep(1.5)
    wait(c, lambda s: sum(max(led) > 60 for led in s["leds"]) > 60)  # goes on without wifi
    c.power_off()
    c.log.clear()
    c.power_on()
    wait(c, lambda s: max(map(max, s["leds"])) > 0)      # blinks: it does not know the time
    wait(c, lambda s: max(map(max, s["leds"])) == 0)
    c.wifi_on = True
    wait(c, lambda s: last_source(s) == TABLE)
    assert c.requests == 0                               # no contact, so nobody was asked


def test_crash_is_caught(chip):
    c = chip(1799218800, 1, None, "")
    wait(c, lambda s: last_source(s) == TABLE)
    sys.modules["ledmap.lights"].cos = None              # breaks the drawing of shared lights
    wait(c, lambda s: any(line.startswith("Stopped:") for line in s["log"]))


def test_wiring_test_and_colour_order(chip):
    c = chip(program="board_test.py")
    first = wait(c, lambda s: max(s["leds"][5]) > 0)
    assert max(first["leds"][4]) == 0                    # one LED at a time
    assert leds_from_wire(bytes((1, 2, 3)), "RGB") == [(1, 2, 3)]
    assert leds_from_wire(bytes((1, 2, 3)), "GRB") == [(2, 1, 3)]
