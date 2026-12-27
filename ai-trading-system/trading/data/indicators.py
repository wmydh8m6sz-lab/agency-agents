"""Wskaźniki techniczne liczone deterministycznie (agent tylko je interpretuje)."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")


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


def last_bar_partial(df: pd.DataFrame, now_utc: dt.datetime) -> bool:
    """Czy ostatnia świeca dzienna to trwająca sesja (dzisiaj w NY, przed 16:00)?"""
    ny = now_utc.astimezone(NY)
    return len(df) > 0 and df.index[-1].date() == ny.date() and ny.time() < dt.time(16, 0)


def summarize(df: pd.DataFrame, partial_last: bool = False) -> dict:
    """Zwarte podsumowanie wskaźników na ostatni dzień (wejście dla Technical Analyst).

    partial_last: ostatnia świeca to trwająca sesja — jej wolumen jest niepełny, więc
    relację wolumenu liczymy dla ostatniej ZAMKNIĘTEJ sesji (inaczej rano zawsze wychodzi „niski wolumen”)."""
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
    if "volume" in df.columns and len(df) > 22:
        v = df["volume"].iloc[:-1] if partial_last else df["volume"]
        out["volume_vs_avg20"] = r(v.iloc[-1] / v.tail(21).head(20).mean())
        if partial_last:
            out["volume_note"] = ("volume_vs_avg20 dotyczy ostatniej zamkniętej sesji; bieżąca sesja trwa, "
                                  "jej wolumen jest niepełny i nieporównywalny ze średnią dzienną")
    return out


# Typowa zmienność roczna akcji, do której skalujemy aktywa spokojniejsze (obligacje, złoto):
# ruch 2% funduszu obligacji znaczy tyle, co ~8% ruch akcji, więc bez skali nigdy nie przeszłyby sita.
EQUITY_VOL = 0.30
MAX_VOL_SCALE = 4.0


def vol_scale(ind: dict) -> float:
    v = ind.get("vol60_ann") or ind.get("vol20_ann")
    return 1.0 if not v else float(min(MAX_VOL_SCALE, max(1.0, EQUITY_VOL / v)))


def quant_score(ind: dict, scale: float = 1.0) -> float:
    """Prosty, przejrzysty wynik ilościowy −1…+1 (pre-screening i tryb bez LLM).

    scale > 1 dla aktywów o niskiej zmienności (obligacje, złoto): odległości od średnich i momentum
    mnożone przez scale, żeby trend tej samej „siły” (w jednostkach zmienności) dawał podobny wynik."""
    s, n = 0.0, 0
    for k, w in (("px_vs_sma200", 4.0), ("px_vs_sma50", 6.0)):
        if ind.get(k) is not None:
            s += float(np.tanh(ind[k] * w * scale))
            n += 1
    if ind.get("mom_12_1") is not None:
        s += float(np.tanh(ind["mom_12_1"] * 3 * scale))
        n += 1
    if ind.get("rsi14") is not None:
        r = ind["rsi14"]
        s += -0.5 if r > 75 else (0.3 if r < 30 else 0.0)
        n += 1
    if ind.get("macd_hist") is not None and ind.get("price"):
        s += float(np.tanh(ind["macd_hist"] / ind["price"] * 200 * scale)) * 0.5
        n += 1
    return round(s / n, 4) if n else 0.0
