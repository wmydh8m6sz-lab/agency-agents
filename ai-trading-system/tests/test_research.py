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
