import numpy as np
import pandas as pd

from trading.backtest.engine import CostModel, metrics, run
from trading.backtest.strategies import trend_sma, value_cape
from trading.backtest.walkforward import walk_forward


def _px(n=3000, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2000-01-03", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n))), index=idx)


def test_no_lookahead_perfect_foresight_is_not_rewarded():
    """Waga ustalona w t działa od t+1: 'strategia' znająca dzisiejszy zwrot nie zarabia na nim."""
    px = _px()
    today_up = (px.pct_change() > 0).astype(float)  # informacja z dnia t
    r = run("cheat", px, today_up, pd.Series(0.0, index=px.index), CostModel(0, 0, 0), 252)
    future = (px.pct_change().shift(-1) > 0).astype(float)  # prawdziwy look-ahead (zakazany)
    r_bad = run("lookahead", px, future, pd.Series(0.0, index=px.index), CostModel(0, 0, 0), 252)
    assert metrics(r_bad)["cagr"] > 1.0          # gdyby silnik pozwalał na look-ahead, wynik byłby absurdalny
    assert abs(metrics(r)["cagr"]) < 0.5         # informacja z t nie daje zysku z ruchu w t


def test_weights_clipped_no_leverage_no_short():
    px = _px(500)
    w = pd.Series(np.linspace(-2, 3, 500), index=px.index)
    r = run("x", px, w, pd.Series(0.0, index=px.index), CostModel(), 252)
    assert r.weights.min() >= 0 and r.weights.max() <= 1


def test_costs_reduce_returns():
    px = _px()
    w = trend_sma(px, 50)
    rf = pd.Series(0.0, index=px.index)
    assert metrics(run("a", px, w, rf, CostModel(0, 0, 0), 252))["cagr"] > metrics(run("b", px, w, rf, CostModel(), 252))["cagr"]


def test_value_cape_uses_only_past():
    idx = pd.date_range("1900-01-31", periods=600, freq="ME")
    px = pd.Series(np.linspace(10, 100, 600), index=idx)
    cape = pd.Series(np.linspace(5, 40, 600), index=idx)
    w1 = value_cape(px, cape)
    cape2 = cape.copy()
    cape2.iloc[-50:] = 1.0  # zmiana przyszłości nie może zmienić wcześniejszych wag
    w2 = value_cape(px, cape2)
    pd.testing.assert_series_equal(w1.iloc[:-50], w2.iloc[:-50])


def test_walk_forward_runs_oos_only():
    px = _px(4000)
    rf = pd.Series(0.02, index=px.index)
    res, log = walk_forward("t", trend_sma, {"n": [50, 100]}, px, rf, CostModel(), 252, 5, 2)
    assert res.equity.index[0] >= px.index[0] + pd.DateOffset(years=5)
    assert len(log) >= 4
