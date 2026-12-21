"""Wskaźniki techniczne liczone deterministycznie (agent tylko je interpretuje)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100.0).where(dn.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    m = ema(close, fast) - ema(close, slow)
    sig = ema(m, signal)
    return pd.DataFrame({"macd": m, "signal": sig, "hist": m - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def summarize(df: pd.DataFrame) -> dict:
    """Zwarte podsumowanie wskaźników na ostatni dzień (wejście dla Technical Analyst)."""
    c = df["close"]
    last = float(c.iloc[-1])
    out: dict = {"price": round(last, 4), "as_of_bar": str(df.index[-1].date()), "bars": len(df)}

    def r(x, k=4):
        return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), k)

    for n in (20, 50, 200):
        v = sma(c, n).iloc[-1] if len(c) >= n else np.nan
        out[f"sma{n}"] = r(v)
        out[f"px_vs_sma{n}"] = r(last / v - 1) if v == v else None
    out["sma50_slope_20d"] = r(sma(c, 50).pct_change(20).iloc[-1]) if len(c) > 70 else None
    out["rsi14"] = r(rsi(c).iloc[-1], 2) if len(c) > 15 else None
    if len(c) > 35:
        m = macd(c).iloc[-1]
        out.update(macd=r(m["macd"]), macd_signal=r(m["signal"]), macd_hist=r(m["hist"]))
    if {"high", "low"}.issubset(df.columns) and len(df) > 15:
        a = atr(df).iloc[-1]
        out["atr14"] = r(a)
        out["atr14_pct"] = r(a / last)
    rets = c.pct_change()
    out["vol20_ann"] = r(rets.tail(20).std() * np.sqrt(252)) if len(c) > 21 else None
    out["vol60_ann"] = r(rets.tail(60).std() * np.sqrt(252)) if len(c) > 61 else None
    out["ret_1m"] = r(c.iloc[-1] / c.iloc[-22] - 1) if len(c) > 22 else None
    out["ret_3m"] = r(c.iloc[-1] / c.iloc[-64] - 1) if len(c) > 64 else None
    out["mom_12_1"] = r(c.iloc[-22] / c.iloc[-253] - 1) if len(c) > 253 else None
    w = c.tail(252)
    out["dist_52w_high"] = r(last / w.max() - 1)
    out["dist_52w_low"] = r(last / w.min() - 1)
    out["high_52w"] = r(w.max())
    out["low_52w"] = r(w.min())
    if "volume" in df.columns and len(df) > 21:
        out["volume_vs_avg20"] = r(df["volume"].iloc[-1] / df["volume"].tail(21).head(20).mean())
    return out


def quant_score(ind: dict) -> float:
    """Prosty, przejrzysty wynik ilościowy −1…+1 (pre-screening i tryb bez LLM)."""
    s, n = 0.0, 0
    for k, w in (("px_vs_sma200", 4.0), ("px_vs_sma50", 6.0)):
        if ind.get(k) is not None:
            s += float(np.tanh(ind[k] * w))
            n += 1
    if ind.get("mom_12_1") is not None:
        s += float(np.tanh(ind["mom_12_1"] * 3))
        n += 1
    if ind.get("rsi14") is not None:
        r = ind["rsi14"]
        s += -0.5 if r > 75 else (0.3 if r < 30 else 0.0)
        n += 1
    if ind.get("macd_hist") is not None and ind.get("price"):
        s += float(np.tanh(ind["macd_hist"] / ind["price"] * 200)) * 0.5
        n += 1
    return round(s / n, 4) if n else 0.0
