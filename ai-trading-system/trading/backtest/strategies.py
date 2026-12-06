"""Strategie testowe. Każda zwraca docelową wagę 0..1 w dniu t na podstawie danych ≤ t.

Dane dzienne (indeks NASDAQ): trend following, momentum, mean reversion.
Dane miesięczne (S&P 500, Shiller): value (CAPE), growth (dynamika zysków), trend, momentum.
"""

from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd

from ..data.indicators import rsi


# ---------- dzienne ---------------------------------------------------------
def buy_hold(px: pd.Series, **_) -> pd.Series:
    return pd.Series(1.0, index=px.index)


def trend_sma(px: pd.Series, n: int = 200, band: float = 0.0, **_) -> pd.Series:
    ma = px.rolling(n, min_periods=n).mean()
    w = pd.Series(np.nan, index=px.index)
    w[px > ma * (1 + band)] = 1.0
    w[px < ma * (1 - band)] = 0.0
    return w.ffill().fillna(0.0)  # histereza w paśmie


def tsmom(px: pd.Series, lookback: int = 252, skip: int = 21, rf: pd.Series | None = None, **_) -> pd.Series:
    r = px.shift(skip) / px.shift(lookback) - 1
    hurdle = 0.0 if rf is None else rf.reindex(px.index).ffill().fillna(0) * (lookback - skip) / 252
    return (r > hurdle).astype(float).where(r.notna(), 0.0)


def mean_reversion(px: pd.Series, entry: float = 10, exit_sma: int = 5, filter_sma: int = 200, **_) -> pd.Series:
    """RSI(2) < entry przy cenie > SMA200 → kupno; wyjście gdy cena > SMA(exit_sma)."""
    r2 = rsi(px, 2)
    ma_f = px.rolling(filter_sma, min_periods=filter_sma).mean()
    ma_x = px.rolling(exit_sma, min_periods=exit_sma).mean()
    w = np.zeros(len(px))
    pos = 0.0
    for i in range(len(px)):
        if pos == 0 and r2.iloc[i] < entry and px.iloc[i] > ma_f.iloc[i]:
            pos = 1.0
        elif pos == 1 and (px.iloc[i] > ma_x.iloc[i] or px.iloc[i] < ma_f.iloc[i] * 0.95):
            pos = 0.0
        w[i] = pos
    return pd.Series(w, index=px.index)


def blend_daily(px: pd.Series, rf: pd.Series | None = None, **_) -> pd.Series:
    return (trend_sma(px, 200, 0.01) + tsmom(px, 252, 21, rf) + mean_reversion(px)).clip(0, 3) / 3


# ---------- miesięczne (Shiller) ------------------------------------------------
def value_cape(px: pd.Series, cape: pd.Series | None = None, floor: float = 0.3, mult: float = 2.0,
               min_hist: int = 240, **_) -> pd.Series:
    """Waga malejąca z percentylem CAPE liczonym na historii DOSTĘPNEJ w dniu t (expanding)."""
    c = cape.reindex(px.index)
    pct = c.expanding(min_periods=min_hist).rank(pct=True)
    w = ((1 - pct) * mult).clip(floor, 1.0)
    return w.fillna(1.0)


def growth_earnings(px: pd.Series, earnings: pd.Series | None = None, cpi: pd.Series | None = None,
                    thr: float = 0.0, floor: float = 0.3, lag: int = 3, **_) -> pd.Series:
    """Realna dynamika zysków r/r (z opóźnieniem publikacji `lag` mies.) > próg → pełna ekspozycja."""
    real = (earnings / cpi).reindex(px.index)
    g = (real / real.shift(12) - 1).shift(lag)
    return pd.Series(np.where(g > thr, 1.0, floor), index=px.index).where(g.notna(), 1.0)


def trend_monthly(px: pd.Series, n: int = 10, **_) -> pd.Series:
    return (px > px.rolling(n, min_periods=n).mean()).astype(float)


def tsmom_monthly(px: pd.Series, lookback: int = 12, skip: int = 1, **_) -> pd.Series:
    r = px.shift(skip) / px.shift(lookback) - 1
    return (r > 0).astype(float).where(r.notna(), 1.0)


def blend_monthly(px: pd.Series, cape=None, earnings=None, cpi=None, **_) -> pd.Series:
    return (value_cape(px, cape) + trend_monthly(px) + tsmom_monthly(px) + growth_earnings(px, earnings, cpi)) / 4


DAILY = {
    "buy_hold": (buy_hold, {}),
    "trend_following": (trend_sma, {"n": [100, 150, 200, 250], "band": [0.0, 0.01, 0.02]}),
    "momentum": (tsmom, {"lookback": [126, 189, 252], "skip": [0, 21]}),
    "mean_reversion": (mean_reversion, {"entry": [5, 10, 15], "exit_sma": [5, 10]}),
    "blend": (blend_daily, {}),
}
MONTHLY = {
    "buy_hold": (buy_hold, {}),
    "value_cape": (value_cape, {"floor": [0.0, 0.3, 0.5], "mult": [1.5, 2.0, 3.0]}),
    "growth_earnings": (growth_earnings, {"thr": [-0.05, 0.0, 0.05], "floor": [0.0, 0.3]}),
    "trend_following": (trend_monthly, {"n": [8, 10, 12]}),
    "momentum": (tsmom_monthly, {"lookback": [6, 9, 12]}),
    "blend": (blend_monthly, {}),
}


def grid(params: dict) -> list[dict]:
    if not params:
        return [{}]
    keys = list(params)
    return [dict(zip(keys, v, strict=True)) for v in product(*(params[k] for k in keys))]
