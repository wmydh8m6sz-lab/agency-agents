"""Adapter Interactive Brokers (TWS API przez IB Gateway) — biblioteka ib_async.

STATUS: zaimplementowany, NIEPRZETESTOWANY na żywym Gateway (brak dostępu w
środowisku budowy). Przed użyciem: testy na koncie paper IBKR (port 4002).

Zalecana konfiguracja po stronie IBKR (patrz docs/02-porownanie-brokerow.md):
- rachunek typu CASH (bez marginu), osobny użytkownik do API bez uprawnień
  do wypłat i transferów, uprawnienia handlowe tylko dla akcji/ETF,
- IB Gateway w kontenerze z IBC, nasłuch wyłącznie na localhost/sieci Docker,
  "Read-Only API" włączone w trybie RESEARCH, "Precautionary settings" aktywne.
Porty: 4001 = live, 4002 = paper. Adapter odmawia portu live, gdy is_live=False.
"""

from __future__ import annotations

from decimal import Decimal

from ..domain import OrderIntent, OrderType, Position, Side
from .base import Broker, BrokerAccount, BrokerError, BrokerOrder

LIVE_PORT, PAPER_PORT = 4001, 4002
_STATUS = {
    "PendingSubmit": "SUBMITTED", "PreSubmitted": "SUBMITTED", "Submitted": "SUBMITTED",
    "ApiPending": "SUBMITTED", "PendingCancel": "SUBMITTED", "Filled": "FILLED",
    "Cancelled": "CANCELED", "ApiCancelled": "CANCELED", "Inactive": "REJECTED",
}


class IBKRBroker(Broker):
    name = "ibkr"

    def __init__(self, host: str = "127.0.0.1", port: int = PAPER_PORT, client_id: int = 17,
                 is_live: bool = False, account: str | None = None, sectors: dict[str, str] | None = None,
                 exchanges: dict[str, tuple[str, str]] | None = None):
        if port == LIVE_PORT and not is_live:
            raise BrokerError("Port 4001 (live) użyty w trybie testowym — odmowa.")
        if is_live and port == PAPER_PORT:
            raise BrokerError("Tryb live z portem paper — niespójna konfiguracja.")
        try:
            from ib_async import IB  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise BrokerError("Brak pakietu ib_async (pip install ib_async)") from e
        self.is_live = is_live
        self.account = account
        self.sectors = sectors or {}
        self.exchanges = exchanges or {}
        self.ib = IB()
        self.ib.connect(host, port, clientId=client_id, readonly=False, timeout=15)
        # Zabezpieczenie: rachunek musi być typu cash (bez dźwigni).
        # Typ rachunku IBKR raportuje różnie per region — weryfikujemy faktyczną dźwignię.
        summ = {v.tag: v.value for v in self.ib.accountSummary(account or "")}
        lev = Decimal(summ.get("Leverage-S", "0") or "0")
        if lev > Decimal("1.0001"):
            raise BrokerError(f"Rachunek IBKR używa dźwigni (Leverage={lev}) — odmowa.")

    def _contract(self, symbol: str, currency: str):
        from ib_async import Stock  # type: ignore

        exch, primary = self.exchanges.get(symbol, ("SMART", ""))
        c = Stock(symbol, exch, currency, primaryExchange=primary or None)
        q = self.ib.qualifyContracts(c)
        if not q:
            raise BrokerError(f"Nie znaleziono kontraktu {symbol}")
        if q[0].secType != "STK":
            raise BrokerError(f"{symbol}: niedozwolony typ {q[0].secType}")
        return q[0]

    def get_account(self) -> BrokerAccount:
        summ = {(v.tag, v.currency): v.value for v in self.ib.accountSummary(self.account or "")}
        base = next((c for (t, c) in summ if t == "TotalCashValue" and c not in ("", "BASE")), "USD")
        cash = Decimal(summ.get(("TotalCashValue", base), "0"))
        positions = {}
        for p in self.ib.portfolio(self.account or ""):
            if p.contract.secType != "STK" or p.position < 0:
                raise BrokerError(f"Niedozwolona pozycja: {p.contract.symbol} {p.contract.secType} {p.position}")
            positions[p.contract.symbol] = Position(
                p.contract.symbol, Decimal(str(p.position)), Decimal(str(p.averageCost)),
                Decimal(str(p.marketPrice)), p.contract.currency, self.sectors.get(p.contract.symbol, ""))
        open_orders = [{"client_order_id": t.order.orderRef, "symbol": t.contract.symbol,
                        "side": t.order.action, "qty": str(t.order.totalQuantity)}
                       for t in self.ib.openTrades()]
        return BrokerAccount(base, cash, positions, open_orders, margin_enabled=False)

    def submit_order(self, client_order_id: str, intent: OrderIntent) -> BrokerOrder:
        from ib_async import LimitOrder, StopOrder  # type: ignore

        if self.get_order(client_order_id):  # idempotencja po orderRef
            return self.get_order(client_order_id)  # type: ignore[return-value]
        c = self._contract(intent.symbol, intent.currency)
        action = intent.side.value
        if intent.order_type == OrderType.LIMIT:
            parent = LimitOrder(action, float(intent.quantity), float(intent.limit_price), orderRef=client_order_id,
                                tif="DAY", account=self.account or "")
        elif intent.order_type == OrderType.STOP:
            parent = StopOrder(action, float(intent.quantity), float(intent.stop_loss), orderRef=client_order_id,
                               tif="GTC", account=self.account or "")
        else:
            raise BrokerError(f"Typ {intent.order_type} nieobsługiwany przez adapter")
        if intent.side == Side.BUY and intent.stop_loss is not None and intent.order_type == OrderType.LIMIT:
            parent.transmit = False
            trade = self.ib.placeOrder(c, parent)
            sl = StopOrder("SELL", float(intent.quantity), float(intent.stop_loss), parentId=trade.order.orderId,
                           orderRef=f"{client_order_id}-SL", tif="GTC", transmit=intent.take_profit is None)
            self.ib.placeOrder(c, sl)
            if intent.take_profit is not None:
                tp = LimitOrder("SELL", float(intent.quantity), float(intent.take_profit),
                                parentId=trade.order.orderId, orderRef=f"{client_order_id}-TP", tif="GTC",
                                transmit=True)
                self.ib.placeOrder(c, tp)
        else:
            trade = self.ib.placeOrder(c, parent)
        self.ib.sleep(1)
        return self._parse(client_order_id, trade)

    def _parse(self, cid: str, trade) -> BrokerOrder:
        fills = trade.fills
        comm = sum(Decimal(str(f.commissionReport.commission or 0)) for f in fills if f.commissionReport)
        return BrokerOrder(cid, str(trade.order.permId or trade.order.orderId),
                           _STATUS.get(trade.orderStatus.status, "SUBMITTED"),
                           Decimal(str(trade.orderStatus.filled)),
                           Decimal(str(trade.orderStatus.avgFillPrice)) if trade.orderStatus.avgFillPrice else None,
                           comm)

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        for t in self.ib.trades():
            if t.order.orderRef == client_order_id:
                return self._parse(client_order_id, t)
        return None

    def cancel_order(self, client_order_id: str) -> None:
        for t in self.ib.openTrades():
            if t.order.orderRef == client_order_id:
                self.ib.cancelOrder(t.order)
