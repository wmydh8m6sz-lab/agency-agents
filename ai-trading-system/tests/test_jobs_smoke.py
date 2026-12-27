"""Dymny test zadań harmonogramu na danych demonstracyjnych: żadne nie kończy się błędem."""

from trading.db import JobRun


def test_jobs_run_on_demo_data(env, s, monkeypatch):
    monkeypatch.setenv("ATS_DEMO_DATA", "true")
    from trading import config
    from trading.scheduler import jobs

    config.get_settings.cache_clear()
    monkeypatch.setattr(jobs, "_hist", None)
    monkeypatch.setattr(jobs, "_closed_today", lambda: None)
    monkeypatch.setattr(jobs, "market_open_now", lambda: True)
    monkeypatch.setattr("trading.data.research._sec_get", lambda *a, **k: None)
    monkeypatch.setattr("trading.data.research.macro_snapshot", lambda d: {"as_of": str(d), "data_gaps": []})
    from trading.agents.pipeline import Sources

    monkeypatch.setattr(Sources, "macro", staticmethod(lambda d: {"as_of": str(d), "data_gaps": []}))
    monkeypatch.setattr(Sources, "fomc", staticmethod(lambda: []))
    for fn in (jobs.monitor, jobs.premarket, jobs.decision_cycle, jobs.monitor, jobs.daily_report,
               jobs.weekly_report, jobs.monthly_report):
        fn()
    runs = s.query(JobRun).all()
    bad = [(r.job, r.detail) for r in runs if r.status != "OK"]
    print([(r.job, (r.detail or "")[:80]) for r in runs])
    assert len(runs) == 7 and not bad, bad
