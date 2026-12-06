"""Typy domenowe współdzielone przez ryzyko, brokerów i OMS."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


@dataclass(frozen=True)
class Instrument:
    symbol: str
    exchange: str
    currency: str
    asset_class: str
    sector: str = ""
    name: str = ""


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: Decimal
    ts: dt.datetime
    currency: str
    bid: Decimal | None = None
    ask: Decimal | None = None
    avg_daily_volume: Decimal | None = None  # w sztukach

    @property
    def spread_pct(self) -> float:
        if self.bid and self.ask and self.bid > 0:
            return float((self.ask - self.bid) / ((self.ask + self.bid) / 2))
        return 0.0005  # założenie konserwatywne dla płynnych akcji US


@dataclass
class Position:
    symbol: str
    quantity: Decimal
    avg_price: Decimal
    market_price: Decimal
    currency: str
    sector: str = ""

    @property
    def market_value(self) -> Decimal:
        return self.quantity * self.market_price

    @property
    def unrealized_pnl(self) -> Decimal:
        return (self.market_price - self.avg_price) * self.quantity


@dataclass
class AccountSnapshot:
    ts: dt.datetime
    currency: str
    cash: Decimal
    positions: dict[str, Position]
    equity_start_of_day: Decimal
    equity_start_of_week: Decimal
    equity_peak: Decimal
    trades_today: int = 0
    open_orders: list[dict] = field(default_factory=list)
    is_live: bool = False
    margin_enabled: bool = False

    @property
    def invested(self) -> Decimal:
        return sum((p.market_value for p in self.positions.values()), Decimal(0))

    @property
    def equity(self) -> Decimal:
        return self.cash + self.invested


@dataclass(frozen=True)
class OrderIntent:
    symbol: str
    side: Side
    quantity: Decimal
    order_type: OrderType
    limit_price: Decimal | None
    currency: str
    intended_notional: Decimal  # kwota, którą decyzja zamierzała zainwestować
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    proposal_id: int | None = None
    asset_class: str = "us_equity"
    leverage: Decimal = Decimal(1)

    def notional(self, ref_price: Decimal) -> Decimal:
        return self.quantity * (self.limit_price or ref_price)


@dataclass(frozen=True)
class CostEstimate:
    commission: Decimal
    fx_cost: Decimal
    spread_cost: Decimal

    @property
    def total(self) -> Decimal:
        return self.commission + self.fx_cost + self.spread_cost
