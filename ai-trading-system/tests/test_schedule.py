"""Harmonogram działa w czasie Nowego Jorku niezależnie od strefy kontenera."""

import datetime as dt
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from trading.scheduler.jobs import NY, build_scheduler

PL = ZoneInfo("Europe/Warsaw")


def test_all_triggers_use_new_york_time():
    sch = build_scheduler(BackgroundScheduler)
    jobs = {j.func.__name__: j for j in sch.get_jobs()}
    assert all(str(j.trigger.timezone) == "America/New_York" for j in sch.get_jobs())
    after = dt.datetime(2026, 12, 22, 0, 0, tzinfo=PL)  # wtorek
    nxt = jobs["decision_cycle"].trigger.get_next_fire_time(None, after).astimezone(PL)
    assert (nxt.hour, nxt.minute) == (15, 50)  # 9:50 NY = 15:50 PL (zima)
    nxt = jobs["premarket_briefing"].trigger.get_next_fire_time(None, after).astimezone(PL)
    assert (nxt.hour, nxt.minute) == (14, 35)
    summer = dt.datetime(2027, 7, 6, 0, 0, tzinfo=PL)
    assert jobs["decision_cycle"].trigger.get_next_fire_time(None, summer).astimezone(NY).hour == 9
