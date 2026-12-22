"""Kalendarz sesji NYSE/Nasdaq liczony regułami (bez sieci, testowalny).

Pokrywa stałe święta giełdowe i skrócone sesje (zamknięcie 13:00 NY). Nadzwyczajne
zamknięcia (np. żałoba narodowa) nie są tu ujęte — wtedy chroni kontrola świeżości notowań.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _easter(year: int) -> dt.date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return dt.date(year, month, day)


def _observed(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=1) if d.weekday() == 5 else d + dt.timedelta(days=1) if d.weekday() == 6 else d


def holidays(year: int) -> dict[dt.date, str]:
    h = {
        _nth_weekday(year, 1, 0, 3): "Dzień Martina Luthera Kinga",
        _nth_weekday(year, 2, 0, 3): "Dzień Prezydentów",
        _easter(year) - dt.timedelta(days=2): "Wielki Piątek",
        _last_weekday(year, 5, 0): "Memorial Day",
        _observed(dt.date(year, 7, 4)): "Dzień Niepodległości",
        _nth_weekday(year, 9, 0, 1): "Święto Pracy (Labor Day)",
        _nth_weekday(year, 11, 3, 4): "Święto Dziękczynienia",
        _observed(dt.date(year, 12, 25)): "Boże Narodzenie",
    }
    ny = dt.date(year, 1, 1)
    if ny.weekday() != 5:  # Nowy Rok w sobotę nie jest odbierany w piątek (koniec roku rozliczeniowego)
        h[_observed(ny)] = "Nowy Rok"
    if year >= 2022:
        h[_observed(dt.date(year, 6, 19))] = "Juneteenth"
    return h


def holiday_name(d: dt.date) -> str | None:
    return holidays(d.year).get(d)


def is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and holiday_name(d) is None


def close_time(d: dt.date) -> dt.time:
    """Godzina zamknięcia (czas NY): 13:00 w dni skróconych sesji, inaczej 16:00."""
    early = {_nth_weekday(d.year, 11, 3, 4) + dt.timedelta(days=1), dt.date(d.year, 12, 24), dt.date(d.year, 7, 3)}
    return dt.time(13, 0) if d in early and is_trading_day(d) else dt.time(16, 0)


def is_open(now_utc: dt.datetime | None = None) -> bool:
    ny = (now_utc or dt.datetime.now(dt.UTC)).astimezone(NY)
    return is_trading_day(ny.date()) and dt.time(9, 30) <= ny.time() <= close_time(ny.date())
