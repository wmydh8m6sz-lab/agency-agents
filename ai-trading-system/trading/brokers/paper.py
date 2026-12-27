"""Wewnętrzny symulator brokera (paper trading).

Wypełnia zlecenia na podstawie notowań z dostawcy danych, modeluje prowizję
(jak IBKR Fixed), połowę spreadu i poślizg. Stan trzymany w bazie danych.
Zlecenia limit niewykonane od razu oraz zlecenia stop (stop-loss) czekają
w księdze i są sprawdzane przy każdym cyklu monitoringu (`process_resting`).
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..data.providers import QuoteProvider
from ..db import PaperPosition, get_state, set_state, utcnow
from ..domain import OrderIntent, OrderType, Position, Side
from .base import Broker, BrokerAccount, BrokerError, BrokerOrder

SLIPPAGE_BPS = Decimal("5")  # 0,05% poślizgu ponad połowę spreadu


def _commission(qty: Decimal, notional: Decimal) -> Decimal:
    return min(max(Decimal("0.005") * qty, Decimal(1)), notional * Decimal("0.01")).quantize(Decimal("0.01"))


class PaperBroker(Broker):
    name = "paper"
    is_live = False

    def __init__(self, session_factory, quotes: QuoteProvider, currency: str = "USD",
                 initial_cash: Decimal = Decimal("100000"), sectors: dict[str, str] | None = None):
        self._sf = session_factory
        self.quotes = quotes
        self.currency = currency
        self.initial_cash = initial_cash
        self.sectors = sectors or {}

    # -- stan -----------------------------------------------------------------
    def _state(self, s: Session) -> dict:
        st = get_state(s, "paper_account")
        if not st:
            st = {"cash": str(self.initial_cash), "orders": {}}
            set_state(s, "paper_account", st)
        return st

    def get_account(self) -> BrokerAccount:
        with self._sf() as s:
            st = self._state(s)
            s.commit()
            positions = {}
            for p in s.execute(select(PaperPosition)).scalars():
                q = self.quotes.get_quote(p.symbol)
                px = q.price if q else p.avg_price
                positions[p.symbol] = Position(p.symbol, p.quantity, p.avg_price, px, p.currency, p.sector)
            open_orders = [
                {"client_order_id": cid, **o} for cid, o in st["orders"].items()
                if o["status"] in ("SUBMITTED", "PARTIALLY_FILLED")
            ]
            return BrokerAccount(self.currency, Decimal(st["cash"]), positions, open_orders)

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        with self._sf() as s:
            o = self._state(s)["orders"].get(client_order_id)
        return self._to_order(client_order_id, o) if o else None

    @staticmethod
    def _to_order(cid: str, o: dict) -> BrokerOrder:
        return BrokerOrder(cid, o["broker_order_id"], o["status"], Decimal(o["filled_qty"]),
                           Decimal(o["avg_fill_price"]) if o.get("avg_fill_price") else None,
                           Decimal(o.get("commission", "0")), o.get("reason", ""))

    # -- zlecenia -------------------------------------------------------------
    def submit_order(self, client_order_id: str, intent: OrderIntent) -> BrokerOrder:
        with self._sf() as s:
            st = self._state(s)
            if client_order_id in st["orders"]:  # idempotencja: drugi raz nic nie składamy
                return self._to_order(client_order_id, st["orders"][client_order_id])
            o = {
                "broker_order_id": f"PAPER-{len(st['orders']) + 1}",
                "symbol": intent.symbol, "side": intent.side.value, "type": intent.order_type.value,
                "qty": str(intent.quantity),
                "limit": str(intent.limit_price) if intent.limit_price else None,
                "stop": str(intent.stop_loss) if intent.order_type == OrderType.STOP else None,
                "status": "SUBMITTED", "filled_qty": "0", "created": utcnow().isoformat(),
            }
            st["orders"][client_order_id] = o
            self._try_fill(s, st, client_order_id, o)
            set_state(s, "paper_account", st)
            s.commit()
            return self._to_order(client_order_id, o)

    def cancel_order(self, client_order_id: str) -> None:
        with self._sf() as s:
            st = self._state(s)
            o = st["orders"].get(client_order_id)
            if o and o["status"] in ("SUBMITTED", "PARTIALLY_FILLED"):
                o["status"] = "CANCELED"
                set_state(s, "paper_account", st)
                s.commit()

    def get_fills(self, start, end) -> list:
        import datetime as dt

        from ..audit.tax import Fill

        out = []
        with self._sf() as s:
            for o in self._state(s)["orders"].values():
                if o["status"] != "FILLED" or not o.get("filled_at"):
                    continue
                ts = dt.datetime.fromisoformat(o["filled_at"])
                ts = ts if ts.tzinfo else ts.replace(tzinfo=dt.UTC)
                if start <= ts.date() <= end:
                    out.append(Fill(ts, o["symbol"], o["side"], Decimal(o["filled_qty"]), Decimal(o["avg_fill_price"]),
                                    Decimal(o.get("commission", "0")), self.currency))
        return out

    def get_dividends(self, start, end) -> list:
        return []  # symulator nie nalicza dywidend

    def protective_stop(self, symbol: str) -> dict | None:
        with self._sf() as s:
            for cid, o in self._state(s)["orders"].items():
                if (o["symbol"] == symbol and o["side"] == "SELL" and o["type"] == "stop"
                        and o["status"] == "SUBMITTED"):
                    return {"id": cid, "stop": Decimal(o["stop"]), "qty": Decimal(o["qty"])}
        return None

    def move_stop(self, stop_id: str, new_stop: Decimal) -> None:
        with self._sf() as s:
            st = self._state(s)
            st["orders"][stop_id]["stop"] = str(new_stop)
            set_state(s, "paper_account", st)
            s.commit()

    def process_resting(self) -> list[str]:
        """Sprawdza oczekujące zlecenia (limit, stop-loss, take-profit). Zwraca wypełnione."""
        filled = []
        with self._sf() as s:
            st = self._state(s)
            for cid, o in st["orders"].items():
                if o["status"] == "SUBMITTED" and self._try_fill(s, st, cid, o):
                    filled.append(cid)
            set_state(s, "paper_account", st)
            s.commit()
        return filled

    def _try_fill(self, s: Session, st: dict, cid: str, o: dict) -> bool:
        q = self.quotes.get_quote(o["symbol"])
        if q is None:
            return False
        side = Side(o["side"])
        qty = Decimal(o["qty"])
        half_spread = Decimal(str(q.spread_pct / 2)) + SLIPPAGE_BPS / Decimal(10000)
        px = q.price * (1 + half_spread) if side == Side.BUY else q.price * (1 - half_spread)
        typ = o["type"]
        if typ == "limit":
            lim = Decimal(o["limit"])
            if (side == Side.BUY and q.price > lim) or (side == Side.SELL and q.price < lim):
                return False
            px = min(px, lim) if side == Side.BUY else max(px, lim)
        elif typ == "stop":
            stop = Decimal(o["stop"])
            if not ((side == Side.SELL and q.price <= stop) or (side == Side.BUY and q.price >= stop)):
                return False
        px = px.quantize(Decimal("0.0001"))
        notional = px * qty
        comm = _commission(qty, notional)
        cash = Decimal(st["cash"])
        pos = s.get(PaperPosition, o["symbol"])
        if side == Side.BUY:
            if cash < notional + comm:
                o["status"], o["reason"] = "REJECTED", "Brak środków (symulator nie udziela kredytu)"
                return False
            cash -= notional + comm
            if pos:
                tot = pos.quantity + qty
                pos.avg_price = ((pos.avg_price * pos.quantity) + notional) / tot
                pos.quantity = tot
            else:
                s.add(PaperPosition(symbol=o["symbol"], quantity=qty, avg_price=px, currency=self.currency,
                                    sector=self.sectors.get(o["symbol"], "")))
        else:
            if not pos or pos.quantity < qty:
                o["status"], o["reason"] = "REJECTED", "Brak pozycji — krótka sprzedaż zablokowana"
                return False
            cash += notional - comm
            pos.quantity -= qty
            if pos.quantity == 0:
                s.delete(pos)
        st["cash"] = str(cash)
        o.update(status="FILLED", filled_qty=str(qty), avg_fill_price=str(px), commission=str(comm),
                 filled_at=utcnow().isoformat())
        s.flush()
        return True


def ensure_not_live(broker: Broker) -> None:
    if broker.is_live:
        raise BrokerError("Oczekiwano brokera testowego.")
