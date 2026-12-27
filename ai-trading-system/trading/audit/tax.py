"""Zestawienie do PIT-38 (zyski kapitałowe w Polsce) z transakcji u brokera.

Zasady (art. 11a i 30b ustawy o PIT):
- każda kwota w walucie przeliczona po średnim kursie NBP (tabela A) z OSTATNIEGO dnia roboczego
  PRZED dniem transakcji (D-1),
- koszt sprzedanych akcji metodą FIFO, w złotych po kursach z dni zakupów (każda partia osobno),
- przychód = wartość sprzedaży; koszty = koszt zakupu sprzedanych akcji + prowizje (zakupu i sprzedaży),
- podatek 19% od dochodu (podstawa i podatek zaokrąglane do pełnych złotych).
Dywidendy: osobne zestawienie (część G PIT-38) — 19% od dywidendy brutto minus podatek pobrany w USA,
odliczany najwyżej do stawki z umowy PL–USA (15% przy złożonym W-8BEN). Zestawienie jest pomocą — sprawdź je
z dokumentami od brokera (np. raport roczny) przed złożeniem zeznania.
"""

from __future__ import annotations

import datetime as dt
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TAX_RATE = Decimal("0.19")


@dataclass(frozen=True)
class Fill:
    ts: dt.datetime          # czas wykonania (UTC)
    symbol: str
    side: str                # BUY | SELL
    qty: Decimal
    price: Decimal
    fee: Decimal = Decimal(0)
    currency: str = "USD"


