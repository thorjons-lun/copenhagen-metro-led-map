# LED map software

Python code that shows the Copenhagen Metro and S-tog on the LED board.

## How it works

The ESP32-S3 chip on the board does everything itself. No computer has to stay on.

| Trains | Where the positions come from |
|---|---|
| S-tog | Live times from [Transitous](https://transitous.org), asked for every 2.5 minutes |
| Metro | The timetable stored on the board. There is no live source for the metro that we can use |
| S-tog, when the live times are missing | The same stored timetable |

Positions are worked out from departure and arrival times. They are not GPS positions.

If the wifi or Transitous fails, the last live answer is used for up to 8 minutes, then the timetable takes over. The board keeps trying and goes back to live times by itself.

## Try it on your computer first

You need [Python](https://www.python.org/downloads/) 3.9 or newer. Open a terminal in this folder and run:

```
python run_on_computer.py
```

Then open http://localhost:8000. To see a weekday rush hour, add `--at 2027-01-06T08:00`.
On a Mac, type `python3` instead of `python` here and below.

## Settings

Copy `chip/settings_example.py` to `chip/settings.py` and fill in:

- `WIFI_NAME` and `WIFI_PASSWORD`. The chip only uses 2.4 GHz wifi.
- `CONTACT`: an email or web address. Transitous requires one, and it is sent to them with every request. While it is empty the board makes no requests, and all trains follow the timetable.

`settings.py` holds your wifi password, so never share that file.

**Before the board runs all day on live times**, read the [Transitous rules](https://transitous.org/api/). They allow non-commercial projects with published source code, and they ask you to contact them before you make automated requests. This program makes about 576 small requests a day.

## Put it on the board

1. Install two tools: `python -m pip install esptool mpremote`
2. Download the file with `SPIRAM_OCT` in its name from [micropython.org](https://www.micropython.org/download/ESP32_GENERIC_S3) (the newest one ending in `.bin`). This is right for an ESP32-S3 marked N8R8.
3. Connect the board with a USB cable and install MicroPython. This erases what is on the chip. Use the name of the file you downloaded:

   ```
   python -m esptool erase-flash
   python -m esptool write-flash 0 ESP32_GENERIC_S3-SPIRAM_OCT-20260824-v1.29.0.bin
   ```

   If the chip is not found, hold its BOOT button, press RESET, let go of BOOT, and try again. Press RESET when it is done.
4. Check the wiring first. From the `chip` folder here:

   ```
   python -m mpremote cp board_test.py led_map.json :
   python -m mpremote exec "import board_test; board_test.run()"
   ```
5. Copy the program, from the same folder:

   ```
   python -m mpremote cp -r ledmap :
   python -m mpremote cp led_map.json timetable.json settings.py main.py :
   python -m mpremote reset
   ```

The program now starts whenever the board gets power. All stations blink faintly until the clock is set over wifi, then the trains appear.

## If something is wrong

Run `python -m mpremote repl` in a terminal and press Ctrl-D to restart the program. It prints what it is doing. Ctrl-C stops the program, and Ctrl-X closes the window.

| What you see | What to do |
|---|---|
| Faint blinking that does not stop | Wrong wifi name or password, or a 5 GHz network |
| `no module named 'settings'` | `settings.py` was not copied |
| Red and green are swapped | Set `LED_ORDER = "RGB"` |
| Too bright or too dark | Change `BRIGHTNESS`. The total current stays under `LIMIT_MA` |
| `Live trains failed` | Nothing. It tries again, waiting longer each time, up to 30 minutes |

After changing `settings.py`, copy it again: `python -m mpremote cp settings.py :` and then `python -m mpremote reset`.

## Keep it up to date

- **Timetable:** the stored one is the week of 4 January 2027, repeated. Holidays are not in it. The program slows M3 down on purpose: Rejseplanen's file says 23 minutes for a full loop, the metro operator says about 28. Renew it every few months, as `tools/make_timetable.py` explains.
- **LED numbers:** `chip/led_map.json` comes with the design files of the board. If the design changes, copy the new file here and to the board.

## Files

- `chip/main.py`: wifi, clock and LEDs, for the ESP32 only
- `chip/board_test.py`: wiring test
- `chip/ledmap/live.py`: live S-trains
- `chip/ledmap/timetable.py`: trains from the stored timetable
- `chip/ledmap/app.py`: chooses between them
- `chip/ledmap/trips.py`: where a train is right now
- `chip/ledmap/lights.py`: colours, tails, pulses and the current limit
- `tests/`: run with `python -m pytest`

## Data and license

The code is under the MIT license (see `LICENSE`). The train data is not:

- `chip/timetable.json` is taken from [Rejseplanen's GTFS file](https://www.rejseplanen.info/labs/GTFS.zip), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It holds one week, metro and S-tog only, in a shorter format.
- `tests/transitous_sample.json` is one answer from Transitous cut down to the S-trains and two other trains, also Rejseplanen's data. Live data comes from [these sources](https://transitous.org/sources/).
