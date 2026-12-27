"""Copenhagen time without a time zone library. Times are whole seconds since 1970, in UTC.

Whole seconds, because decimal numbers on the ESP32 are too coarse to hold a date and a second.
"""
import time

EPOCH = 946684800 if time.gmtime(0)[0] == 2000 else 0  # the ESP32 counts from 2000, computers from 1970
DAY = 86400


def now():
    return int(time.time()) + EPOCH


def days(year, month, day):
    """Days from 1 January 1970 to a date."""
    y = year - (month <= 2)
    of_year = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    return y * 365 + y // 4 - y // 100 + y // 400 + of_year - 719468


def date(day):
    """The opposite of days(): (year, month, day)."""
    z = day + 719468
    era = z // 146097
    n = z % 146097
    y = (n - n // 1460 + n // 36524 - n // 146096) // 365
    n -= 365 * y + y // 4 - y // 100
    m = (5 * n + 2) // 153
    month = m + 3 if m < 10 else m - 9
    return y + era * 400 + (month <= 2), month, n - (153 * m + 2) // 5 + 1


def weekday(day):
    """0 is Monday."""
    return (day + 3) % 7


def offset(utc):
    """Seconds Copenhagen is ahead: summer time from the last Sunday of March to that of October, 01:00 UTC."""
    year = date(utc // DAY)[0]
    start, end = (days(year, month, 31) for month in (3, 10))
    start, end = ((d - (weekday(d) + 1) % 7) * DAY + 3600 for d in (start, end))
    return 7200 if start <= utc < end else 3600


def service_day(day):
    """UTC second that a timetable day counts from: noon minus 12 hours, by the GTFS rules."""
    noon = day * DAY + 43200
    return noon - offset(noon - 3600) - 43200


def parse(text):
    """'2026-12-27T16:33:00Z' -> seconds since 1970."""
    if text[19:] != "Z":
        raise ValueError("unexpected time: " + text)
    return (days(int(text[:4]), int(text[5:7]), int(text[8:10])) * DAY
            + int(text[11:13]) * 3600 + int(text[14:16]) * 60 + int(text[17:19]))


def text(utc):
    y, m, d = date(utc // DAY)
    s = utc % DAY
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (y, m, d, s // 3600, s // 60 % 60, s % 60)