def _pln(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def pit38(fills: list[Fill], year: int, rate_before: Callable[[str, dt.date], tuple[Decimal, dt.date]]) -> dict:
    """rate_before(waluta, data_transakcji) -> (kurs, data_tabeli) — kurs NBP z dnia roboczego przed transakcją."""
    lots: dict[str, deque] = {}
    rows, warnings = [], []
    for f in sorted(fills, key=lambda x: x.ts):
        d = f.ts.astimezone(NY).date()
        rate, rdate = (Decimal(1), d) if f.currency == "PLN" else rate_before(f.currency, d)
        if f.side == "BUY":
            cost = (f.qty * f.price + f.fee) * rate
            lots.setdefault(f.symbol, deque()).append([f.qty, cost / f.qty])
            continue
        q, cost = f.qty, Decimal(0)
        book = lots.setdefault(f.symbol, deque())
        while q > 0 and book:
            take = min(q, book[0][0])
            cost += take * book[0][1]
            book[0][0] -= take
            q -= take
            if book[0][0] == 0:
                book.popleft()
        if q > 0:
            warnings.append(f"{d} {f.symbol}: sprzedaż {q} szt. bez zakupu w danych — koszt nieznany (0)")
        if d.year != year:
            continue
        income = f.qty * f.price * rate
        costs = cost + f.fee * rate
        rows.append({"date": d.isoformat(), "symbol": f.symbol, "qty": str(f.qty), "price": str(f.price),
                     "currency": f.currency, "nbp_rate": str(rate), "nbp_table_date": rdate.isoformat(),
                     "income_pln": str(_pln(income)), "costs_pln": str(_pln(costs)), "gain_pln": str(_pln(income - costs))})
    inc = sum((Decimal(r["income_pln"]) for r in rows), Decimal(0))
    cst = sum((Decimal(r["costs_pln"]) for r in rows), Decimal(0))
    base = max(inc - cst, Decimal(0)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return {"year": year, "sales": rows, "income_pln": str(inc), "costs_pln": str(cst), "gain_pln": str(inc - cst),
            "tax_base_pln": str(base), "tax_19pct_pln": str((base * TAX_RATE).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
            "loss_pln": str(max(cst - inc, Decimal(0))), "warnings": warnings,
            "note": "Kursy NBP z dnia roboczego przed transakcją, FIFO. Bez dywidend. Sprawdź z raportem brokera."}


@dataclass(frozen=True)
class Dividend:
    date: dt.date
    symbol: str
    gross: Decimal           # dywidenda brutto (dodatnia)
    withheld: Decimal = Decimal(0)  # podatek pobrany za granicą (dodatni)
    currency: str = "USD"


TREATY_WHT = {"USD": Decimal("0.15")}


def dividends_pl(divs: list[Dividend], year: int,
                 rate_before: Callable[[str, dt.date], tuple[Decimal, dt.date]]) -> dict:
    rows = []
    for d in sorted(divs, key=lambda x: x.date):
        if d.date.year != year:
            continue
        rate, rdate = (Decimal(1), d.date) if d.currency == "PLN" else rate_before(d.currency, d.date)
        gross, wht = d.gross * rate, d.withheld * rate
        credit = min(wht, gross * TREATY_WHT.get(d.currency, TAX_RATE))
        rows.append({"date": d.date.isoformat(), "symbol": d.symbol, "currency": d.currency, "nbp_rate": str(rate),
                     "nbp_table_date": rdate.isoformat(), "gross_pln": str(_pln(gross)), "withheld_pln": str(_pln(wht)),
                     "credit_pln": str(_pln(credit))})
    g = sum((Decimal(r["gross_pln"]) for r in rows), Decimal(0))
    c = sum((Decimal(r["credit_pln"]) for r in rows), Decimal(0))
    w = sum((Decimal(r["withheld_pln"]) for r in rows), Decimal(0))
    due = max(Decimal(0), (g * TAX_RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) - c)
    return {"dividends": rows, "gross_pln": str(g), "withheld_pln": str(w), "credit_pln": str(c),
            "tax_due_pln": str(due.quantize(Decimal(1), rounding=ROUND_HALF_UP)),
            "note": ("Podatek do dopłaty w Polsce = 19% dywidendy brutto minus podatek z USA (odliczenie maks. 15% "
                     "przy W-8BEN). Gdy w USA pobrano więcej (np. 30% bez W-8BEN), nadwyżki nie odliczysz w PIT.")}


def nbp_rate_lookup(start: dt.date, end: dt.date):
    """Zwraca funkcję rate_before na podstawie szeregów NBP (pobieranych raz na walutę)."""
    from ..data.public import nbp_series

    cache: dict[str, object] = {}

    def rate_before(cur: str, d: dt.date) -> tuple[Decimal, dt.date]:
        if cur not in cache:
            cache[cur] = nbp_series(cur, start - dt.timedelta(days=15), end)
        s = cache[cur]
        prev = s[s.index < str(d)]
        if prev.empty:
            raise ValueError(f"Brak kursu NBP {cur} przed {d}")
        return Decimal(str(prev.iloc[-1])), prev.index[-1].date()

    return rate_before


def to_csv(rep: dict) -> str:
    cols = ["date", "symbol", "qty", "price", "currency", "nbp_rate", "nbp_table_date", "income_pln", "costs_pln", "gain_pln"]
    lines = [";".join(cols)] + [";".join(r[c] for c in cols) for r in rep["sales"]]
    lines += ["", f"RAZEM przychód;{rep['income_pln']}", f"RAZEM koszty;{rep['costs_pln']}",
              f"Dochód (strata);{rep['gain_pln']}", f"Podatek 19% (szacunek);{rep['tax_19pct_pln']}"]
    div = rep.get("dividends")
    if div:
        dc = ["date", "symbol", "currency", "nbp_rate", "nbp_table_date", "gross_pln", "withheld_pln", "credit_pln"]
        lines += ["", "DYWIDENDY", ";".join(dc)] + [";".join(r[c] for c in dc) for r in div["dividends"]]
        lines += [f"RAZEM dywidendy brutto;{div['gross_pln']}", f"Podatek pobrany w USA;{div['withheld_pln']}",
                  f"Do dopłaty w Polsce (szacunek);{div['tax_due_pln']}"]
    return "\n".join(lines) + "\n"
