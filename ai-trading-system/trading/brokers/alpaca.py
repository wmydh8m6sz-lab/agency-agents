"""Adapter Alpaca Trading API v2 (REST) — konto paper lub rzeczywiste.

Bezpieczeństwo:
- URL rzeczywisty jest używany WYŁĄCZNIE, gdy is_live=True, a fabryka brokerów
  pozwala na to tylko w ATS_ENV=prod z włączonym handlem rzeczywistym.
- `harden_account()` ustawia po stronie brokera: no_shorting=true i
  max_margin_multiplier=1 (rachunek bez dźwigni), jako druga linia obrony.
- Nie implementujemy endpointów transferów/ACH/krypto/opcji.
- Ponowienia POST /v2/orders są bezpieczne dzięki client_order_id — Alpaca
  odrzuca duplikat (HTTP 422), a OMS sprawdza wtedy status po tym kluczu.
"""

from __future__ import annotations

import time
from decimal import Decimal

import httpx

from ..domain import OrderIntent, OrderType, Position, Side
from .base import Broker, BrokerAccount, BrokerError, BrokerOrder

PAPER_URL = "https://paper-api.alpaca.markets"
LIVE_URL = "https://api.alpaca.markets"

_STATUS = {
    "new": "SUBMITTED", "accepted": "SUBMITTED", "pending_new": "SUBMITTED", "accepted_for_bidding": "SUBMITTED",
    "partially_filled": "PARTIALLY_FILLED", "filled": "FILLED", "done_for_day": "SUBMITTED",
    "canceled": "CANCELED", "expired": "CANCELED", "replaced": "CANCELED", "pending_cancel": "SUBMITTED",
    "rejected": "REJECTED", "suspended": "REJECTED", "stopped": "SUBMITTED", "calculated": "SUBMITTED",
    "held": "SUBMITTED", "pending_replace": "SUBMITTED",
}


