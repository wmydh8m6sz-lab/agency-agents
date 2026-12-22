"""Order Management System — jedyna droga do brokera.

Gwarancje:
1. Każde zlecenie przechodzi bramkę stanu (kill switch, halt, tryb) i silnik
   ryzyka — bezwarunkowo, tuż przed wysłaniem.
2. Idempotencja: client_order_id jest deterministyczny dla (propozycja, strona,
   ilość, cena). Ponowne wywołanie z tą samą propozycją NIE złoży drugiego
   zlecenia (unikalny klucz w bazie + deduplikacja po stronie brokera).
3. Zapis przed wysłaniem (write-ahead): wiersz SUBMITTING trafia do bazy
   zanim pójdzie żądanie sieciowe.
4. Ponowienia tylko dla błędów jednoznacznie bezpiecznych; przy niepewności
   (timeout po wysłaniu) najpierw sprawdzamy status po client_order_id.
   Maksymalnie 3 próby; potem status UNKNOWN i automatyczne wstrzymanie handlu.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import time
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit.log import audit
from ..brokers.base import Broker, BrokerError, BrokerOrder
from ..config import Settings, TradingMode
from ..data.providers import QuoteProvider
from ..db import EquitySnapshot, Order, Proposal, utcnow
from ..domain import AccountSnapshot, OrderIntent
from ..notify.notifier import notify
from ..risk.engine import RiskDecision, RiskEngine, estimate_costs
from ..risk.service import active_limits, load_universe
from ..risk.state import TradingBlocked, assert_can_trade, halt_trading, mandate_valid

NY = ZoneInfo("America/New_York")
MAX_ATTEMPTS = 3


def client_order_id(intent: OrderIntent) -> str:
    key = f"{intent.proposal_id}|{intent.symbol}|{intent.side.value}|{intent.quantity}|{intent.limit_price}|{intent.order_type.value}"
    return "ats-" + hashlib.sha256(key.encode()).hexdigest()[:24]


def _market_day_start(now: dt.datetime) -> dt.datetime:
    local = now.astimezone(NY)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.UTC)


def build_snapshot(s: Session, broker: Broker, now: dt.datetime | None = None) -> AccountSnapshot:
    now = now or utcnow()
    acct = broker.get_account()
    eq = acct.cash + sum((p.market_value for p in acct.positions.values()), Decimal(0))
    sod = _market_day_start(now)
    sow = sod - dt.timedelta(days=sod.astimezone(NY).weekday())

    def first_after(t: dt.datetime) -> Decimal | None:
        row = s.execute(select(EquitySnapshot).where(EquitySnapshot.ts >= t, EquitySnapshot.is_live == broker.is_live)
                        .order_by(EquitySnapshot.ts).limit(1)).scalar_one_or_none()
        return row.equity if row else None

    peak = s.execute(select(func.max(EquitySnapshot.equity)).where(EquitySnapshot.is_live == broker.is_live)).scalar()
    trades_today = s.execute(select(func.count(Order.id)).where(
        Order.created_at >= sod, Order.is_live == broker.is_live, Order.parent_client_order_id.is_(None),
        Order.status.in_(["SUBMITTING", "SUBMITTED", "PARTIALLY_FILLED", "FILLED", "UNKNOWN"]))).scalar() or 0
    return AccountSnapshot(
        ts=now, currency=acct.currency, cash=acct.cash, positions=acct.positions,
        equity_start_of_day=first_after(sod) or eq, equity_start_of_week=first_after(sow) or eq,
        equity_peak=max(Decimal(peak), eq) if peak is not None else eq,
        trades_today=int(trades_today), open_orders=acct.open_orders, is_live=broker.is_live,
        margin_enabled=acct.margin_enabled,
    )


class OMS:
    def __init__(self, s: Session, settings: Settings, broker: Broker, quotes: QuoteProvider):
        self.s, self.settings, self.broker, self.quotes = s, settings, broker, quotes

    def _cost_model(self) -> str:
        # Paper (także Alpaca paper) jest próbą generalną przed IBKR — koszty liczymy jak u IBKR,
        # żeby silnik ryzyka odrzucał zlecenia, które realnie byłyby nieopłacalne.
        return self.broker.name if self.broker.is_live else "ibkr"

    def _risk_engine(self) -> RiskEngine:
        limits, _, _ = active_limits(self.s, self.settings)
        return RiskEngine(limits, load_universe(self.settings.universe_file))

    def preview(self, intent: OrderIntent) -> RiskDecision:
        """Ocena ryzyka bez składania zlecenia (dla propozycji i panelu)."""
        now = utcnow()
        snap = build_snapshot(self.s, self.broker, now)
        q = self.quotes.get_quote(intent.symbol)
        costs = None
        if q is not None:
            costs = estimate_costs(self._cost_model(), intent.quantity * (intent.limit_price or q.price),
                                   intent.quantity, q, needs_fx=intent.currency != snap.currency,
                                   limit_price=intent.limit_price)
        return self._risk_engine().evaluate(intent, snap, q, costs, now)  # type: ignore[arg-type]

    def place(self, intent: OrderIntent, actor: str) -> Order:
        s = self.s
        mode = assert_can_trade(s, self.settings)
        if mode.is_live != self.broker.is_live:
            halt_trading(s, "system:oms", "Niezgodność trybu i brokera (live/paper)")
            s.commit()
            raise TradingBlocked("Niezgodność trybu pracy i typu brokera.")

        prop = s.get(Proposal, intent.proposal_id) if intent.proposal_id else None
        if mode == TradingMode.LIVE_APPROVAL and (not prop or prop.status != "APPROVED" or not (prop.decided_by or "").startswith("user:")):
            raise TradingBlocked("LIVE_APPROVAL: zlecenie wymaga zatwierdzenia propozycji przez właściciela.")
        if mode == TradingMode.LIVE_AUTO:
            ok, why = mandate_valid(s, self.settings)
            if not ok:
                halt_trading(s, "system:oms", why)
                s.commit()
                raise TradingBlocked(why)

        cid = client_order_id(intent)
        existing = s.execute(select(Order).where(Order.client_order_id == cid)).scalar_one_or_none()
        if existing:
            audit(s, actor, "ORDER_DUPLICATE_SUPPRESSED", {"client_order_id": cid})
            s.commit()
            return existing

        now = utcnow()
        try:
            snap = build_snapshot(s, self.broker, now)
        except BrokerError as e:
            halt_trading(s, "system:oms", f"Niepewny stan rachunku: {e}")
            s.commit()
            notify("Handel wstrzymany", f"Nie można odczytać stanu rachunku: {e}", priority="high")
            raise TradingBlocked(str(e)) from e
        q = self.quotes.get_quote(intent.symbol)
        needs_fx = intent.currency != snap.currency
        costs = estimate_costs(self._cost_model(), intent.quantity * (intent.limit_price or (q.price if q else Decimal(0))),
                               intent.quantity, q, needs_fx, limit_price=intent.limit_price) if q else None
        decision = self._risk_engine().evaluate(intent, snap, q, costs, now)  # type: ignore[arg-type]
        audit(s, "agent:risk_manager", "RISK_DECISION", {"client_order_id": cid, **decision.to_dict()})
        if decision.halt_trading:
            halt_trading(s, "system:risk_engine", decision.halt_reason)
            notify("Handel wstrzymany przez silnik ryzyka", decision.halt_reason, priority="high")
        if not decision.approved:
            if prop:
                prop.status = "BLOCKED_BY_RISK"
                prop.risk_decision = decision.to_dict()
            s.commit()
            raise TradingBlocked("Silnik ryzyka zablokował zlecenie: " +
                                 "; ".join(v.detail for v in decision.violations))

        order = Order(
            client_order_id=cid, proposal_id=intent.proposal_id, broker=self.broker.name,
            is_live=self.broker.is_live, symbol=intent.symbol, side=intent.side.value,
            order_type=intent.order_type.value, quantity=intent.quantity, limit_price=intent.limit_price,
            stop_price=intent.stop_loss, currency=intent.currency, status="SUBMITTING",
            fx_cost=costs.fx_cost if costs else Decimal(0),
        )
        s.add(order)
        audit(s, actor, "ORDER_SUBMITTING", {"client_order_id": cid, "symbol": intent.symbol,
                                              "side": intent.side.value, "qty": str(intent.quantity),
                                              "limit": str(intent.limit_price), "live": self.broker.is_live})
        s.commit()  # write-ahead

        result: BrokerOrder | None = None
        last_err: BrokerError | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            order.submit_attempts = attempt
            try:
                result = self.broker.submit_order(cid, intent)
                break
            except BrokerError as e:
                last_err = e
                if e.uncertain:
                    try:
                        result = self.broker.get_order(cid)
                    except BrokerError:
                        result = None
                    if result:
                        break
                if not (e.retryable or e.uncertain):
                    break
                time.sleep(min(2 ** attempt, 8))

        if result is None:
            order.status = "UNKNOWN" if (last_err and last_err.uncertain) else "REJECTED"
            order.error = str(last_err)
            if order.status == "UNKNOWN":
                halt_trading(s, "system:oms", f"Niepewny status zlecenia {cid} — wymagana weryfikacja")
                notify("Niepewny status zlecenia", f"{intent.symbol}: {last_err}. Handel wstrzymany.", priority="high")
        else:
            self._apply(order, result)
        if prop and order.status in ("SUBMITTED", "PARTIALLY_FILLED", "FILLED"):
            prop.status = "EXECUTED"
        audit(s, "agent:execution", "ORDER_RESULT", {"client_order_id": cid, "status": order.status,
                                                      "filled": str(order.filled_qty),
                                                      "price": str(order.avg_fill_price), "error": order.error})
        s.commit()
        return order

    @staticmethod
    def _apply(order: Order, r: BrokerOrder) -> None:
        order.status = r.status
        order.broker_order_id = r.broker_order_id
        order.filled_qty = r.filled_qty
        order.avg_fill_price = r.avg_fill_price
        order.commission = r.commission
        order.error = r.reason or None

    def expire_stale_entries(self, ttl_minutes: int, actor: str = "system:oms") -> list[str]:
        """Anuluje niewypełnione zlecenia KUPNA starsze niż TTL propozycji.

        Zlecenie wejścia jest GTC (żeby zlecenia ochronne bracket przetrwały noc), więc bez tego
        mogłoby wypełnić się wiele dni później po nieaktualnej już cenie i analizie.
        Częściowo wypełnione zlecenia NIE są anulowane automatycznie — tylko powiadomienie.
        """
        cutoff = utcnow() - dt.timedelta(minutes=ttl_minutes)
        rows = self.s.execute(select(Order).where(
            Order.side == "BUY", Order.parent_client_order_id.is_(None), Order.is_live == self.broker.is_live,
            Order.status.in_(["SUBMITTED", "PARTIALLY_FILLED"]), Order.created_at < cutoff)).scalars().all()
        expired = []
        for o in rows:
            if o.filled_qty and o.filled_qty > 0:
                audit(self.s, actor, "STALE_PARTIAL_FILL", {"client_order_id": o.client_order_id, "filled": str(o.filled_qty)})
                continue
            self.broker.cancel_order(o.client_order_id)
            r = self.broker.get_order(o.client_order_id)
            if r is not None:
                self._apply(o, r)
            audit(self.s, actor, "ENTRY_ORDER_EXPIRED", {"client_order_id": o.client_order_id, "symbol": o.symbol,
                                                         "status": o.status})
            expired.append(o.client_order_id)
        self.s.commit()
        return expired

    def sync_open_orders(self) -> int:
        """Aktualizuje statusy otwartych zleceń; wykrywa rozjazdy."""
        n = 0
        rows = self.s.execute(select(Order).where(Order.status.in_(["SUBMITTING", "SUBMITTED", "PARTIALLY_FILLED", "UNKNOWN"]),
                                                  Order.is_live == self.broker.is_live)).scalars().all()
        for o in rows:
            r = self.broker.get_order(o.client_order_id)
            if r is None:
                if o.status in ("SUBMITTING", "UNKNOWN") and (utcnow() - o.created_at.replace(tzinfo=dt.UTC)).total_seconds() > 300:
                    o.status = "REJECTED"
                    o.error = "Broker nie zna zlecenia (nie dotarło)"
                continue
            if r.status != o.status or r.filled_qty != o.filled_qty:
                was_filled = o.status == "FILLED"
                self._apply(o, r)
                if o.status == "FILLED" and not was_filled:
                    tag = "PAPER" if not o.is_live else "RZECZYWISTE"
                    what = {"BUY": "Kupno", "SELL": "Sprzedaż"}.get(o.side, o.side)
                    px = f" po {o.avg_fill_price:.2f} {o.currency}" if o.avg_fill_price else ""
                    notify(f"[{tag}] Wykonano: {what} {o.symbol}", f"{o.filled_qty:g} szt.{px}")
                audit(self.s, "system:oms", "ORDER_UPDATED", {"client_order_id": o.client_order_id, "status": o.status})
                n += 1
        self.s.commit()
        return n
