"""Limity ryzyka: sufity z pliku YAML + aktywne wartości z panelu.

Zasada: aktywny limit nigdy nie może być luźniejszy niż sufit z pliku.
Wartości z panelu są przycinane (clamp) do sufitów przy KAŻDYM odczycie,
więc nawet ręczna modyfikacja bazy danych nie pozwala ominąć sufitu.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

# Twarde zakazy — stałe w kodzie, NIE w konfiguracji. Ich zmiana wymaga
# zmiany kodu, przeglądu i ponownego wdrożenia — nie da się ich wyłączyć z panelu
# ani przez agenta.
HARD_PROHIBITIONS: dict[str, str] = {
    "leverage": "Dźwignia finansowa / margin",
    "cfd": "Kontrakty CFD",
    "futures": "Kontrakty terminowe",
    "options": "Opcje",
    "short": "Krótka sprzedaż",
    "crypto": "Kryptowaluty",
    "capital_increase": "Automatyczne zwiększanie dostępnego kapitału",
    "withdrawals": "Wypłaty i transfery środków",
}
ALLOWED_ASSET_CLASSES = frozenset({"us_equity", "eu_equity", "pl_equity", "etf_ucits", "etf"})
# Sektor w uniwersum → klucz limitu grupy (ExposureLimits). Jedna pozycja złota/obligacji
# jest dodatkowo ograniczona przez max_position_pct jak każda inna.
ASSET_GROUPS = {"Gold": "max_gold_pct", "Bonds": "max_bonds_pct"}
FORBIDDEN_ASSET_CLASSES = frozenset({"crypto", "option", "future", "cfd", "forex", "warrant", "leveraged_etf"})


class CapitalLimits(BaseModel):
    max_investable_capital: float = Field(gt=0)
    min_cash_reserve_pct: float = Field(ge=0, le=1)


class OrderLimits(BaseModel):
    max_order_value: float = Field(gt=0)
    max_trades_per_day: int = Field(ge=0)
    max_order_pct_of_adv: float = Field(gt=0, le=1)
    max_price_deviation_pct: float = Field(gt=0, le=0.2)
    max_notional_mismatch_pct: float = Field(gt=0, le=0.1)
    allowed_order_types: list[str]


class CostLimits(BaseModel):
    max_commission_pct: float = Field(ge=0)
    max_fx_cost_pct: float = Field(ge=0)
    max_total_cost_pct: float = Field(ge=0)


class ExposureLimits(BaseModel):
    max_position_pct: float = Field(gt=0, le=1)
    max_sector_pct: float = Field(gt=0, le=1)
    max_positions: int = Field(ge=1)
    # Grupy aktywów spoza akcji (rozpoznawane po sektorze z uniwersum): sufity łącznego udziału.
    max_gold_pct: float = Field(0.10, gt=0, le=1)
    max_bonds_pct: float = Field(0.30, gt=0, le=1)


class LossLimits(BaseModel):
    max_daily_loss_pct: float = Field(gt=0, le=1)
    max_weekly_loss_pct: float = Field(gt=0, le=1)
    max_drawdown_pct: float = Field(gt=0, le=1)


class ExitRules(BaseModel):
    require_stop_loss: bool = True
    default_stop_loss_pct: float = Field(gt=0, le=0.5)
    max_stop_loss_pct: float = Field(gt=0, le=0.5)
    default_take_profit_pct: float = Field(gt=0)


class DataLimits(BaseModel):
    max_quote_age_seconds: int = Field(gt=0)
    max_account_state_age_seconds: int = Field(gt=0)


class ApprovalRules(BaseModel):
    proposal_ttl_minutes: int = Field(gt=0)
    live_limit_loosening_cooldown_hours: int = Field(ge=0)


class RiskLimits(BaseModel):
    version: int = 1
    base_currency: str = "USD"
    capital: CapitalLimits
    orders: OrderLimits
    costs: CostLimits
    exposure: ExposureLimits
    loss: LossLimits
    exits: ExitRules
    data: DataLimits
    approval: ApprovalRules

    def flat(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for sec, model in self.model_dump().items():
            if isinstance(model, dict):
                for k, v in model.items():
                    out[f"{sec}.{k}"] = v
        return out


# Kierunek "zaostrzenia": -1 = mniejsza wartość jest bezpieczniejsza, +1 = większa.
_TIGHTER_IS_HIGHER = {"capital.min_cash_reserve_pct", "exits.require_stop_loss"}
_NOT_EDITABLE = {"orders.allowed_order_types", "data.max_account_state_age_seconds",
                 "approval.live_limit_loosening_cooldown_hours", "version", "base_currency"}


def load_ceilings(path: Path) -> RiskLimits:
    with path.open(encoding="utf-8") as f:
        return RiskLimits.model_validate(yaml.safe_load(f))


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_tighter_or_equal(key: str, new: Any, ceiling: Any) -> bool:
    if key in _TIGHTER_IS_HIGHER:
        return bool(new >= ceiling)
    return bool(new <= ceiling)


def apply_overrides(ceilings: RiskLimits, overrides: dict[str, Any] | None) -> tuple[RiskLimits, list[str]]:
    """Zwraca limity aktywne = sufity zaostrzone o nadpisania. Luźniejsze wartości są ignorowane."""
    data = ceilings.model_dump()
    ignored: list[str] = []
    for key, val in (overrides or {}).items():
        if key in _NOT_EDITABLE or "." not in key:
            ignored.append(key)
            continue
        sec, name = key.split(".", 1)
        if sec not in data or name not in data[sec]:
            ignored.append(key)
            continue
        ceil = data[sec][name]
        try:
            val = type(ceil)(val)
        except (TypeError, ValueError):
            ignored.append(key)
            continue
        if is_tighter_or_equal(key, val, ceil):
            data[sec][name] = val
        else:
            ignored.append(key)
    return RiskLimits.model_validate(data), ignored


def editable_keys(limits: RiskLimits) -> list[str]:
    return [k for k in limits.flat() if k not in _NOT_EDITABLE]
