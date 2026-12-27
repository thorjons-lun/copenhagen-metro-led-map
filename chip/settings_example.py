"""Your settings. Copy this file to settings.py and fill in that copy. Never share settings.py."""

WIFI_NAME = ""
WIFI_PASSWORD = ""

# An email or web address where the Transitous volunteers can reach you. They require one.
# It is sent to them with every request. While this is empty, no live data is fetched and
# all trains follow the timetable stored on the board.
CONTACT = ""

BRIGHTNESS = 0.35   # 0 to 1
LED_PIN = 4         # the ESP32 pin that goes through the level shifter to LED 0
LED_ORDER = "GRB"   # change to "RGB" if red and green are swapped
LIMIT_MA = 2000     # most current all LEDs together may draw; keep it under what your power supply gives
