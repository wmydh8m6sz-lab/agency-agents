"""Adapter Alpaca na atrapie HTTP (httpx.MockTransport) — bez sieci i bez kluczy."""

import json
from decimal import Decimal

import httpx
import pytest

from trading.brokers.alpaca import PAPER_URL, AlpacaBroker
from trading.brokers.base import BrokerError
from trading.domain import OrderIntent, OrderType, Side


class FakeAlpaca:
    def __init__(self):
        self.orders: dict[str, dict] = {}
        self.posted: list[dict] = []
        self.cancel_after_polls = 1
        self.config = {"no_shorting": False, "max_margin_multiplier": "4"}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert str(req.url).startswith(PAPER_URL)
        p = req.url.path
        if req.method == "POST" and p == "/v2/orders":
            body = json.loads(req.content)
            self.posted.append(body)
            cid = body["client_order_id"]
            if cid in self.orders:
                return httpx.Response(422, json={"message": "client_order_id must be unique"})
            self.orders[cid] = {"id": f"id-{cid}", "client_order_id": cid, "status": "new", "filled_qty": "0",
                                "filled_avg_price": None, "symbol": body["symbol"], "side": body["side"]}
            return httpx.Response(200, json=self.orders[cid])
        if req.method == "GET" and p == "/v2/orders:by_client_order_id":
            o = self.orders.get(req.url.params["client_order_id"])
            if o is None:
                return httpx.Response(404, json={})
            if o["status"] == "pending_cancel":
                self.cancel_after_polls -= 1
                if self.cancel_after_polls < 0:
                    o["status"] = "canceled"
            return httpx.Response(200, json=o)
        if req.method == "DELETE" and p.startswith("/v2/orders/"):
            oid = p.rsplit("/", 1)[1]
            for o in self.orders.values():
                if o["id"] == oid:
                    o["status"] = "pending_cancel"
            return httpx.Response(204)
        if req.method == "PATCH" and p == "/v2/account/configurations":
            self.config.update(json.loads(req.content))
            return httpx.Response(200, json={**self.config, "dtbp_check": "entry"})
        if req.method == "GET" and p == "/v2/account/configurations":
            return httpx.Response(200, json=self.config)
        if req.method == "GET" and p == "/v2/account":
            return httpx.Response(200, json={"currency": "USD", "cash": "100000", "multiplier": "4", "status": "ACTIVE"})
        if req.method == "GET" and p in ("/v2/positions", "/v2/orders"):
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={})


def broker(fake):
    return AlpacaBroker("PKTEST", "s", transport=httpx.MockTransport(fake))


def buy(stop=Decimal("90"), tp=Decimal("120")):
    return OrderIntent("AAPL", Side.BUY, Decimal(5), OrderType.LIMIT, Decimal("100"), "USD", Decimal(500),
                       stop_loss=stop, take_profit=tp)


def test_live_key_rejected_in_paper_and_vice_versa():
    with pytest.raises(BrokerError):
        AlpacaBroker("AKLIVEKEY", "s", is_live=False)
    with pytest.raises(BrokerError):
        AlpacaBroker("PKPAPER", "s", is_live=True)


def test_bracket_order_body_and_idempotent_retry():
    fake = FakeAlpaca()
    b = broker(fake)
    r1 = b.submit_order("ats-1", buy())
    body = fake.posted[0]
    assert body["order_class"] == "bracket" and body["time_in_force"] == "gtc"
    assert body["stop_loss"] == {"stop_price": "90"} and body["take_profit"] == {"limit_price": "120"}
    assert body["type"] == "limit" and body["limit_price"] == "100"
    # Ponowienie z tym samym client_order_id → 422 → zwrócone istniejące zlecenie, bez duplikatu.
    r2 = b.submit_order("ats-1", buy())
    assert r1.broker_order_id == r2.broker_order_id and len(fake.orders) == 1


def test_oto_without_take_profit():
    fake = FakeAlpaca()
    broker(fake).submit_order("ats-2", buy(tp=None))
    assert fake.posted[0]["order_class"] == "oto" and "take_profit" not in fake.posted[0]


def test_cancel_waits_for_confirmation():
    fake = FakeAlpaca()
    b = broker(fake)
    b.submit_order("ats-3", buy())
    b.cancel_order("ats-3")
    assert fake.orders["ats-3"]["status"] == "canceled"


def test_cancel_unconfirmed_is_uncertain():
    fake = FakeAlpaca()
    fake.cancel_after_polls = 10**6
    b = broker(fake)
    b.submit_order("ats-4", buy())
    with pytest.raises(BrokerError) as e:
        b.cancel_order("ats-4", wait_s=0.6)
    assert e.value.uncertain


def test_harden_account():
    cfg = broker(FakeAlpaca()).harden_account()
    assert cfg["no_shorting"] is True and cfg["max_margin_multiplier"] == "1"


def test_margin_classification_is_hardened_not_treated_as_leverage():
    fake = FakeAlpaca()
    acct = broker(fake).get_account()
    assert acct.margin_enabled is False and fake.config["max_margin_multiplier"] == "1"


def test_protective_stop_found_in_bracket_legs_and_moved():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path == "/v2/orders":
            assert req.url.params["nested"] == "true" and req.url.params["symbols"] == "V"
            return httpx.Response(200, json=[{"id": "p1", "type": "limit", "side": "buy", "status": "filled",
                                              "legs": [{"id": "tp", "type": "limit", "side": "sell", "status": "new",
                                                        "qty": "2", "limit_price": "552"},
                                                       {"id": "sl", "type": "stop", "side": "sell", "status": "held",
                                                        "qty": "2", "stop_price": "424.27"}]}])
        if req.method == "PATCH" and req.url.path == "/v2/orders/sl":
            seen.update(json.loads(req.content))
            return httpx.Response(200, json={"id": "sl2"})
        return httpx.Response(404, json={})

    b = AlpacaBroker("PKTEST", "s", transport=httpx.MockTransport(handler))
    st = b.protective_stop("V")
    assert st == {"id": "sl", "stop": Decimal("424.27"), "qty": Decimal(2)}
    b.move_stop("sl", Decimal("445.10"))
    assert seen == {"stop_price": "445.10"}


def test_get_fills_paginates_activities():
    import datetime as dt

    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v2/account/activities/FILL"
        calls.append(dict(req.url.params))
        n = 100 if "page_token" not in req.url.params else 1
        return httpx.Response(200, json=[{"id": f"a{len(calls)}-{i}", "transaction_time": "2026-12-23T15:00:01.5Z",
                                          "symbol": "V", "side": "buy", "qty": "2", "price": "441.28"} for i in range(n)])

    fills = AlpacaBroker("PKTEST", "s", transport=httpx.MockTransport(handler)).get_fills(dt.date(2026, 1, 1),
                                                                                            dt.date(2026, 12, 31))
    assert len(fills) == 101 and calls[1]["page_token"] == "a1-99"
    assert fills[0].price == Decimal("441.28") and fills[0].ts.tzinfo is not None
