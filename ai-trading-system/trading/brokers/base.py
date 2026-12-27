"""Interfejs brokera.

Celowo NIE zawiera metod do wypłat, przelewów, zmian uprawnień ani do
instrumentów z dźwignią. Adaptery implementują wyłącznie: odczyt stanu
rachunku, składanie/anulowanie zleceń gotówkowych oraz odczyt statusu
zlecenia po kluczu idempotencji (client_order_id).
"""

from __future__ import annotations

import abc
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from ..domain import OrderIntent, Position


class BrokerError(Exception):
    """Błąd po stronie brokera; `retryable` mówi, czy ponowienie jest bezpieczne."""

    def __init__(self, msg: str, retryable: bool = False, uncertain: bool = False):
        super().__init__(msg)
        self.retryable = retryable
        # uncertain=True: nie wiadomo, czy zlecenie dotarło (np. timeout po wysłaniu).
        # OMS NIE ponawia wtedy na ślepo, tylko sprawdza status po client_order_id.
        self.uncertain = uncertain


@dataclass
class BrokerAccount:
    currency: str
    cash: Decimal
    positions: dict[str, Position]
    open_orders: list[dict] = field(default_factory=list)
    margin_enabled: bool = False
    raw: dict = field(default_factory=dict)


@dataclass
class BrokerOrder:
    client_order_id: str
    broker_order_id: str | None
    status: str  # SUBMITTED | PARTIALLY_FILLED | FILLED | CANCELED | REJECTED
    filled_qty: Decimal = Decimal(0)
    avg_fill_price: Decimal | None = None
    commission: Decimal = Decimal(0)
    reason: str = ""


class Broker(abc.ABC):
    name: str = "base"
    is_live: bool = False

    @abc.abstractmethod
    def get_account(self) -> BrokerAccount: ...

    @abc.abstractmethod
    def submit_order(self, client_order_id: str, intent: OrderIntent) -> BrokerOrder: ...

    @abc.abstractmethod
    def get_order(self, client_order_id: str) -> BrokerOrder | None: ...

    @abc.abstractmethod
    def cancel_order(self, client_order_id: str) -> None: ...

    def cancel_all_open(self) -> int:
        n = 0
        for o in self.get_account().open_orders:
            if o.get("client_order_id"):
                self.cancel_order(o["client_order_id"])
                n += 1
        return n

    # -- stop-loss ochronny (podciąganie za zyskiem) ---------------------------
    def protective_stop(self, symbol: str) -> dict | None:
        """{"id", "stop": Decimal, "qty": Decimal} aktywnego stop-lossa sprzedaży albo None (nieobsługiwane)."""
        return None

    def move_stop(self, stop_id: str, new_stop: Decimal) -> None:
        raise BrokerError("Przestawianie stop-lossa nieobsługiwane u tego brokera")

    def get_fills(self, start: dt.date, end: dt.date) -> list:
        """Wszystkie wykonania (także stop-loss/take-profit u brokera) jako lista audit.tax.Fill."""
        raise BrokerError("Historia transakcji nieobsługiwana u tego brokera")

    def get_dividends(self, start: dt.date, end: dt.date) -> list:
        """Dywidendy jako lista audit.tax.Dividend (brutto i podatek pobrany u źródła)."""
        raise BrokerError("Historia dywidend nieobsługiwana u tego brokera")

    def healthcheck(self) -> bool:
        try:
            self.get_account()
            return True
        except Exception:
            return False


def describe_error(e: BaseException) -> str:
    """Opis błędu do panelu: treść BrokerError (pisana przez nas, bez sekretów), dla innych tylko typ."""
    return str(e)[:200] if isinstance(e, BrokerError) and str(e) else type(e).__name__
