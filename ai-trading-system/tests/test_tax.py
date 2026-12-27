import datetime as dt
from decimal import Decimal as D

from trading.audit.tax import Fill, pit38, to_csv

RATES = {dt.date(2026, 3, 2): D("4.00"), dt.date(2026, 6, 1): D("3.80"), dt.date(2026, 9, 1): D("3.70")}


def rate_before(cur, d):
    k = max(x for x in RATES if x < d)
    return RATES[k], k


def t(y, m, d):
    return dt.datetime(y, m, d, 15, 0, tzinfo=dt.UTC)


def test_fifo_pln_d_minus_1():
    fills = [Fill(t(2026, 3, 3), "V", "BUY", D(2), D(100), D(1)),     # kurs 4,00 → koszt (200+1)×4 = 804
             Fill(t(2026, 6, 2), "V", "BUY", D(2), D(110), D(1)),     # kurs 3,80 → (220+1)×3,8 = 839,80
             Fill(t(2026, 9, 2), "V", "SELL", D(3), D(130), D(1))]    # kurs 3,70
    r = pit38(fills, 2026, rate_before)
    row = r["sales"][0]
    assert row["nbp_table_date"] == "2026-09-01"
    assert D(row["income_pln"]) == D("1443.00")              # 3 × 130 × 3,70
    assert D(row["costs_pln"]) == D("804") + D("419.90") + D("3.70")  # 2 szt. z 1. partii + 1 z 2. + prowizja
    assert r["tax_19pct_pln"] == str((D(row["gain_pln"]).quantize(D(1)) * D("0.19")).quantize(D(1)))
    assert "RAZEM przychód" in to_csv(r)


def test_sale_in_other_year_not_counted_and_unknown_cost_warned():
    fills = [Fill(t(2026, 9, 2), "X", "SELL", D(1), D(10))]
    assert pit38(fills, 2025, rate_before)["sales"] == []
    r = pit38(fills, 2026, rate_before)
    assert r["warnings"] and r["sales"][0]["costs_pln"] == "0.00"


def test_paper_fills_feed_the_tax_report(env, s):
    from tests.test_pipeline import FakeSources, _setup
    from trading.agents.pipeline import DecisionPipeline

    h, q, b = _setup(env, s)
    assert DecisionPipeline(s, env, b, q, h, sources=FakeSources()).analyze("MSFT").status == "EXECUTED"
    today = dt.date.today()
    fills = b.get_fills(today - dt.timedelta(days=1), today + dt.timedelta(days=1))
    assert len(fills) == 1 and fills[0].side == "BUY" and fills[0].symbol == "MSFT"
    r = pit38(fills, today.year, lambda cur, d: (D("3.6"), d - dt.timedelta(days=1)))
    assert r["sales"] == [] and r["tax_19pct_pln"] == "0"


def test_closed_trade_stats():
    from trading.audit.journal import closed_text, closed_trades

    fills = [Fill(t(2026, 3, 3), "V", "BUY", D(2), D(100)), Fill(t(2026, 4, 3), "V", "SELL", D(2), D(110)),
             Fill(t(2026, 5, 3), "X", "BUY", D(1), D(50)), Fill(t(2026, 6, 3), "X", "SELL", D(1), D(45))]
    c = closed_trades(fills)
    assert c["closed"] == 2 and c["win_rate"] == 0.5 and c["profit_factor"] == 4.0
    assert "zyskownych 50%" in closed_text(c)


def test_dividends_credit_limited_to_treaty_rate():
    from trading.audit.tax import Dividend, dividends_pl

    divs = [Dividend(dt.date(2026, 9, 2), "V", D(10), D("1.50")),   # 15% w USA (W-8BEN)
            Dividend(dt.date(2026, 9, 2), "KO", D(10), D(3))]       # 30% w USA (brak W-8BEN)
    r = dividends_pl(divs, 2026, rate_before)
    assert r["gross_pln"] == "74.00"                  # 20 × 3,70
    assert r["credit_pln"] == "11.10"                 # 2 × 15% × 37
    assert r["tax_due_pln"] == "3"                    # 19% × 74 = 14,06 − 11,10 = 2,96 → 3
    rep = pit38([], 2026, rate_before)
    rep["dividends"] = r
    assert "DYWIDENDY" in to_csv(rep)


def test_alpaca_dividends_merge_withholding():
    import httpx

    from trading.brokers.alpaca import AlpacaBroker

    def handler(req):
        return httpx.Response(200, json=[
            {"id": "1", "activity_type": "DIV", "symbol": "V", "date": "2026-12-01", "net_amount": "1.34"},
            {"id": "2", "activity_type": "DIVNRA", "symbol": "V", "date": "2026-12-01", "net_amount": "-0.20"}])

    divs = AlpacaBroker("PKTEST", "s", transport=httpx.MockTransport(handler)).get_dividends(dt.date(2026, 1, 1),
                                                                                          dt.date(2026, 12, 31))
    assert len(divs) == 1 and divs[0].gross == D("1.34") and divs[0].withheld == D("0.20")
