"""Podciąganie stop-lossa za zyskiem (trailing stop) — liczone przez kod raz dziennie po sesji.

Zasady (stop NIGDY nie jest obniżany):
1. próg rentowności: gdy najwyższe zamknięcie od zakupu ≥ wejście + 1,5 R → stop na wejście + 0,2%
   (R = początkowe ryzyko: wejście − początkowy stop),
2. stop podążający: gdy zysk ≥ 2 R → najwyższe zamknięcie od zakupu − 3 × ATR(14),
3. nowy stop musi być co najmniej 3% poniżej ostatniego zamknięcia (żeby nie wyrzucił pozycji od razu)
   i wyższy od obecnego o ≥ 0,5% (bez drobnych przestawień).
"""

from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

import pandas as pd

BREAKEVEN_AT_R = Decimal("1.5")
TRAIL_FROM_R = Decimal(2)
ATR_MULT = Decimal(3)
MIN_GAP_TO_PRICE = Decimal("0.03")
MIN_STEP = Decimal("0.005")


def proposed_stop(entry: Decimal, initial_stop: Decimal, current_stop: Decimal,
                  bars_since_entry: pd.DataFrame, atr: Decimal) -> tuple[Decimal | None, str]:
    if bars_since_entry.empty or initial_stop >= entry:
        return None, "brak danych lub stop niepoprawny"
    r = entry - initial_stop
    high_close = Decimal(str(float(bars_since_entry["close"].max())))
    last = Decimal(str(float(bars_since_entry["close"].iloc[-1])))
    cand, why = current_stop, ""
    if high_close >= entry + BREAKEVEN_AT_R * r:
        be = entry * Decimal("1.002")
        if be > cand:
            cand, why = be, f"zysk ≥ {BREAKEVEN_AT_R} R — stop na cenę zakupu"
    if high_close >= entry + TRAIL_FROM_R * r and atr > 0:
        tr = high_close - ATR_MULT * atr
        if tr > cand:
            cand, why = tr, f"stop podążający: najwyższe zamknięcie {high_close:.2f} − {ATR_MULT}×ATR"
    cand = min(cand, last * (1 - MIN_GAP_TO_PRICE)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    if cand <= current_stop * (1 + MIN_STEP):
        return None, "bez zmian"
    return cand, why
