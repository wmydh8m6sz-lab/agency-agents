"""Generator raportu backtestów: `python -m trading.backtest.report`.

Tworzy docs/06-backtest-raport.md oraz var/backtest.json (dla panelu).
"""

from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np

from ..config import ROOT
from ..data.public import fred_series, nbp_series, shiller_monthly
from .engine import CostModel, metrics, period_drawdown, period_return, run
from .strategies import DAILY, MONTHLY
from .walkforward import is_vs_oos, walk_forward

CRISES_DAILY = [
    ("Krach 1987", "1987-08-25", "1987-12-04"),
    ("Bessa 1990", "1990-07-16", "1990-10-16"),
    ("Bańka dot-com 2000–02", "2000-03-10", "2002-10-09"),
    ("Kryzys finansowy 2007–09", "2007-10-09", "2009-03-09"),
    ("COVID 2020", "2020-02-19", "2020-03-23"),
    ("Bessa 2022", "2021-11-19", "2022-12-28"),
]
CRISES_MONTHLY = [
    ("Bessa 1973–74", "1973-01-31", "1974-09-30"),
    ("Krach 1987", "1987-08-31", "1987-11-30"),
    ("Bańka dot-com", "2000-08-31", "2002-09-30"),
    ("Kryzys finansowy", "2007-10-31", "2009-02-28"),
    ("COVID 2020", "2020-01-31", "2020-03-31"),
    ("Bessa 2022", "2021-12-31", "2022-09-30"),
]
NAMES_PL = {"buy_hold": "Buy & Hold", "trend_following": "Trend Following", "momentum": "Momentum",
            "mean_reversion": "Mean Reversion", "blend": "Strategia mieszana", "value_cape": "Value (CAPE)",
            "growth_earnings": "Growth (dynamika zysków)"}


def _f(x, pct=True, d=1):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{x * 100:.{d}f}%" if pct else f"{x:.2f}"


def _table(rows: list[dict]) -> str:
    h = "| Strategia | CAGR | Stopa zwrotu (łączna) | Maks. obsunięcie | Sharpe | Sortino | Profit Factor | Skuteczność | Transakcje | Ekspozycja | Koszty/rok |\n|---|---|---|---|---|---|---|---|---|---|---|\n"
    for m in rows:
        h += (f"| {m['strategy']} | {_f(m['cagr'])} | {_f(m['total_return'], d=0)} | {_f(m['max_drawdown'])} | "
              f"{_f(m['sharpe'], False)} | {_f(m['sortino'], False)} | {_f(m['profit_factor'], False)} | "
              f"{_f(m['win_rate'], d=0)} | {m['trades']} | {_f(m['exposure'], d=0)} | {_f(m['cost_drag_per_year'], d=2)} |\n")
    return h


def _crisis_table(results, crises) -> str:
    h = "| Strategia | " + " | ".join(c[0] for c in crises) + " |\n|---|" + "---|" * len(crises) + "\n"
    for r in results:
        cells = []
        for _, a, b in crises:
            ret, dd = period_return(r, a, b), period_drawdown(r, a, b)
            cells.append("—" if ret is None else f"{_f(ret)} (DD {_f(dd)})")
        h += f"| {r.name} | " + " | ".join(cells) + " |\n"
    return h


