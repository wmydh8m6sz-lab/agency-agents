"""Silnik backtestu wektorowego z kosztami i bez look-ahead.

Konwencja czasowa (eliminacja look-ahead bias):
- strategia wylicza docelową wagę w_t wyłącznie z danych do dnia t (włącznie),
- waga ta obowiązuje dla zwrotu z okresu t → t+1 (przesunięcie o 1 okres),
- koszty naliczane od zmiany wagi |w_t − w_{t−1}| w momencie transakcji.
Gotówka (waga 1−w) zarabia stopę wolną od ryzyka (T-bill 3M), z tego samego dnia t.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CostModel:
    commission_pct: float = 0.0005   # prowizja na stronę (IBKR ~0,005 USD/akcję ≈ 0,001–0,05%)
    half_spread_pct: float = 0.0002  # połowa spreadu (płynny ETF na indeks)
    slippage_pct: float = 0.0005     # poślizg cenowy
    fx_pct: float = 0.0              # koszt przewalutowania per transakcja (0 przy rachunku USD)

    @property
    def per_unit_turnover(self) -> float:
        return self.commission_pct + self.half_spread_pct + self.slippage_pct + self.fx_pct


@dataclass
class Result:
    name: str
    equity: pd.Series
    returns: pd.Series
    weights: pd.Series
    costs: pd.Series
    periods_per_year: int
    rf: pd.Series
    trades: list[dict] = field(default_factory=list)


def run(name: str, price: pd.Series, target_weight: pd.Series, rf_annual: pd.Series, costs: CostModel,
        periods_per_year: int, income_yield: pd.Series | None = None) -> Result:
    """price: ceny (indeks), target_weight: 0..1 (bez dźwigni, bez shortu), rf_annual: stopa roczna w ułamku."""
    price = price.dropna()
    w = target_weight.reindex(price.index).ffill().fillna(0.0).clip(0.0, 1.0)  # twardo: brak dźwigni i shortu
    asset_ret = price.pct_change().fillna(0.0)
    if income_yield is not None:  # dywidendy (np. Shiller) — dochód za okres
        asset_ret = asset_ret + income_yield.reindex(price.index).ffill().fillna(0.0)
    rf = rf_annual.reindex(price.index).ffill().bfill().fillna(0.0)
    rf_period = (1 + rf) ** (1 / periods_per_year) - 1
    held = w.shift(1).fillna(0.0)  # waga ustalona na koniec t−1 działa w okresie t
    turnover = w.diff().abs().fillna(w.iloc[0])
    cost = turnover * costs.per_unit_turnover
    gross = held * asset_ret + (1 - held) * rf_period
    net = gross - cost
    eq = (1 + net).cumprod()
    trades = _trades(price, w, costs)
    return Result(name, eq, net, w, cost, periods_per_year, rf_period, trades)


def _trades(price: pd.Series, w: pd.Series, costs: CostModel) -> list[dict]:
    """Transakcje = okresy ciągłej ekspozycji > 0 (wejście → wyjście); zwrot netto po kosztach."""
    trades, entry, entry_px = [], None, None
    invested = w > 1e-9
    for t, inv in invested.items():
        if inv and entry is None:
            entry, entry_px = t, price.loc[t]
        elif not inv and entry is not None:
            r = price.loc[t] / entry_px - 1 - 2 * costs.per_unit_turnover
            trades.append({"entry": entry, "exit": t, "ret": float(r)})
            entry = None
    if entry is not None:
        r = price.iloc[-1] / entry_px - 1 - costs.per_unit_turnover
        trades.append({"entry": entry, "exit": price.index[-1], "ret": float(r), "open": True})
    return trades


def metrics(r: Result) -> dict:
    ret, eq, ppy = r.returns, r.equity, r.periods_per_year
    years = len(ret) / ppy
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan
    vol = ret.std() * np.sqrt(ppy)
    excess = ret - r.rf
    sharpe = excess.mean() / ret.std() * np.sqrt(ppy) if ret.std() > 0 else np.nan
    downside = excess[excess < 0]
    dd_dev = np.sqrt((downside ** 2).sum() / len(excess)) * np.sqrt(ppy) if len(excess) else np.nan
    sortino = excess.mean() * ppy / dd_dev if dd_dev and dd_dev > 0 else np.nan
    dd = eq / eq.cummax() - 1
    binary = bool(((r.weights < 1e-9) | (r.weights > 1 - 1e-9)).all())
    tr = [t["ret"] for t in r.trades] if binary else []
    wins = [x for x in tr if x > 0]
    losses = [x for x in tr if x <= 0]
    pf = (sum(wins) / -sum(losses)) if losses and sum(losses) < 0 else (np.inf if wins else np.nan)
    return {
        "strategy": r.name,
        "start": str(eq.index[0].date()), "end": str(eq.index[-1].date()),
        "total_return": float(eq.iloc[-1] - 1),
        "cagr": float(cagr), "volatility": float(vol), "sharpe": float(sharpe), "sortino": float(sortino),
        "max_drawdown": float(dd.min()),
        "calmar": float(cagr / -dd.min()) if dd.min() < 0 else np.nan,
        "trades": len(tr) if binary else int((r.weights.diff().abs() > 0.05).sum()),
        "trades_note": "" if binary else "strategia z wagą ciągłą: liczba rebalansów; Profit Factor/skuteczność nie dotyczą",
        "win_rate": float(len(wins) / len(tr)) if tr else np.nan,
        "profit_factor": float(pf) if pf == pf else np.nan,
        "exposure": float(r.weights.mean()),
        "turnover_per_year": float(r.weights.diff().abs().sum() / years) if years else np.nan,
        "cost_drag_per_year": float(r.costs.sum() / years) if years else np.nan,
    }


def period_return(r: Result, start: str, end: str) -> float | None:
    eq = r.equity
    seg = eq[(eq.index >= start) & (eq.index <= end)]
    if len(seg) < 2:
        return None
    prev = eq[eq.index < start]
    base = prev.iloc[-1] if len(prev) else seg.iloc[0]
    return float(seg.iloc[-1] / base - 1)


def period_drawdown(r: Result, start: str, end: str) -> float | None:
    seg = r.equity[(r.equity.index >= start) & (r.equity.index <= end)]
    if len(seg) < 2:
        return None
    return float((seg / seg.cummax() - 1).min())
