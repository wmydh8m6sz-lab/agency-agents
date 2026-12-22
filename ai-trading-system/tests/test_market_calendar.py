import datetime as dt

from trading import market_calendar as mc


def test_nyse_holidays_2026_2027():
    closed = {dt.date(2026, 12, 25), dt.date(2027, 1, 1), dt.date(2027, 1, 18), dt.date(2027, 2, 15),
              dt.date(2027, 3, 26), dt.date(2027, 5, 31), dt.date(2027, 6, 18), dt.date(2027, 7, 5),
              dt.date(2027, 9, 6), dt.date(2027, 11, 25), dt.date(2027, 12, 24),
              dt.date(2026, 4, 3), dt.date(2026, 11, 26)}
    for d in closed:
        assert not mc.is_trading_day(d), d
    for d in (dt.date(2026, 12, 23), dt.date(2026, 12, 24), dt.date(2026, 12, 31), dt.date(2027, 12, 31)):
        assert mc.is_trading_day(d), d  # 31.12.2027: Nowy Rok 2028 w sobotę nie jest odbierany


def test_early_close_on_christmas_eve():
    assert mc.close_time(dt.date(2026, 12, 24)) == dt.time(13, 0)
    assert mc.close_time(dt.date(2026, 11, 27)) == dt.time(13, 0)
    assert mc.close_time(dt.date(2026, 12, 23)) == dt.time(16, 0)
    # 24.12.2026, 14:00 w NY (20:00 PL) — już po skróconej sesji
    assert not mc.is_open(dt.datetime(2026, 12, 24, 19, 0, tzinfo=dt.UTC))
    assert mc.is_open(dt.datetime(2026, 12, 24, 16, 0, tzinfo=dt.UTC))
    assert not mc.is_open(dt.datetime(2026, 12, 25, 16, 0, tzinfo=dt.UTC))
