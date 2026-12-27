from decimal import Decimal as D

import pandas as pd

from trading.execution.trailing import proposed_stop


def bars(closes):
    return pd.DataFrame({"close": closes}, index=pd.date_range("2026-12-01", periods=len(closes), freq="B"))


def test_no_change_without_profit():
    assert proposed_stop(D(100), D(92), D(92), bars([100, 101, 99, 103]), D(2))[0] is None


def test_breakeven_then_trailing_never_lower():
    # R = 8; 1,5 R = 112 → stop na ~100,2
    s, why = proposed_stop(D(100), D(92), D(92), bars([100, 105, 113, 112]), D(2))
    assert s == D("100.20") and "cenę zakupu" in why
    # 2 R = 116; najwyższe 130 − 3×2 = 124, ale ≤ ostatnie 127 × 0,97 = 123,19
    s, why = proposed_stop(D(100), D(92), D("100.20"), bars([100, 113, 130, 127]), D(2))
    assert s == D("123.19") and "podążający" in why
    # spadek ceny nie obniża stopu
    assert proposed_stop(D(100), D(92), D("123.19"), bars([100, 130, 118]), D(2))[0] is None


def test_invalid_inputs():
    assert proposed_stop(D(100), D(101), D(101), bars([100]), D(1))[0] is None


def test_trailing_job_moves_paper_stop(env, s, monkeypatch):
    import datetime as dt

    import numpy as np

    from tests.test_pipeline import FakeSources, _setup
    from trading.agents.pipeline import DecisionPipeline
    from trading.db import AuditEvent
    from trading.scheduler import jobs

    h, q, b = _setup(env, s)
    prop = DecisionPipeline(s, env, b, q, h, sources=FakeSources()).analyze("MSFT")
    assert prop.status == "EXECUTED", prop.rationale
    b.process_resting()
    cur = b.protective_stop("MSFT")
    assert cur and cur["stop"] == prop.stop_loss
    entry = b.get_account().positions["MSFT"].avg_price
    risk = float(entry - prop.stop_loss)

    class Up:  # po zakupie kurs rośnie o 3 R i lekko się cofa
        def get_daily_bars(self, sym, start, end=None):
            today = dt.date.today()
            idx = pd.bdate_range(end=today, periods=80)
            c = np.r_[np.full(60, float(entry)), np.linspace(float(entry), float(entry) + 3.2 * risk, 19), float(entry) + 3 * risk]
            df = pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 1e6}, index=idx)
            return df

    monkeypatch.setattr(jobs, "history_provider", lambda st: Up())
    prop.created_at = dt.datetime.combine(dt.date.today() - dt.timedelta(days=28), dt.time(15), tzinfo=dt.UTC)
    s.commit()
    done = jobs.trail_stops(s, env, b)
    new = b.protective_stop("MSFT")["stop"]
    assert done and new > entry, (done, new, entry)
    assert s.query(AuditEvent).filter(AuditEvent.action == "STOP_RAISED").count() == 1
    assert jobs.trail_stops(s, env, b) == []  # drugi przebieg: bez zmian (stop nie skacze)