def _nan_to_none(o):
    """JSON nie dopuszcza NaN/Inf — zamieniamy na null (panel pokazuje „—”)."""
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    if isinstance(o, dict):
        return {k: _nan_to_none(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_nan_to_none(v) for v in o]
    return o


def _equity_json(r, step: int) -> list:
    e = r.equity.iloc[::step]
    return [[str(i.date()), round(float(v), 4)] for i, v in e.items()]


def run_daily(costs: CostModel):
    px = fred_series("NASDAQCOM")
    rf = fred_series("DTB3") / 100
    out, logs, results = [], {}, []
    for key, (fn, grid) in DAILY.items():
        extra = {"rf": rf} if key in ("momentum", "blend") else {}
        res, log = walk_forward(NAMES_PL[key], fn, grid, px, rf, costs, 252, train_years=10, test_years=3,
                                extra=extra)
        results.append(res)
        m = metrics(res)
        m.update(is_vs_oos(log))
        out.append(m)
        logs[key] = log
    return px, rf, results, out, logs


def run_monthly(costs: CostModel):
    sh = shiller_monthly()
    sh = sh[sh.index >= "1881-01-01"]
    px = sh["price"]
    income = (sh["dividend"].ffill() / sh["price"]) / 12  # dywidenda roczna → miesięczny dochód
    rf_d = fred_series("DTB3") / 100
    rf = rf_d.resample("ME").last()
    extra = {"cape": sh["cape"], "earnings": sh["earnings"].ffill(), "cpi": sh["cpi"]}
    out, logs, results = [], {}, []
    for key, (fn, grid) in MONTHLY.items():
        ex = {k: v for k, v in extra.items() if key in ("value_cape", "growth_earnings", "blend")}
        res, log = walk_forward(NAMES_PL[key], fn, grid, px, rf, costs, 12, train_years=20, test_years=5,
                                extra=ex, income=income, start="1940-01-01")
        results.append(res)
        m = metrics(res)
        m.update(is_vs_oos(log))
        out.append(m)
        logs[key] = log
    return sh, results, out, logs


def pln_view(results, start="2002-01-02"):
    fx = nbp_series("USD", dt.date(2002, 1, 2), dt.date.today())
    rows = []
    for r in results:
        eq = r.equity[r.equity.index >= start]
        if eq.empty:
            continue
        f = fx.reindex(eq.index).ffill().bfill()
        usd = eq / eq.iloc[0]
        pln = usd * f / f.iloc[0]
        yrs = (eq.index[-1] - eq.index[0]).days / 365.25
        rows.append({"strategy": r.name, "cagr_usd": float(usd.iloc[-1] ** (1 / yrs) - 1),
                     "cagr_pln": float(pln.iloc[-1] ** (1 / yrs) - 1),
                     "maxdd_pln": float((pln / pln.cummax() - 1).min())})
    return rows, float(fx.iloc[0]), float(fx.iloc[-1])


def main() -> None:
    base = CostModel()
    stress = CostModel(commission_pct=0.0015, half_spread_pct=0.0005, slippage_pct=0.0015, fx_pct=0.0025)
    px, rf, d_res, d_tab, d_logs = run_daily(base)
    _, _, _, d_tab_stress, _ = run_daily(stress)
    sh, m_res, m_tab, m_logs = run_monthly(base)
    pln_rows, fx0, fx1 = pln_view(d_res)

    # Kontrola przeuczenia: parametry optymalne na całej próbie (IS) vs walk-forward (OOS)
    is_rows = []
    for key in ("trend_following", "momentum", "mean_reversion"):
        fn, grid = DAILY[key]
        from .strategies import grid as g

        best = None
        for p in g(grid):
            extra = {"rf": rf} if key == "momentum" else {}
            m = metrics(run(key, px, fn(px, **extra, **p), rf, base, 252))
            if best is None or m["sharpe"] > best[1]["sharpe"]:
                best = (p, m)
        oos = next(x for x in d_tab if x["strategy"].startswith(NAMES_PL[key]))
        is_rows.append({"strategy": NAMES_PL[key], "best_params_full_sample": best[0],
                        "is_sharpe": best[1]["sharpe"], "is_cagr": best[1]["cagr"],
                        "oos_sharpe": oos["sharpe"], "oos_cagr": oos["cagr"]})

    var = ROOT / "var"
    var.mkdir(exist_ok=True)
    json.dump(_nan_to_none({
        "generated": dt.datetime.now(dt.UTC).isoformat(),
        "daily": {"table": d_tab, "stress": d_tab_stress, "equity": {r.name: _equity_json(r, 21) for r in d_res}},
        "monthly": {"table": m_tab, "equity": {r.name: _equity_json(r, 1) for r in m_res}},
        "pln": pln_rows, "overfit": is_rows, "walk_forward_logs": {"daily": d_logs, "monthly": m_logs},
    }), (var / "backtest.json").open("w"), default=str, ensure_ascii=False, indent=1, allow_nan=False)

    d0, d1 = d_res[0].equity.index[0].date(), d_res[0].equity.index[-1].date()
    m0, m1 = m_res[0].equity.index[0].date(), m_res[0].equity.index[-1].date()
    md = f"""# 06. Raport z testów historycznych (backtest)

> Wygenerowano automatycznie: {dt.date.today().isoformat()} (`python -m trading.backtest.report`).
> Wszystkie wyniki to **wyłącznie okresy out-of-sample z walk-forward** — parametry wybierane na
> oknie treningowym wg Sharpe (nie wg stopy zwrotu), testowane na kolejnym, nieznanym oknie.
> Wyniki historyczne nie gwarantują przyszłych.

## 1. Metodologia

| Element | Rozwiązanie |
|---|---|
| Dane dzienne | NASDAQ Composite (FRED `NASDAQCOM`), {d0} – {d1} (OOS) |
| Dane miesięczne | S&P 500 z dywidendami, CAPE, zyski, CPI (R. Shiller, Yale), {m0} – {m1} (OOS) |
| Stopa wolna od ryzyka | T-bill 3M (FRED `DTB3`, od 1954; dla 1940–1953 przyjęto wartość z 1954 r. ≈1,3% — przybliżenie, realnie stopy były niższe 0,4–1,5%) |
| Kurs USD/PLN | NBP tabela A (od 2002) |
| Look-ahead bias | sygnał z danych ≤ t, pozycja od okresu t+1; CAPE/percentyle liczone *expanding*; zyski Shillera z 3-mies. opóźnieniem publikacji |
| Survivorship bias | testy na indeksach (nie na dzisiejszym składzie spółek) — brak efektu „wybranych zwycięzców” |
| Przeuczenie | małe siatki parametrów, wybór po Sharpe, walk-forward (dzienne: 10 lat trening / 3 lata test; miesięczne: 20 / 5), porównanie IS vs OOS |
| Koszty (bazowe) | prowizja 0,05% + ½ spreadu 0,02% + poślizg 0,05% na stronę (≈ IBKR, płynny ETF) |
| Koszty (stres) | prowizja 0,15% + ½ spreadu 0,05% + poślizg 0,15% + FX 0,25% na transakcję |
| Ograniczenia | brak dźwigni i krótkiej sprzedaży (waga 0–1) — zgodnie z zasadami systemu |

**Zastrzeżenia (ważne):**
- Dla strategii z wagą ciągłą (Value, Growth z „podłogą”, mieszana) kolumna „Transakcje” to liczba rebalansów > 5 pp; Profit Factor i skuteczność nie mają sensu („—”).
- `NASDAQCOM` to indeks **cenowy** (bez dywidend ~0,7–1%/rok) — zaniża B&H i ekspozycję strategii w podobnym stopniu.
- Indeks nie był bezpośrednio inwestowalny przed ETF-ami (QQQ od 1999; UCITS CNDX od 2010).
- Strategie Value i Growth testowane są na poziomie **rynku** (wycena CAPE, dynamika zysków S&P 500),
  nie na pojedynczych spółkach — rzetelny test selekcji spółek wymaga bazy fundamentów
  *point-in-time* z uwzględnieniem spółek wycofanych (np. Sharadar/Compustat — usługa płatna, do Twojej decyzji).
- Podatek Belki (19%) nie jest odliczany; strategie aktywne realizują zyski częściej niż B&H (gorzej dla nich po podatku).
- Dane Shillera w pobranym pliku kończą się {m1}.

## 2. Wyniki — dane dzienne (NASDAQ Composite, walk-forward OOS, koszty bazowe)

{_table(d_tab)}
### Wrażliwość na koszty (scenariusz stresowy)

{_table(d_tab_stress)}
## 3. Wyniki — dane miesięczne (S&P 500 z dywidendami, walk-forward OOS)

{_table(m_tab)}
## 4. Zachowanie w kryzysach (stopa zwrotu w okresie i maks. obsunięcie)

### Dzienne (NASDAQ)
{_crisis_table(d_res, CRISES_DAILY)}
### Miesięczne (S&P 500)
{_crisis_table(m_res, CRISES_MONTHLY)}
## 5. Wynik w PLN (inwestor z Polski, od 2002, kurs NBP {fx0:.4f} → {fx1:.4f})

| Strategia | CAGR w USD | CAGR w PLN | Maks. obsunięcie w PLN |
|---|---|---|---|
""" + "".join(f"| {r['strategy']} | {_f(r['cagr_usd'])} | {_f(r['cagr_pln'])} | {_f(r['maxdd_pln'])} |\n" for r in pln_rows) + """
## 6. Kontrola przeuczenia: najlepsze parametry na całej próbie (IS) vs walk-forward (OOS)

| Strategia | Najlepsze parametry (cała próba) | Sharpe IS | CAGR IS | Sharpe OOS | CAGR OOS |
|---|---|---|---|---|---|
""" + "".join(f"| {r['strategy']} | `{r['best_params_full_sample']}` | {_f(r['is_sharpe'], False)} | {_f(r['is_cagr'])} | {_f(r['oos_sharpe'], False)} | {_f(r['oos_cagr'])} |\n" for r in is_rows) + """
Stabilność parametrów w kolejnych oknach walk-forward (udział okien z najczęstszym zestawem):

| Strategia (dzienne) | Sharpe trening (śr.) | Sharpe test (śr.) | Stabilność parametrów | Najczęstsze parametry |
|---|---|---|---|---|
""" + "".join(f"| {m['strategy']} | {_f(m.get('mean_train_sharpe'), False)} | {_f(m.get('mean_test_sharpe'), False)} | {_f(m.get('param_stability'), d=0)} | `{m.get('most_common_params')}` |\n" for m in d_tab) + """
## 7. Wnioski

Wnioski opisowe — patrz sekcja „Interpretacja” w docs/06a-interpretacja-backtestow.md
(przygotowana na podstawie powyższych liczb, z rekomendacją strategii do paper tradingu).
"""
    try:
        (ROOT / "docs" / "06-backtest-raport.md").write_text(md, encoding="utf-8")
    except OSError:  # w kontenerze (system plików tylko do odczytu) raport trafia do var/
        (var / "06-backtest-raport.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
