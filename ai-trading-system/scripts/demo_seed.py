#!/usr/bin/env python3
"""Wypełnia lokalną bazę danymi DEMONSTRACYJNYMI (ATS_ENV=test, ATS_DEMO_DATA=true).

Uruchamia prawdziwy proces decyzyjny (tryb ilościowy, broker paper) na syntetycznych
notowaniach i dopisuje syntetyczną historię wartości portfela do wykresu. Tylko do podglądu panelu.
"""

import datetime as dt
import os
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("ATS_ENV", "test")
os.environ["ATS_DEMO_DATA"] = "true"

import numpy as np  # noqa: E402

from trading.agents.pipeline import DecisionPipeline  # noqa: E402
from trading.brokers.factory import make_broker, make_quotes  # noqa: E402
from trading.config import TradingMode, get_settings  # noqa: E402
from trading.data.demo import DemoHistory, _series  # noqa: E402
from trading.db import EquitySnapshot, init_engine, session, set_state, utcnow  # noqa: E402


class NoNet:
    fundamentals = staticmethod(lambda s, d: {"available": False, "reason": "dane demonstracyjne"})
    news = staticmethod(lambda s, t: [])
    macro = staticmethod(lambda d: {"as_of": str(d), "vix": {"value": 16.2, "date": str(d)},
                                    "nasdaq_vs_sma200": {"value": 0.07, "date": str(d)}, "data_gaps": ["demo"]})


def main():
    st = get_settings()
    assert st.demo_data and st.env.value == "test"
    init_engine()
    with session() as s:
        set_state(s, "fx_USDPLN", {"date": dt.date.today().isoformat(), "rate": 4.05})
        q = make_quotes(st)
        b = make_broker(st, s, TradingMode.PAPER, q)
        # syntetyczna historia wartości portfela (90 dni) + benchmarki
        spy, qqq = _series("SPY", dt.date.today(), 90), _series("QQQ", dt.date.today(), 90)
        rng = np.random.default_rng(3)
        eq = 100000.0
        for i, ts in enumerate(spy.index):
            eq *= 1 + 0.0004 + rng.normal(0, 0.006)
            s.add(EquitySnapshot(ts=dt.datetime.combine(ts.date(), dt.time(21, 0), tzinfo=dt.UTC), is_live=False,
                                 equity=Decimal(str(round(eq, 2))), cash=Decimal(str(round(eq * 0.6, 2))),
                                 invested=Decimal(str(round(eq * 0.4, 2))), currency="USD", fx_to_pln=Decimal("4.05"),
                                 benchmark={"SPY": float(spy["close"].iloc[i]), "QQQ": float(qqq["close"].iloc[i]), "demo": True}))
        set_state(s, "paper_account", {"cash": str(round(eq, 2)), "orders": {}})
        set_state(s, "heartbeat", {"at": utcnow().isoformat()})
        s.commit()
        p = DecisionPipeline(s, st, b, q, DemoHistory(), sources=NoNet())
        for sym in ["NVDA", "MSFT", "GOOGL", "AAPL", "XOM", "JNJ"]:
            pr = p.analyze(sym, actor="system:demo")
            print(sym, pr.action, pr.status, pr.quantity)


if __name__ == "__main__":
    main()
