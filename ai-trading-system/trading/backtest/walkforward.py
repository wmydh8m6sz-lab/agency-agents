"""Walk-forward: optymalizacja parametrów na oknie treningowym (kryterium: Sharpe,
NIE stopa zwrotu), test na kolejnym oknie, przesunięcie, sklejenie wyników OOS.

Ochrona przed przeuczeniem:
- mała siatka parametrów (3–12 kombinacji), parametry „podręcznikowe”,
- wybór po Sharpe na danych treningowych, wynik raportowany wyłącznie OOS,
- raport degradacji IS→OOS i stabilności wybranych parametrów.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import CostModel, Result, metrics, run
from .strategies import grid


def _sharpe(ret: pd.Series, rf: pd.Series, ppy: int) -> float:
    ex = ret - rf
    return float(ex.mean() / ret.std() * np.sqrt(ppy)) if ret.std() > 0 else -np.inf


def walk_forward(name: str, fn, param_grid: dict, px: pd.Series, rf_annual: pd.Series, costs: CostModel,
                 ppy: int, train_years: int, test_years: int, extra: dict | None = None,
                 income: pd.Series | None = None, start: str | None = None) -> tuple[Result, list[dict]]:
    extra = extra or {}
    combos = grid(param_grid)
    full = {}
    for p in combos:  # sygnały na całej serii (każdy używa tylko przeszłości) → potem cięcie okien
        w = fn(px, **extra, **p)
        full[str(p)] = (p, run(f"{name}{p}", px, w, rf_annual, costs, ppy, income))
    idx = px.index if start is None else px.index[px.index >= start]
    t0 = idx[0] + pd.DateOffset(years=train_years)
    oos_parts, log = [], []
    while t0 < idx[-1]:
        t1 = min(t0 + pd.DateOffset(years=test_years), idx[-1] + pd.Timedelta(days=1))
        tr_mask = (px.index >= t0 - pd.DateOffset(years=train_years)) & (px.index < t0)
        te_mask = (px.index >= t0) & (px.index < t1)
        best, best_s = None, -np.inf
        for key, (_p, res) in full.items():
            s_ = _sharpe(res.returns[tr_mask], res.rf[tr_mask], ppy)
            if s_ > best_s:
                best, best_s = key, s_
        p, res = full[best]
        oos_parts.append(pd.DataFrame({"ret": res.returns[te_mask], "w": res.weights[te_mask],
                                       "cost": res.costs[te_mask], "rf": res.rf[te_mask]}))
        log.append({"train_end": str(t0.date()), "test_end": str((t1 - pd.Timedelta(days=1)).date()),
                    "params": p, "train_sharpe": round(best_s, 3),
                    "test_sharpe": round(_sharpe(res.returns[te_mask], res.rf[te_mask], ppy), 3)})
        t0 = t1
    oos = pd.concat(oos_parts)
    eq = (1 + oos["ret"]).cumprod()
    trades_src = px[oos.index]
    from .engine import _trades

    result = Result(f"{name} (walk-forward OOS)", eq, oos["ret"], oos["w"], oos["cost"], ppy, oos["rf"],
                    _trades(trades_src, oos["w"], costs))
    return result, log


def is_vs_oos(log: list[dict]) -> dict:
    tr = [x["train_sharpe"] for x in log if np.isfinite(x["train_sharpe"])]
    te = [x["test_sharpe"] for x in log if np.isfinite(x["test_sharpe"])]
    params = [str(x["params"]) for x in log]
    most = max(set(params), key=params.count) if params else ""
    return {"mean_train_sharpe": float(np.mean(tr)) if tr else None,
            "mean_test_sharpe": float(np.mean(te)) if te else None,
            "param_stability": params.count(most) / len(params) if params else None,
            "most_common_params": most}


__all__ = ["walk_forward", "is_vs_oos", "metrics"]
