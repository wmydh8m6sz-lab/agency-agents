"""Dostawcy danych rynkowych.

- AlpacaDataProvider: notowania i świece z Alpaca Market Data (darmowy feed IEX
  dostępny z kluczem paper). Rekomendowany dla trybu PAPER.
- StaticQuoteProvider: notowania wstrzykiwane ręcznie (testy, symulacja).
- Wszystkie notowania niosą znacznik czasu — silnik ryzyka odrzuca nieaktualne.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Protocol

import httpx
import pandas as pd

from ..domain import Quote


class QuoteProvider(Protocol):
    def get_quote(self, symbol: str) -> Quote | None: ...


class HistoryProvider(Protocol):
    def get_daily_bars(self, symbol: str, start: dt.date, end: dt.date | None = None) -> pd.DataFrame: ...


class DataError(Exception):
    pass


class StaticQuoteProvider:
    def __init__(self, currency: str = "USD"):
        self.currency = currency
        self._q: dict[str, Quote] = {}

    def set(self, symbol: str, price: float | Decimal, ts: dt.datetime | None = None,
            adv: float | None = 5_000_000, spread_pct: float = 0.0004) -> None:
        p = Decimal(str(price))
        half = p * Decimal(str(spread_pct / 2))
        self._q[symbol] = Quote(symbol, p, ts or dt.datetime.now(dt.UTC), self.currency,
                                bid=p - half, ask=p + half,
                                avg_daily_volume=Decimal(str(adv)) if adv else None)

    def get_quote(self, symbol: str) -> Quote | None:
        return self._q.get(symbol)


class AlpacaDataProvider:
    """Alpaca Market Data API v2 (REST). Klucze tylko z magazynu sekretów."""

    BASE = "https://data.alpaca.markets"

    def __init__(self, key_id: str, secret: str, feed: str = "iex", timeout: float = 10.0):
        self._client = httpx.Client(
            base_url=self.BASE, timeout=timeout,
            headers={"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret},
        )
        self.feed = feed
        self._adv_cache: dict[str, tuple[dt.date, Decimal]] = {}

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = self._client.get(path, params=params)
        except httpx.HTTPError as e:
            raise DataError(f"Alpaca data: błąd sieci {type(e).__name__}") from e
        if r.status_code != 200:
            raise DataError(f"Alpaca data: HTTP {r.status_code}")
        return r.json()

    def get_quote(self, symbol: str) -> Quote | None:
        try:
            d = self._get(f"/v2/stocks/{symbol}/snapshot", {"feed": self.feed})
        except DataError:
            return None
        trade = d.get("latestTrade") or {}
        q = d.get("latestQuote") or {}
        if not trade.get("p"):
            return None
        ts = pd.Timestamp(trade["t"]).to_pydatetime()
        return Quote(symbol, Decimal(str(trade["p"])), ts, "USD",
                     bid=Decimal(str(q["bp"])) if q.get("bp") else None,
                     ask=Decimal(str(q["ap"])) if q.get("ap") else None,
                     avg_daily_volume=self._adv(symbol))

    def _adv(self, symbol: str) -> Decimal | None:
        today = dt.date.today()
        c = self._adv_cache.get(symbol)
        if c and c[0] == today:
            return c[1]
        try:
            df = self.get_daily_bars(symbol, today - dt.timedelta(days=45))
        except DataError:
            return None
        if df.empty:
            return None
        # Uwaga: feed IEX to ~2-3% wolumenu rynku — ADV jest tu zaniżony, co czyni limit płynności konserwatywnym.
        adv = Decimal(str(float(df["volume"].tail(20).mean())))
        self._adv_cache[symbol] = (today, adv)
        return adv

    def get_daily_bars(self, symbol: str, start: dt.date, end: dt.date | None = None) -> pd.DataFrame:
        params = {"timeframe": "1Day", "start": start.isoformat(), "adjustment": "all",
                  "feed": self.feed, "limit": 10000}
        if end:
            params["end"] = end.isoformat()
        rows, token = [], None
        while True:
            if token:
                params["page_token"] = token
            d = self._get(f"/v2/stocks/{symbol}/bars", params)
            rows += d.get("bars") or []
            token = d.get("next_page_token")
            if not token:
                break
        if not rows:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        df = pd.DataFrame(rows).rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        df.index = pd.to_datetime(df["t"]).dt.tz_convert(None).dt.normalize()
        return df[["open", "high", "low", "close", "volume"]]
