"""Deterministyczny silnik ryzyka (pre-trade).

Działa CAŁKOWICIE poza modelem AI: dostaje intencję zlecenia, stan rachunku,
notowanie i limity — zwraca decyzję. Żaden agent nie może go wyłączyć;
OMS (execution/oms.py) wywołuje go bezwarunkowo tuż przed wysłaniem zlecenia.
Prawo weta Risk Managera jest tu zaimplementowane w kodzie.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from ..domain import AccountSnapshot, CostEstimate, Instrument, OrderIntent, OrderType, Quote, Side
from .limits import ALLOWED_ASSET_CLASSES, ASSET_GROUPS, FORBIDDEN_ASSET_CLASSES, RiskLimits


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class RiskDecision:
    approved: bool
    checks: list[Check] = field(default_factory=list)
    halt_trading: bool = False  # naruszenie wymagające wstrzymania całego handlu
    halt_reason: str = ""

    @property
    def violations(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]

    def to_dict(self) -> dict:
        return {
            "approved": self.approved,
            "halt_trading": self.halt_trading,
            "halt_reason": self.halt_reason,
            "checks": [c.__dict__ for c in self.checks],
        }


def _pct(a: Decimal, b: Decimal) -> float:
    return float(a / b) if b else 0.0


class RiskEngine:
    def __init__(self, limits: RiskLimits, universe: dict[str, Instrument]):
        self.limits = limits
        self.universe = universe

    # --- kontrola stanu globalnego (wywoływana też przez watchdog) -------------
    def portfolio_state_checks(self, acct: AccountSnapshot, now: dt.datetime) -> list[Check]:
        L = self.limits
        eq = acct.equity
        checks = []
        age = (now - acct.ts).total_seconds()
        checks.append(Check("account_state_fresh", age <= L.data.max_account_state_age_seconds,
                            f"wiek stanu rachunku {age:.0f}s (limit {L.data.max_account_state_age_seconds}s)"))
        checks.append(Check("no_margin", not acct.margin_enabled and acct.cash >= 0,
                            "rachunek bez dźwigni i bez ujemnej gotówki"))
        dl = 1 - _pct(eq, acct.equity_start_of_day)
        checks.append(Check("daily_loss", dl < L.loss.max_daily_loss_pct,
                            f"strata dzienna {dl:.2%} (limit {L.loss.max_daily_loss_pct:.2%})"))
        wl = 1 - _pct(eq, acct.equity_start_of_week)
        checks.append(Check("weekly_loss", wl < L.loss.max_weekly_loss_pct,
                            f"strata tygodniowa {wl:.2%} (limit {L.loss.max_weekly_loss_pct:.2%})"))
        dd = 1 - _pct(eq, acct.equity_peak)
        checks.append(Check("max_drawdown", dd < L.loss.max_drawdown_pct,
                            f"obsunięcie {dd:.2%} (limit {L.loss.max_drawdown_pct:.2%})"))
        return checks

    # --- kontrola pojedynczego zlecenia ---------------------------------------
    def evaluate(
        self,
        intent: OrderIntent,
        acct: AccountSnapshot,
        quote: Quote | None,
        costs: CostEstimate,
        now: dt.datetime,
    ) -> RiskDecision:
        L = self.limits
        c: list[Check] = []
        add = lambda name, ok, detail: c.append(Check(name, bool(ok), detail))  # noqa: E731

        inst = self.universe.get(intent.symbol)
        add("instrument_in_universe", inst is not None, f"{intent.symbol} w zatwierdzonym uniwersum")
        asset_class = inst.asset_class if inst else intent.asset_class
        add("asset_class_allowed",
            asset_class in ALLOWED_ASSET_CLASSES and asset_class not in FORBIDDEN_ASSET_CLASSES,
            f"klasa aktywów {asset_class} (zakaz: krypto, opcje, futures, CFD)")
        add("no_leverage", intent.leverage == 1, "brak dźwigni")
        if inst:
            add("currency_match", intent.currency == inst.currency,
                f"waluta zlecenia {intent.currency} = waluta instrumentu {inst.currency}")
        add("order_type_allowed", intent.order_type.value in L.orders.allowed_order_types,
            f"typ zlecenia {intent.order_type.value} (dozwolone: {', '.join(L.orders.allowed_order_types)})")

        # Ilość i cena
        q_ok = intent.quantity > 0 and intent.quantity == intent.quantity.quantize(Decimal("0.000001"))
        add("quantity_valid", q_ok, f"ilość {intent.quantity}")

        fresh = quote is not None and (now - quote.ts).total_seconds() <= L.data.max_quote_age_seconds
        add("quote_fresh", fresh,
            "notowanie aktualne" if fresh else "brak aktualnego notowania — handel wstrzymany")
        if quote is None:
            return self._finish(c, halt=True, reason="Brak danych rynkowych")
        if quote.currency != intent.currency:
            add("quote_currency", False, f"waluta notowania {quote.currency} ≠ {intent.currency}")

        px = intent.limit_price or quote.price
        if intent.limit_price is not None:
            dev = abs(float(intent.limit_price / quote.price) - 1)
            add("price_sanity", dev <= L.orders.max_price_deviation_pct,
                f"limit {intent.limit_price} vs kurs {quote.price}: odchylenie {dev:.2%}")
        notional = intent.quantity * px
        if intent.intended_notional > 0:
            mismatch = abs(float(notional / intent.intended_notional) - 1)
            add("notional_consistency", mismatch <= L.orders.max_notional_mismatch_pct,
                f"ilość×cena={notional:.2f} vs zamierzone {intent.intended_notional:.2f} ({mismatch:.2%})")

        add("max_order_value", notional <= Decimal(str(L.orders.max_order_value)),
            f"wartość zlecenia {notional:.2f} (limit {L.orders.max_order_value})")
        add("trades_per_day", acct.trades_today < L.orders.max_trades_per_day,
            f"transakcje dziś {acct.trades_today} (limit {L.orders.max_trades_per_day})")
        if quote.avg_daily_volume:
            adv_pct = float(intent.quantity / quote.avg_daily_volume)
            add("liquidity", adv_pct <= L.orders.max_order_pct_of_adv,
                f"{adv_pct:.4%} średniego obrotu (limit {L.orders.max_order_pct_of_adv:.2%})")

        dup = [o for o in acct.open_orders if o.get("symbol") == intent.symbol and o.get("side") == intent.side.value]
        add("no_duplicate_open_order", not dup, "brak otwartego zlecenia w tym samym kierunku")

        # Koszty
        if notional > 0:
            add("commission_limit", _pct(costs.commission, notional) <= L.costs.max_commission_pct,
                f"prowizja {costs.commission:.2f} = {_pct(costs.commission, notional):.3%}")
            add("fx_cost_limit", _pct(costs.fx_cost, notional) <= L.costs.max_fx_cost_pct,
                f"koszt FX {costs.fx_cost:.2f} = {_pct(costs.fx_cost, notional):.3%}")
            add("total_cost_limit", _pct(costs.total, notional) <= L.costs.max_total_cost_pct,
                f"łączne koszty {_pct(costs.total, notional):.3%} (limit {L.costs.max_total_cost_pct:.2%})")

        eq = acct.equity
        held = acct.positions.get(intent.symbol)
        state_checks = self.portfolio_state_checks(acct, now)

        if intent.side == Side.SELL:
            held_qty = held.quantity if held else Decimal(0)
            add("no_short_selling", intent.quantity <= held_qty,
                f"sprzedaż {intent.quantity} ≤ posiadane {held_qty}")
            # Sprzedaż zmniejsza ryzyko — dopuszczalna mimo przekroczenia limitów strat,
            # ale wymaga świeżego stanu rachunku.
            c.extend(x for x in state_checks if x.name in ("account_state_fresh", "no_margin"))
        else:
            c.extend(state_checks)
            pos_after = (held.market_value if held else Decimal(0)) + notional
            add("max_position_pct", _pct(pos_after, eq) <= L.exposure.max_position_pct,
                f"pozycja po transakcji {_pct(pos_after, eq):.2%} portfela (limit {L.exposure.max_position_pct:.0%})")
            sector = inst.sector if inst else ""
            sec_val = sum((p.market_value for p in acct.positions.values() if p.sector == sector), Decimal(0))
            add("max_sector_pct", _pct(sec_val + notional, eq) <= L.exposure.max_sector_pct,
                f"sektor {sector or '?'} po transakcji {_pct(sec_val + notional, eq):.2%} (limit {L.exposure.max_sector_pct:.0%})")
            if sector in ASSET_GROUPS:
                cap = getattr(L.exposure, ASSET_GROUPS[sector])
                add("asset_group_limit", _pct(sec_val + notional, eq) <= cap,
                    f"grupa {sector} po transakcji {_pct(sec_val + notional, eq):.2%} (limit {cap:.0%})")
            n_pos = len(acct.positions) + (0 if held else 1)
            add("max_positions", n_pos <= L.exposure.max_positions, f"liczba pozycji {n_pos}")
            cash_after = acct.cash - notional - costs.commission - costs.fx_cost
            add("cash_available", cash_after >= 0, f"gotówka po transakcji {cash_after:.2f} (bez kredytu)")
            add("min_cash_reserve", _pct(cash_after, eq) >= L.capital.min_cash_reserve_pct,
                f"rezerwa gotówki {_pct(cash_after, eq):.2%} (min {L.capital.min_cash_reserve_pct:.0%})")
            add("max_investable_capital",
                acct.invested + notional <= Decimal(str(L.capital.max_investable_capital)),
                f"zainwestowane po transakcji {acct.invested + notional:.2f} (limit {L.capital.max_investable_capital})")
            if L.exits.require_stop_loss:
                add("stop_loss_present", intent.stop_loss is not None, "wymagany stop-loss")
            if intent.stop_loss is not None:
                sl_dist = float(1 - intent.stop_loss / px)
                add("stop_loss_sane", 0 < sl_dist <= L.exits.max_stop_loss_pct,
                    f"stop-loss {sl_dist:.2%} poniżej ceny (maks {L.exits.max_stop_loss_pct:.0%})")
            if intent.take_profit is not None:
                add("take_profit_sane", intent.take_profit > px, "take-profit powyżej ceny wejścia")

        halt_names = {"daily_loss", "weekly_loss", "max_drawdown", "no_margin", "account_state_fresh", "quote_fresh"}
        halt = [x for x in c if not x.ok and x.name in halt_names]
        return self._finish(c, halt=bool(halt), reason="; ".join(x.detail for x in halt))

    @staticmethod
    def _finish(checks: list[Check], halt: bool, reason: str) -> RiskDecision:
        return RiskDecision(approved=all(x.ok for x in checks) and not halt, checks=checks,
                            halt_trading=halt, halt_reason=reason)


def estimate_costs(
    broker: str,
    notional: Decimal,
    quantity: Decimal,
    quote: Quote,
    needs_fx: bool,
    limit_price: Decimal | None = None,
) -> CostEstimate:
    """Konserwatywny szacunek kosztów (prowizja, FX, połowa spreadu).

    Wartości tabelaryczne — patrz docs/02-porownanie-brokerow.md; aktualizować
    po zmianie cennika brokera.
    """
    if broker == "ibkr":
        # IBKR Pro Fixed (akcje US): 0,005 USD/akcję, min 1 USD, maks 1% wartości.
        comm = min(max(Decimal("0.005") * quantity, Decimal(1)), notional * Decimal("0.01"))
        fx = (max(notional * Decimal("0.00002"), Decimal(2))) if needs_fx else Decimal(0)
    elif broker == "alpaca":
        comm = Decimal(0)
        fx = notional * Decimal("0.0025") if needs_fx else Decimal(0)  # do weryfikacji
    else:  # paper — modelujemy koszty jak IBKR, żeby wyniki były realistyczne
        comm = min(max(Decimal("0.005") * quantity, Decimal(1)), notional * Decimal("0.01"))
        fx = (max(notional * Decimal("0.00002"), Decimal(2))) if needs_fx else Decimal(0)
    half = Decimal(str(quote.spread_pct / 2))
    if limit_price is not None and quote.price:
        # Zlecenie z limitem nie zapłaci więcej niż limit: koszt „przejścia przez spread” jest
        # ograniczony odległością limitu od ostatniej transakcji. Ważne przy darmowym feedzie IEX,
        # którego kwotowania bywają chwilowo bardzo szerokie (np. 6% na Visie) i nie są ceną rynku.
        half = min(half, abs(limit_price - quote.price) / quote.price)
    spread = notional * half
    return CostEstimate(commission=comm.quantize(Decimal("0.01")), fx_cost=fx.quantize(Decimal("0.01")),
                        spread_cost=spread.quantize(Decimal("0.01")))


def is_market_order(intent: OrderIntent) -> bool:
    return intent.order_type == OrderType.MARKET
