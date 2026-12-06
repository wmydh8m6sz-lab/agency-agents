"""Fabryka brokera i dostawców danych — jedyne miejsce decydujące o paper vs live."""

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy.orm import Session

from ..config import Environment, Settings, TradingMode
from ..data.providers import AlpacaDataProvider, QuoteProvider, StaticQuoteProvider
from ..risk.service import load_universe
from .base import Broker, BrokerError


def bound_session(s: Session):
    """Fabryka sesji zwracająca TĘ SAMĄ sesję (bez zamykania) — wspólna transakcja z wywołującym."""

    @contextmanager
    def _f():
        yield s

    return _f


def make_quotes(settings: Settings) -> QuoteProvider:
    if settings.demo_data:
        from ..data.demo import DemoQuotes

        return DemoQuotes()
    key, sec = settings.secret("ALPACA_API_KEY"), settings.secret("ALPACA_API_SECRET")
    if key and sec:
        return AlpacaDataProvider(key, sec)
    return StaticQuoteProvider(settings.base_currency)  # brak źródła danych ⇒ brak notowań ⇒ brak handlu


def make_broker(settings: Settings, s: Session, mode: TradingMode, quotes: QuoteProvider) -> Broker:
    sectors = {k: v.sector for k, v in load_universe(settings.universe_file).items()}
    live = mode.is_live
    if live and (settings.env != Environment.PROD or not settings.live_trading_enabled):
        raise BrokerError("Konfiguracja serwera nie pozwala na handel rzeczywisty.")
    if settings.broker == "paper":
        from .paper import PaperBroker

        return PaperBroker(bound_session(s), quotes, currency=settings.base_currency, sectors=sectors)
    if settings.broker == "alpaca":
        from .alpaca import AlpacaBroker

        prefix = "ALPACA_LIVE" if live else "ALPACA"
        key, sec = settings.secret(f"{prefix}_API_KEY"), settings.secret(f"{prefix}_API_SECRET")
        if not key or not sec:
            raise BrokerError(f"Brak kluczy {prefix}_API_KEY/{prefix}_API_SECRET w magazynie sekretów.")
        return AlpacaBroker(key, sec, is_live=live, sectors=sectors)
    if settings.broker == "ibkr":
        import os

        from .ibkr import LIVE_PORT, PAPER_PORT, IBKRBroker

        return IBKRBroker(host=os.environ.get("IBKR_HOST", "ib-gateway"), port=LIVE_PORT if live else PAPER_PORT,
                          is_live=live, account=settings.secret("IBKR_ACCOUNT_ID"), sectors=sectors)
    raise BrokerError(f"Nieznany broker {settings.broker}")
