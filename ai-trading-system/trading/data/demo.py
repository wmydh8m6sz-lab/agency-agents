"""DANE DEMONSTRACYJNE (syntetyczne) — wyłącznie do podglądu panelu bez kluczy API.

Deterministyczne błądzenie losowe na symbol. Niedozwolone w ATS_ENV=prod (config.py).
Panel wyświetla wyraźny baner „DANE DEMONSTRACYJNE”.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import numpy as np
import pandas as pd

from ..domain import Quote

BASE = {"AAPL": 230, "MSFT": 480, "NVDA": 170, "GOOGL": 260, "AMZN": 220, "JPM": 300, "JNJ": 190, "XOM": 115,
        "PG": 150, "V": 340, "CSPX": 690, "CNDX": 1300, "SPY": 680, "QQQ": 610}
DRIFT = {"NVDA": 0.0016, "MSFT": 0.0011, "GOOGL": 0.0012, "AAPL": 0.0009, "XOM": -0.0006, "JNJ": 0.0002}


def _series(symbol: str, end: dt.date, n: int = 420) -> pd.DataFrame:
    rng = np.random.default_rng(sum(map(ord, symbol)) * 7919)
    idx = pd.bdate_range(end=pd.Timestamp(end), periods=n)
    r = DRIFT.get(symbol, 0.0004) + rng.normal(0, 0.014, n)
    c = np.exp(np.cumsum(r))
    c = c / c[-1] * BASE.get(symbol, 100)
    hl = np.abs(rng.normal(0, 0.008, n))
    return pd.DataFrame({"open": c * (1 - hl / 3), "high": c * (1 + hl), "low": c * (1 - hl), "close": c,
                         "volume": rng.integers(8e6, 4e7, n).astype(float)}, index=idx)


class DemoHistory:
    def get_daily_bars(self, symbol, start, end=None):
        df = _series(symbol, end or dt.date.today())
        return df[df.index >= pd.Timestamp(start)]


class DemoQuotes:
    def get_quote(self, symbol: str) -> Quote | None:
        if symbol not in BASE:
            return None
        df = _series(symbol, dt.date.today())
        minute = dt.datetime.now(dt.UTC).minute
        px = Decimal(str(round(float(df["close"].iloc[-1]) * (1 + 0.001 * np.sin(minute / 9)), 2)))
        sp = px * Decimal("0.0002")
        return Quote(symbol, px, dt.datetime.now(dt.UTC), "USD", bid=px - sp, ask=px + sp,
                     avg_daily_volume=Decimal(str(float(df["volume"].tail(20).mean()))))
