"""Twarde reguły przed zakupem — liczone przez kod, AI nie może ich obejść.

Każda reguła zwraca powód blokady (str) albo None. Wywoływane po decyzji CIO, tylko dla KUP.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..db import get_state, set_state

REBUY_COOLDOWN_DAYS = 14      # po zamknięciu pozycji (stop, cel, sprzedaż) — bez odkupu przez ~10 sesji
MAX_CORRELATION = 0.85        # z dowolną posiadaną pozycją (dzienne zwroty, ~6 mies.)
CORR_WINDOW = 120
EXITS_KEY = "position_exits"  # {symbol: data zamknięcia} — zapisuje monitor


def record_exits(s, held_now: set[str], today: dt.date) -> list[str]:
    """Porównuje posiadane pozycje z poprzednim przebiegiem; zwraca symbole, które zniknęły."""
    prev = set(get_state(s, "held_symbols").get("symbols", []))
    gone = sorted(prev - held_now)
    if gone:
        exits = get_state(s, EXITS_KEY)
        exits.update({sym: today.isoformat() for sym in gone})
        set_state(s, EXITS_KEY, exits)
    set_state(s, "held_symbols", {"symbols": sorted(held_now)})
    return gone


def cooldown(s, symbol: str, today: dt.date) -> str | None:
    d = get_state(s, EXITS_KEY).get(symbol)
    if d and (today - dt.date.fromisoformat(d)).days < REBUY_COOLDOWN_DAYS:
        return (f"pozycja zamknięta {d} — bez ponownego zakupu przez {REBUY_COOLDOWN_DAYS} dni "
                "(ochrona przed „odbijaniem się” od stop-lossa)")
    return None


def correlations(bars: pd.DataFrame, others: dict[str, pd.DataFrame]) -> dict[str, float]:
    r = bars["close"].pct_change().tail(CORR_WINDOW)
    out = {}
    for sym, b in others.items():
        o = b["close"].pct_change().tail(CORR_WINDOW)
        j = pd.concat([r, o], axis=1, join="inner").dropna()
        if len(j) >= 60:
            out[sym] = round(float(j.iloc[:, 0].corr(j.iloc[:, 1])), 2)
    return out


def correlation_block(corr: dict[str, float]) -> str | None:
    hi = {k: v for k, v in corr.items() if v > MAX_CORRELATION}
    if hi:
        return (f"zbyt silna korelacja z posiadanymi: {', '.join(f'{k} {v:.2f}' for k, v in hi.items())} "
                f"(limit {MAX_CORRELATION}) — to byłoby podwojenie tego samego ryzyka")
    return None


def risk_off(macro_raw: dict | None) -> str | None:
    """Rynek w trendzie spadkowym i w stresie → nowe pozycje akcyjne o połowę mniejsze."""
    m = macro_raw or {}
    val = lambda k: (m.get(k) or {}).get("value")  # noqa: E731
    below = (val("nasdaq_vs_sma200") or 0) < 0
    stress = (val("vix") or 0) > 30 or (val("high_yield_spread_3m_change") or 0) > 1.0
    if below and stress:
        return "rynek poniżej średniej 200 dni i w stresie (VIX > 30 lub szybki wzrost spreadów kredytowych)"
    return None


def fomc_day(today: dt.date, days: list[dt.date] | None = None) -> str | None:
    """W dniu decyzji Fed o stopach (14:00 NY) — bez nowych zakupów: ruchy po ogłoszeniu bywają gwałtowne."""
    if days is None:
        from ..data.public import fomc_decision_days

        days = fomc_decision_days()
    if today in days:
        return "dziś decyzja Fed o stopach procentowych (14:00 czasu NY) — bez nowych zakupów w tym dniu"
    return None