class AlpacaBroker(Broker):
    name = "alpaca"

    def __init__(self, key_id: str, secret: str, is_live: bool = False, sectors: dict[str, str] | None = None,
                 timeout: float = 10.0, transport: httpx.BaseTransport | None = None):
        # Klucze Alpaca: paper zaczynają się od "PK", rzeczywiste od "AK". Klucz z niewłaściwego
        # środowiska w złym miejscu to błąd konfiguracji — odmawiamy zamiast „próbować”.
        if not is_live and key_id.startswith("AK"):
            raise BrokerError("Klucz Alpaca wygląda na klucz RZECZYWISTY (AK…) — w trybie paper dozwolone tylko klucze PK…")
        if is_live and key_id.startswith("PK"):
            raise BrokerError("Klucz Alpaca wygląda na klucz PAPER (PK…) — tryb rzeczywisty wymaga klucza AK…")
        self.is_live = is_live
        self.sectors = sectors or {}
        self._c = httpx.Client(
            base_url=LIVE_URL if is_live else PAPER_URL, timeout=timeout,
            headers={"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}, transport=transport,
        )

    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = self._c.request(method, path, **kw)
        except httpx.TimeoutException as e:
            # Po wysłaniu POST nie wiemy, czy zlecenie dotarło → "uncertain".
            raise BrokerError(f"Alpaca timeout ({method} {path})", retryable=method == "GET",
                              uncertain=method != "GET") from e
        except httpx.HTTPError as e:
            raise BrokerError(f"Alpaca błąd sieci: {type(e).__name__}", retryable=True,
                              uncertain=method != "GET") from e
        if r.status_code == 429 or r.status_code >= 500:
            raise BrokerError(f"Alpaca HTTP {r.status_code}", retryable=True, uncertain=method != "GET")
        return r

    def harden_account(self) -> dict:
        r = self._req("PATCH", "/v2/account/configurations",
                      json={"no_shorting": True, "max_margin_multiplier": "1"})
        if r.status_code != 200:
            raise BrokerError(f"Nie udało się zabezpieczyć konfiguracji rachunku: HTTP {r.status_code}")
        return r.json()

    def _margin_enabled(self, acct: dict) -> bool:
        """Konto paper Alpaca ma klasyfikację marżową (multiplier 2/4) nawet po wyłączeniu dźwigni;
        decyduje ustawienie max_margin_multiplier=1. Gdy go brak — ustawiamy je (tylko zaostrza)."""
        if str(acct.get("multiplier", "1")) == "1":
            return False
        r = self._req("GET", "/v2/account/configurations")
        cfg = r.json() if r.status_code == 200 else {}
        if str(cfg.get("max_margin_multiplier")) != "1":
            try:
                cfg = self.harden_account()
            except BrokerError:
                return True
        return str(cfg.get("max_margin_multiplier")) != "1"

    def get_account(self) -> BrokerAccount:
        a = self._req("GET", "/v2/account")
        if a.status_code != 200:
            raise BrokerError(f"Alpaca /account HTTP {a.status_code}")
        acct = a.json()
        if acct.get("trading_blocked") or acct.get("account_blocked"):
            raise BrokerError("Rachunek zablokowany po stronie brokera")
        pos = self._req("GET", "/v2/positions").json()
        orders = self._req("GET", "/v2/orders", params={"status": "open", "limit": 500}).json()
        positions = {}
        for p in pos:
            if p.get("asset_class") != "us_equity" or p.get("side") != "long":
                # Pozycja niedozwolona (np. short/krypto) — sygnał niepewnego stanu.
                raise BrokerError(f"Niedozwolona pozycja na rachunku: {p.get('symbol')} {p.get('side')}")
            positions[p["symbol"]] = Position(p["symbol"], Decimal(p["qty"]), Decimal(p["avg_entry_price"]),
                                              Decimal(p["current_price"]), "USD", self.sectors.get(p["symbol"], ""))
        return BrokerAccount(
            currency=acct.get("currency", "USD"),
            cash=Decimal(acct["cash"]),
            positions=positions,
            open_orders=[{"client_order_id": o["client_order_id"], "symbol": o["symbol"],
                          "side": o["side"].upper(), "qty": o["qty"], "type": o["type"]} for o in orders],
            margin_enabled=self._margin_enabled(acct),
            raw={"status": acct.get("status"), "pattern_day_trader": acct.get("pattern_day_trader")},
        )

    def submit_order(self, client_order_id: str, intent: OrderIntent) -> BrokerOrder:
        body: dict = {
            "symbol": intent.symbol,
            "qty": str(intent.quantity),
            "side": intent.side.value.lower(),
            "type": intent.order_type.value,
            "time_in_force": "day",
            "client_order_id": client_order_id,
        }
        if intent.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT):
            body["limit_price"] = str(intent.limit_price)
        if intent.order_type in (OrderType.STOP, OrderType.STOP_LIMIT):
            body["stop_price"] = str(intent.stop_loss)
        if intent.side == Side.BUY and intent.stop_loss is not None and intent.order_type == OrderType.LIMIT:
            body["time_in_force"] = "gtc"
            if intent.take_profit is not None:
                body["order_class"] = "bracket"
                body["take_profit"] = {"limit_price": str(intent.take_profit)}
            else:
                body["order_class"] = "oto"
            body["stop_loss"] = {"stop_price": str(intent.stop_loss)}
        r = self._req("POST", "/v2/orders", json=body)
        if r.status_code == 422 and "client_order_id" in r.text:
            existing = self.get_order(client_order_id)
            if existing:
                return existing
        if r.status_code not in (200, 201):
            return BrokerOrder(client_order_id, None, "REJECTED", reason=f"HTTP {r.status_code}: {r.text[:200]}")
        return self._parse(r.json())

    def _parse(self, o: dict) -> BrokerOrder:
        return BrokerOrder(
            client_order_id=o["client_order_id"], broker_order_id=o["id"],
            status=_STATUS.get(o["status"], "SUBMITTED"),
            filled_qty=Decimal(o.get("filled_qty") or "0"),
            avg_fill_price=Decimal(o["filled_avg_price"]) if o.get("filled_avg_price") else None,
            commission=Decimal(str(o.get("commission") or "0")),
        )

    def get_fills(self, start, end) -> list:
        import datetime as dt

        from ..audit.tax import Fill

        out, token = [], None
        for _ in range(200):  # maks. 20 000 wykonań
            params = {"after": f"{start - dt.timedelta(days=1)}T23:59:59Z", "until": f"{end}T23:59:59Z",
                      "direction": "asc", "page_size": 100, **({"page_token": token} if token else {})}
            r = self._req("GET", "/v2/account/activities/FILL", params=params)
            if r.status_code != 200:
                raise BrokerError(f"Alpaca activities HTTP {r.status_code}", retryable=True)
            page = r.json()
            for a in page:
                ts = dt.datetime.fromisoformat(a["transaction_time"].replace("Z", "+00:00"))
                out.append(Fill(ts, a["symbol"], "BUY" if a["side"] == "buy" else "SELL",
                                Decimal(a["qty"]), Decimal(a["price"]), Decimal(0), "USD"))
            if len(page) < 100:
                return out
            token = page[-1]["id"]
        raise BrokerError("Alpaca activities: zbyt wiele stron")

    def get_dividends(self, start, end) -> list:
        """DIV = dywidenda, DIVNRA = podatek u źródła dla nierezydenta (kwota ujemna). Łączone po (spółka, dzień)."""
        import datetime as dt

        from ..audit.tax import Dividend

        agg: dict[tuple[str, str], list[Decimal]] = {}
        token = None
        for _ in range(100):
            params = {"activity_types": "DIV,DIVNRA", "after": f"{start - dt.timedelta(days=1)}",
                      "until": f"{end}", "direction": "asc", "page_size": 100, **({"page_token": token} if token else {})}
            r = self._req("GET", "/v2/account/activities", params=params)
            if r.status_code != 200:
                raise BrokerError(f"Alpaca activities HTTP {r.status_code}", retryable=True)
            page = r.json()
            for a in page:
                key = (a.get("symbol", "?"), a.get("date", "")[:10])
                v = agg.setdefault(key, [Decimal(0), Decimal(0)])
                amt = Decimal(str(a.get("net_amount", "0")))
                if a.get("activity_type") == "DIVNRA":
                    v[1] += -amt
                else:
                    v[0] += amt
            if len(page) < 100:
                break
            token = page[-1]["id"]
        return [Dividend(dt.date.fromisoformat(d), sym, g, w) for (sym, d), (g, w) in agg.items() if d]

    def protective_stop(self, symbol: str) -> dict | None:
        r = self._req("GET", "/v2/orders", params={"status": "open", "symbols": symbol, "nested": "true", "limit": 100})
        if r.status_code != 200:
            raise BrokerError(f"Alpaca orders HTTP {r.status_code}", retryable=True)
        for o in r.json():
            for x in [o, *(o.get("legs") or [])]:
                if (x.get("type") == "stop" and x.get("side") == "sell" and x.get("stop_price")
                        and x.get("status") in ("new", "held", "accepted", "pending_new")):
                    return {"id": x["id"], "stop": Decimal(x["stop_price"]), "qty": Decimal(x["qty"])}
        return None

    def move_stop(self, stop_id: str, new_stop: Decimal) -> None:
        r = self._req("PATCH", f"/v2/orders/{stop_id}", json={"stop_price": str(new_stop)})
        if r.status_code != 200:
            raise BrokerError(f"Alpaca: przestawienie stop-lossa odrzucone (HTTP {r.status_code}: {r.text[:150]})")

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        r = self._req("GET", "/v2/orders:by_client_order_id", params={"client_order_id": client_order_id})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise BrokerError(f"Alpaca get_order HTTP {r.status_code}", retryable=True)
        return self._parse(r.json())

    def cancel_order(self, client_order_id: str, wait_s: float = 5.0) -> None:
        """Anuluje i czeka na potwierdzenie (Alpaca anuluje asynchronicznie — bez czekania
        kolejne zlecenie SELL zostałoby odrzucone, bo ilość jest zablokowana przez stop-loss)."""
        o = self.get_order(client_order_id)
        if not (o and o.broker_order_id and o.status in ("SUBMITTED", "PARTIALLY_FILLED")):
            return
        r = self._req("DELETE", f"/v2/orders/{o.broker_order_id}")
        if r.status_code not in (200, 204, 422):  # 422: zlecenie już nieanulowalne (np. wypełnione)
            raise BrokerError(f"Alpaca cancel HTTP {r.status_code}", retryable=True)
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            cur = self.get_order(client_order_id)
            if cur is None or cur.status not in ("SUBMITTED", "PARTIALLY_FILLED"):
                return
            time.sleep(0.25)
        raise BrokerError(f"Anulowanie {client_order_id} niepotwierdzone w {wait_s:.0f} s", uncertain=True)
