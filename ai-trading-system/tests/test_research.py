import datetime as dt

from trading.data import research


def _fact(val, end, filed, start=None):
    return {"val": val, "end": end, "start": start or f"{int(end[:4])}-01-01", "filed": filed, "form": "10-K", "fp": "FY"}


def test_fundamentals_capex_fallback_fcf_and_latest_filing(monkeypatch):
    facts = {"facts": {"us-gaap": {
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
            _fact(100, "2024-12-31", "2025-02-01"), _fact(90, "2024-12-31", "2026-02-01"),  # korekta w późniejszym 10-K
            _fact(120, "2025-12-31", "2026-02-01")]}},
        # stare pojęcie z danymi tylko do 2017 — nie może zablokować nowszego
        "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [_fact(5, "2016-12-31", "2017-02-10")]}},
        "PaymentsToAcquireProductiveAssets": {"units": {"USD": [
            _fact(40, "2024-12-31", "2025-02-01"), _fact(70, "2025-12-31", "2026-02-01"),
            _fact(999, "2026-12-31", "2027-02-01")]}},  # złożone po as_of — nie może wyciec
    }}}

    def fake(url, cache, max_age_h):
        return {"0": {"cik_str": 1, "ticker": "AMZN"}} if "tickers" in url else facts

    monkeypatch.setattr(research, "_sec_get", fake)
    out = research.fundamentals("AMZN", dt.date(2026, 12, 21))
    rows = {r["fiscal_year_end"]: r for r in out["annual"]}
    assert set(rows) == {2016, 2024, 2025}
    assert rows[2024]["operating_cf"] == 90 and rows[2024]["latest_filing_date"] == "2026-02-01"
    assert rows[2025]["capex"] == 70 and rows[2025]["free_cash_flow"] == 50


def test_partial_session_volume_uses_last_closed_session():
    import numpy as np
    import pandas as pd

    from trading.data import indicators as ind

    idx = pd.date_range(end="2026-12-22", periods=80, freq="B")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": np.linspace(90, 110, 80),
                       "volume": 1_000_000.0}, index=idx)
    df.iloc[-1, df.columns.get_loc("volume")] = 100_000.0  # 20 minut po otwarciu
    morning = dt.datetime(2026, 12, 22, 14, 50, tzinfo=dt.UTC)  # 9:50 w Nowym Jorku
    assert ind.last_bar_partial(df, morning)
    assert not ind.last_bar_partial(df, dt.datetime(2026, 12, 22, 21, 30, tzinfo=dt.UTC))
    s = ind.summarize(df, partial_last=True)
    assert s["volume_vs_avg20"] == 1.0 and "volume_note" in s
    assert ind.summarize(df)["volume_vs_avg20"] == 0.1


def test_wide_iex_quote_does_not_inflate_limit_order_cost():
    from decimal import Decimal

    from trading.domain import Quote
    from trading.risk.engine import estimate_costs

    # przypadek Visy 22.12: kwotowanie IEX szerokie na ~6%, limit 0,2% nad ostatnią transakcją
    q = Quote("V", Decimal("438.415"), dt.datetime.now(dt.UTC), "USD", bid=Decimal("425"), ask=Decimal("452"))
    notional = Decimal("876.86")
    wide = estimate_costs("paper", notional, Decimal(2), q, False)
    capped = estimate_costs("paper", notional, Decimal(2), q, False, limit_price=Decimal("439.29"))
    assert wide.spread_cost > Decimal(25)
    assert capped.spread_cost < Decimal("1.8")  # ≤ 0,2% wartości


def test_quarters_from_ytd_and_ttm(monkeypatch):
    def f(val, start, end, filed, form="10-Q"):
        return {"val": val, "start": start, "end": end, "filed": filed, "form": form, "fp": "Q"}

    facts = {"facts": {"us-gaap": {
        # przychody: kwartały podane wprost; IV kwartał tylko jako rok − 9M
        "Revenues": {"units": {"USD": [
            f(10, "2025-01-01", "2025-03-31", "2025-04-30"), f(11, "2025-04-01", "2025-06-30", "2025-07-30"),
            f(12, "2025-07-01", "2025-09-30", "2025-10-30"), f(33, "2025-01-01", "2025-09-30", "2025-10-30"),
            f(46, "2025-01-01", "2025-12-31", "2026-02-01", "10-K"), f(14, "2026-01-01", "2026-03-31", "2026-04-30"),
            f(99, "2026-04-01", "2026-06-30", "2026-07-30")]}},  # złożone po as_of
        # przepływy: tylko narastająco (jak w wielu 10-Q)
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
            f(5, "2025-01-01", "2025-03-31", "2025-04-30"), f(12, "2025-01-01", "2025-06-30", "2025-07-30"),
            f(20, "2025-01-01", "2025-09-30", "2025-10-30"), f(30, "2025-01-01", "2025-12-31", "2026-02-01", "10-K"),
            f(6, "2026-01-01", "2026-03-31", "2026-04-30")]}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [
            {"val": 7, "end": "2025-12-31", "filed": "2026-02-01", "form": "10-K"},
            {"val": 8, "end": "2026-03-31", "filed": "2026-04-30", "form": "10-Q"}]}},
    }}}
    monkeypatch.setattr(research, "_sec_get",
                        lambda url, c, m: {"0": {"cik_str": 1, "ticker": "X"}} if "tickers" in url else facts)
    out = research.fundamentals("X", dt.date(2026, 6, 1))
    q = {r["quarter_end"]: r for r in out["quarterly"]}
    assert q["2025-12-31"]["revenue"] == 13 and q["2025-12-31"]["operating_cf"] == 10
    assert q["2025-06-30"]["operating_cf"] == 7 and "2026-06-30" not in q
    assert out["ttm"]["revenue"] == 11 + 12 + 13 + 14 and out["ttm"]["operating_cf"] == 7 + 8 + 10 + 6
    assert out["latest_balance"]["cash"] == 8


def test_outcome_odds_stop_vs_target():
    import numpy as np
    import pandas as pd

    from trading.backtest.odds import outcome_odds

    rng = np.random.default_rng(3)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.015, 300))
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c},
                      index=pd.date_range("2025-01-01", periods=300, freq="B"))
    near = outcome_odds(df, c[-1], c[-1] * 0.94, c[-1] * 1.03)
    far = outcome_odds(df, c[-1], c[-1] * 0.94, c[-1] * 1.25)
    assert near["simulated"]["target_first"] > far["simulated"]["target_first"]
    s = far["simulated"]
    assert abs(s["target_first"] + s["stop_first"] + s["neither"] - 1) < 0.01
    assert far["historical"]["samples"] > 200
    assert outcome_odds(df, 100, 101, 110)["available"] is False


def test_form4_parsing_and_dtd_rejected():
    import pytest

    xml = b"""<?xml version="1.0"?><ownershipDocument>
    <reportingOwner><reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
    <nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-01</value></transactionDate>
    <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
    <transactionAmounts><transactionShares><value>1000</value></transactionShares>
    <transactionPricePerShare><value>50.5</value></transactionPricePerShare></transactionAmounts>
    </nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""
    tx = research._form4(xml)
    assert tx == [{"insider": "Doe Jane", "title": "Director", "code": "P", "date": "2026-12-01",
                   "value": 50500.0, "planned_10b5_1": False}]
    with pytest.raises(ValueError):
        research._form4(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
