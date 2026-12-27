"""Dziennik skutków decyzji: co stało się z ceną po każdej decyzji CIO (vs S&P 500).

Pamięć zespołu liczona przez kod z naszej własnej bazy (bez LLM, bez danych z zewnątrz
poza cenami), więc nie da się jej „wstrzyknąć” ani podkoloryzować. Trafia do CIO jako
`track_record` i do raportu tygodniowego. Pomysł z projektów typu FinMem/TradingAgents
(refleksja po fakcie), ale w wersji deterministycznej.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Proposal

BENCH = "SPY"
HORIZONS = (5, 20)


def _fwd(bars, start: dt.date, h: int) -> float | None:
    """Zwrot od zamknięcia sesji decyzji do zamknięcia h sesji później (None, gdy jeszcze za wcześnie)."""
    if bars is None or bars.empty:
        return None
    idx = [d.date() for d in bars.index]
    pos = next((i for i, d in enumerate(idx) if d >= start), None)
    if pos is None or pos + h >= len(idx):
        return None
    c = bars["close"]
    return float(c.iloc[pos + h] / c.iloc[pos] - 1)


def outcomes(s: Session, history, as_of: dt.date, lookback_days: int = 180) -> list[dict]:
    since = dt.datetime.combine(as_of - dt.timedelta(days=lookback_days), dt.time(), tzinfo=dt.UTC)
    props = s.execute(select(Proposal).where(Proposal.created_at >= since).order_by(Proposal.id)).scalars().all()
    cache: dict[str, object] = {}

    def bars(sym):
        if sym not in cache:
            try:
                cache[sym] = history.get_daily_bars(sym, as_of - dt.timedelta(days=lookback_days + 10), as_of)
            except Exception:  # noqa: BLE001 — brak danych = brak wyniku, nie błąd decyzji
                cache[sym] = None
        return cache[sym]

    rows = []
    for p in props:
        op = p.opinions or {}
        cio = op.get("cio") or {}
        if not cio:
            continue
        d = p.created_at.date()
        if d >= as_of:
            continue
        row = {"date": d.isoformat(), "symbol": p.symbol, "action": cio.get("action", p.action),
               "confidence": cio.get("confidence", p.confidence), "status": p.status,
               "quant_action": (op.get("shadow_quant") or {}).get("action")}
        for h in HORIZONS:
            r, b = _fwd(bars(p.symbol), d, h), _fwd(bars(BENCH), d, h)
            row[f"ret_{h}d"] = None if r is None else round(r, 4)
            row[f"excess_{h}d"] = None if (r is None or b is None) else round(r - b, 4)
        rows.append(row)
    return rows


def summarize(rows: list[dict], h: int = 20) -> dict:
    key = f"excess_{h}d"

    def stats(sel):
        xs = [r[key] for r in sel if r[key] is not None]
        return {"decisions": len(sel), "scored": len(xs),
                "avg_excess": round(sum(xs) / len(xs), 4) if xs else None,
                "beat_market": round(sum(x > 0 for x in xs) / len(xs), 2) if xs else None}

    by_action = {a: stats([r for r in rows if r["action"] == a]) for a in ("BUY", "HOLD", "SELL")}
    buys = [r for r in rows if r["action"] == "BUY"]
    calib = {"conf<0.6": stats([r for r in buys if r["confidence"] < 0.6]),
             "conf>=0.6": stats([r for r in buys if r["confidence"] >= 0.6])}
    disagree = [r for r in rows if r["quant_action"] and r["quant_action"] != r["action"]]
    return {"horizon_sessions": h, "by_action": by_action, "buy_calibration": calib,
            "ai_vs_rules_disagreements": stats(disagree)}


def track_record(s: Session, history, as_of: dt.date, symbol: str) -> dict:
    rows = outcomes(s, history, as_of)
    mine = [r for r in rows if r["symbol"] == symbol][-5:]
    return {
        "note": ("Skutki naszych wcześniejszych decyzji (zwrot spółki minus S&P 500 po 5 i 20 sesjach), "
                 "liczone przez kod. HOLD z dodatnim excess = okazja, którą pominęliśmy. "
                 "Mała próba — traktuj jako wskazówkę, nie regułę."),
        "this_symbol": mine, "overall": summarize(rows),
    }


def text(summary: dict) -> str:
    pct = lambda x: "—" if x is None else f"{x:+.1%}"  # noqa: E731
    b, hld = summary["by_action"]["BUY"], summary["by_action"]["HOLD"]
    c = summary["buy_calibration"]
    return (f"Skutki decyzji (20 sesji, vs S&P 500): KUP {b['scored']}/{b['decisions']} ocenionych, średnio "
            f"{pct(b['avg_excess'])}, lepiej od rynku {b['beat_market'] or 0:.0%}; TRZYMAJ średnio {pct(hld['avg_excess'])}. "
            f"Pewność ≥0,6: {pct(c['conf>=0.6']['avg_excess'])}, <0,6: {pct(c['conf<0.6']['avg_excess'])}.")


def live_readiness(s: Session, history, as_of: dt.date, audit_status: str) -> dict:
    """Obiektywne kryteria przed rozmową o handlu rzeczywistym. Sama lista niczego nie włącza —
    tryb rzeczywisty wymaga osobnej, wyraźnej zgody właściciela i 2FA."""
    from ..db import EquitySnapshot

    snaps = s.execute(select(EquitySnapshot.ts, EquitySnapshot.equity).where(EquitySnapshot.is_live.is_(False))
                      .order_by(EquitySnapshot.ts)).all()
    days = (as_of - snaps[0][0].date()).days if snaps else 0
    peak, mdd = 0.0, 0.0
    for _, eq in snaps:
        peak = max(peak, float(eq))
        mdd = max(mdd, 1 - float(eq) / peak) if peak else mdd
    buy = summarize(outcomes(s, history, as_of, lookback_days=365))["by_action"]["BUY"]
    crit = [
        ("Co najmniej 60 dni testów", days >= 60, f"{days} dni"),
        ("Co najmniej 10 ocenionych zakupów (20 sesji)", buy["scored"] >= 10, f"{buy['scored']}"),
        ("Zakupy średnio lepsze od S&P 500", (buy["avg_excess"] or 0) > 0,
         "—" if buy["avg_excess"] is None else f"{buy['avg_excess']:+.1%}"),
        ("Maks. obsunięcie portfela < 5%", mdd < 0.05, f"{mdd:.1%}"),
        ("Audyt miesiąca bez krytycznych ustaleń", audit_status != "critical", audit_status),
    ]
    return {"ready": all(ok for _, ok, _ in crit), "criteria": [{"name": n, "ok": ok, "value": v} for n, ok, v in crit]}


def readiness_text(r: dict) -> str:
    lines = [f"{'✓' if c['ok'] else '✗'} {c['name']}: {c['value']}" for c in r["criteria"]]
    head = ("Gotowość do handlu rzeczywistym: kryteria spełnione — decyzja należy wyłącznie do Ciebie."
            if r["ready"] else "Gotowość do handlu rzeczywistym: jeszcze nie.")
    return head + "\n" + "\n".join(lines)


def closed_trades(fills: list) -> dict:
    """Statystyki zamkniętych transakcji (FIFO, w walucie instrumentu): trafność, średni wynik,
    współczynnik zysku (suma zysków / suma strat). Obejmuje wyjścia przez stop-loss i cel u brokera."""
    from collections import deque

    lots: dict[str, deque] = {}
    res = []
    for f in sorted(fills, key=lambda x: x.ts):
        if f.side == "BUY":
            lots.setdefault(f.symbol, deque()).append([f.qty, f.price])
            continue
        q, cost = f.qty, 0.0
        book = lots.get(f.symbol, deque())
        while q > 0 and book:
            take = min(q, book[0][0])
            cost += float(take * book[0][1])
            book[0][0] -= take
            q -= take
            if book[0][0] == 0:
                book.popleft()
        if cost:
            res.append({"symbol": f.symbol, "date": f.ts.date().isoformat(),
                        "pnl": float(f.qty * f.price) - cost, "ret": float(f.qty * f.price) / cost - 1})
    wins = [r for r in res if r["pnl"] > 0]
    gross_win = sum(r["pnl"] for r in wins)
    gross_loss = -sum(r["pnl"] for r in res if r["pnl"] <= 0)
    return {"closed": len(res), "win_rate": round(len(wins) / len(res), 2) if res else None,
            "avg_return": round(sum(r["ret"] for r in res) / len(res), 4) if res else None,
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None, "trades": res[-10:]}


def closed_text(c: dict) -> str:
    if not c["closed"]:
        return "Zamknięte transakcje: jeszcze brak."
    pf = "—" if c["profit_factor"] is None else f"{c['profit_factor']:.2f}"
    return (f"Zamknięte transakcje: {c['closed']}, zyskownych {c['win_rate']:.0%}, średnio {c['avg_return']:+.1%}, "
            f"współczynnik zysku {pf} (>1 = zyski większe niż straty).")
