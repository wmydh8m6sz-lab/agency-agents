"""„Wehikuł czasu” na świecach dziennych: jak często plan (wejście, stop, cel) kończy się
najpierw stopem, najpierw celem, albo niczym w zadanym horyzoncie.

Dwie niezależne miary z własnej historii spółki (bez prognozowania i bez LLM):
1. symulacja: N ścieżek złożonych z losowych bloków jej ostatnich ~roku sesji (blok 5 dni
   zachowuje skupianie zmienności); ruch w sesji (high/low) też pochodzi z historii,
2. historia: ten sam procentowy stop i cel zastosowany od zamknięcia każdej przeszłej sesji.
Gdy w jednej sesji padłby i stop, i cel, liczymy stop (ostrożnie — kolejności w dniu nie znamy).
To opis przeszłości, nie prognoza.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _first_hit(highs: np.ndarray, lows: np.ndarray, stop: float, target: float) -> np.ndarray:
    """highs/lows: (ścieżki, dni) relatywnie do wejścia. Zwraca 1 = cel, -1 = stop, 0 = nic."""
    hit_s = lows <= stop
    hit_t = highs >= target
    n_days = highs.shape[1]
    first_s = np.where(hit_s.any(1), hit_s.argmax(1), n_days)
    first_t = np.where(hit_t.any(1), hit_t.argmax(1), n_days)
    out = np.zeros(highs.shape[0], dtype=int)
    out[(first_t < first_s)] = 1
    out[(first_s <= first_t) & (first_s < n_days)] = -1
    return out


def outcome_odds(bars: pd.DataFrame, entry: float, stop: float, target: float, horizon: int = 20,
                 n: int = 5000, lookback: int = 252, block: int = 5, seed: int = 7) -> dict:
    df = bars[["open", "high", "low", "close"]].dropna().tail(lookback + 1)
    if len(df) < 60 or not (stop < entry < target):
        return {"available": False, "reason": "za mało historii albo niepoprawny plan"}
    prev = df["close"].shift(1)
    rel = pd.DataFrame({"h": df["high"] / prev, "l": df["low"] / prev, "c": df["close"] / prev}).dropna().to_numpy()
    s_pct, t_pct = stop / entry, target / entry

    # 1. Symulacja blokowa
    rng = np.random.default_rng(seed)
    n_blocks = -(-horizon // block)
    starts = rng.integers(0, len(rel) - block + 1, size=(n, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n, -1)[:, :horizon]
    r = rel[idx]  # (n, horizon, 3)
    level = np.cumprod(r[:, :, 2], axis=1)
    prev_level = np.concatenate([np.ones((n, 1)), level[:, :-1]], axis=1)
    res = _first_hit(prev_level * r[:, :, 0], prev_level * r[:, :, 1], s_pct, t_pct)
    final = level[:, -1] - 1

    # 2. Historia: ten sam plan od zamknięcia każdej przeszłej sesji
    full = bars[["high", "low", "close"]].dropna()
    c, h, low = full["close"].to_numpy(), full["high"].to_numpy(), full["low"].to_numpy()
    hist = []
    for i in range(len(c) - horizon):
        hi = h[i + 1:i + 1 + horizon] / c[i]
        lo = low[i + 1:i + 1 + horizon] / c[i]
        hist.append(_first_hit(hi[None, :], lo[None, :], s_pct, t_pct)[0])
    hist = np.array(hist)

    def pct(x):
        return round(float(x), 3)

    reward, risk = t_pct - 1, 1 - s_pct
    ev_r = (res == 1).mean() * reward / risk - (res == -1).mean() + float(np.mean(np.where(res == 0, final, 0))) / risk
    return {
        "available": True, "horizon_sessions": horizon, "stop_pct": pct(-risk), "target_pct": pct(reward),
        "simulated": {"paths": n, "target_first": pct((res == 1).mean()), "stop_first": pct((res == -1).mean()),
                      "neither": pct((res == 0).mean()), "median_return_at_horizon": pct(np.median(final)),
                      "expected_R": round(float(ev_r), 2)},
        "historical": {"samples": int(len(hist)), "target_first": pct((hist == 1).mean()) if len(hist) else None,
                       "stop_first": pct((hist == -1).mean()) if len(hist) else None},
        "note": ("Opis przeszłości spółki (ostatni rok, łącznie z jego trendem), nie prognoza. "
                 "Remis w jednej sesji liczony jako stop."),
    }
