import datetime as dt
from decimal import Decimal

import pytest

from trading.audit.log import audit, verify_chain
from trading.brokers.factory import bound_session
from trading.brokers.paper import PaperBroker
from trading.config import Environment, TradingMode
from trading.data.providers import StaticQuoteProvider
from trading.db import AuditEvent, Order
from trading.domain import AccountSnapshot, CostEstimate, Instrument, OrderIntent, OrderType, Position, Quote, Side
from trading.execution.oms import OMS, client_order_id
from trading.risk.engine import RiskEngine
from trading.risk.limits import apply_overrides, load_ceilings
from trading.risk.state import (
    TradingBlocked,
    activate_kill_switch,
    assert_can_trade,
    halt_trading,
    release_kill_switch,
    set_mode,
)

NOW = dt.datetime(2026, 12, 7, 15, 0, tzinfo=dt.UTC)
D = Decimal


def limits(env):
    return load_ceilings(env.risk_limits_file)


def universe():
    return {
        "AAPL": Instrument("AAPL", "NASDAQ", "USD", "us_equity", "Technology"),
        "MSFT": Instrument("MSFT", "NASDAQ", "USD", "us_equity", "Technology"),
        "BTC": Instrument("BTC", "X", "USD", "crypto", "Crypto"),
    }


def acct(cash=D(20000), positions=None, **kw):
    positions = positions or {}
    eq = cash + sum((p.market_value for p in positions.values()), D(0))
    base = dict(ts=NOW, currency="USD", cash=cash, positions=positions, equity_start_of_day=eq,
                equity_start_of_week=eq, equity_peak=eq)
    base.update(kw)
    return AccountSnapshot(**base)


def quote(px=D(200), ts=NOW):
    return Quote("AAPL", px, ts, "USD", bid=px - D("0.02"), ask=px + D("0.02"), avg_daily_volume=D(50_000_000))


def intent(qty=D(5), px=D(200), side=Side.BUY, sl=D(185), sym="AAPL", typ=OrderType.LIMIT):
    return OrderIntent(sym, side, qty, typ, px, "USD", qty * px, stop_loss=sl, take_profit=D(240))


COSTS = CostEstimate(D(1), D(0), D("0.1"))


def test_valid_order_passes(env):
    d = RiskEngine(limits(env), universe()).evaluate(intent(), acct(), quote(), COSTS, NOW)
    assert d.approved, [v.detail for v in d.violations]


@pytest.mark.parametrize("mutate,check", [
    (lambda: intent(qty=D(10)), "max_order_value"),               # 2000 > 1500
    (lambda: intent(sl=None), "stop_loss_present"),
    (lambda: intent(px=D(230)), "price_sanity"),
    (lambda: intent(typ=OrderType.MARKET), "order_type_allowed"),
    (lambda: intent(sym="BTC"), "asset_class_allowed"),
    (lambda: intent(sym="TSLA"), "instrument_in_universe"),
    (lambda: intent(side=Side.SELL, sl=None), "no_short_selling"),
])
def test_violations(env, mutate, check):
    d = RiskEngine(limits(env), universe()).evaluate(mutate(), acct(), quote(), COSTS, NOW)
    assert not d.approved
    assert check in {v.name for v in d.violations}


def test_quantity_error_detected(env):
    i = OrderIntent("AAPL", Side.BUY, D(50), OrderType.LIMIT, D(200), "USD", D(1000), stop_loss=D(185))
    d = RiskEngine(limits(env), universe()).evaluate(i, acct(cash=D(200000)), quote(), COSTS, NOW)
    assert "notional_consistency" in {v.name for v in d.violations}


def test_stale_quote_halts(env):
    d = RiskEngine(limits(env), universe()).evaluate(intent(), acct(), quote(ts=NOW - dt.timedelta(hours=2)),
                                                     COSTS, NOW)
    assert not d.approved and d.halt_trading


def test_daily_loss_blocks_buys_but_allows_sells(env):
    pos = {"AAPL": Position("AAPL", D(10), D(200), D(200), "USD", "Technology")}
    a = acct(cash=D(20000), positions=pos, equity_start_of_day=D(23000))
    eng = RiskEngine(limits(env), universe())
    assert not eng.evaluate(intent(), a, quote(), COSTS, NOW).approved
    sell = OrderIntent("AAPL", Side.SELL, D(5), OrderType.LIMIT, D(200), "USD", D(1000))
    assert eng.evaluate(sell, a, quote(), COSTS, NOW).approved


def test_position_and_sector_limits(env):
    pos = {"MSFT": Position("MSFT", D(15), D(400), D(400), "USD", "Technology")}  # 6000 tech
    a = acct(cash=D(14000), positions=pos)  # equity 20000, sector limit 30% = 6000
    d = RiskEngine(limits(env), universe()).evaluate(intent(), a, quote(), COSTS, NOW)
    assert "max_sector_pct" in {v.name for v in d.violations}


def test_overrides_cannot_loosen(env):
    ceil = limits(env)
    active, ignored = apply_overrides(ceil, {"orders.max_order_value": 999999, "loss.max_daily_loss_pct": 0.01,
                                             "capital.min_cash_reserve_pct": 0.0})
    assert active.orders.max_order_value == ceil.orders.max_order_value
    assert active.loss.max_daily_loss_pct == 0.01
    assert active.capital.min_cash_reserve_pct == ceil.capital.min_cash_reserve_pct
    assert "orders.max_order_value" in ignored


def test_live_mode_refused_in_test_env(env, s):
    assert env.env == Environment.TEST and not env.live_trading_enabled
    with pytest.raises(TradingBlocked):
        set_mode(s, env, TradingMode.LIVE_APPROVAL, "user:admin", totp_ok=True,
                 confirmation="WŁĄCZAM HANDEL RZECZYWISTY")
    with pytest.raises(TradingBlocked):
        set_mode(s, env, TradingMode.LIVE_AUTO, "agent:cio", totp_ok=True)


def test_kill_switch(env, s):
    assert_can_trade(s, env)
    activate_kill_switch(s, env, "user:admin", "test")
    with pytest.raises(TradingBlocked):
        assert_can_trade(s, env)
    with pytest.raises(TradingBlocked):
        release_kill_switch(s, env, "user:admin", totp_ok=False)
    release_kill_switch(s, env, "user:admin", totp_ok=True)
    assert_can_trade(s, env)
    halt_trading(s, "system:test", "awaria API")
    with pytest.raises(TradingBlocked):
        assert_can_trade(s, env)


def test_audit_chain_tamper_evident(env, s):
    for i in range(5):
        audit(s, "system:test", "E", {"i": i, "api_key": "sk-ant-secret"})
    s.commit()
    assert verify_chain(s) == (True, None)
    ev = s.get(AuditEvent, 3)
    assert ev.payload["api_key"] == "***"
    ev.payload = {"i": 99}
    s.commit()
    ok, bad = verify_chain(s)
    assert not ok and bad == 3


def _paper(env, s):
    q = StaticQuoteProvider()
    q.set("AAPL", 200)
    b = PaperBroker(bound_session(s), q, initial_cash=D(20000), sectors={"AAPL": "Technology"})
    return q, b


def test_oms_paper_flow_and_idempotency(env, s):
    q, b = _paper(env, s)
    oms = OMS(s, env, b, q)
    i = OrderIntent("AAPL", Side.BUY, D(5), OrderType.LIMIT, D(200.5), "USD", D("1002.5"),
                    stop_loss=D(185), proposal_id=None)
    o1 = oms.place(i, "agent:execution")
    assert o1.status == "FILLED"
    o2 = oms.place(i, "agent:execution")  # ponowienie tej samej intencji
    assert o2.id == o1.id
    assert s.query(Order).count() == 1
    acc = b.get_account()
    assert acc.positions["AAPL"].quantity == 5
    assert acc.cash < D(20000) - D(1000)


def test_oms_blocked_by_kill_switch(env, s):
    q, b = _paper(env, s)
    activate_kill_switch(s, env, "user:admin", "panic")
    s.commit()
    with pytest.raises(TradingBlocked):
        OMS(s, env, b, q).place(intent(qty=D(1), px=D(200.2)), "agent:execution")
    assert s.query(Order).count() == 0


def test_client_order_id_deterministic():
    assert client_order_id(intent()) == client_order_id(intent())
    assert client_order_id(intent()) != client_order_id(intent(qty=D(6)))


def test_paper_stop_loss_triggers(env, s):
    q, b = _paper(env, s)
    b.submit_order("buy1", OrderIntent("AAPL", Side.BUY, D(5), OrderType.LIMIT, D(201), "USD", D(1005)))
    b.submit_order("sl1", OrderIntent("AAPL", Side.SELL, D(5), OrderType.STOP, None, "USD", D(0), stop_loss=D(185)))
    assert b.process_resting() == []
    q.set("AAPL", 184)
    assert b.process_resting() == ["sl1"]
    assert "AAPL" not in b.get_account().positions


class _CancelTracker:
    is_live = False
    name = "fake"

    def __init__(self):
        self.canceled = []

    def cancel_order(self, cid):
        self.canceled.append(cid)

    def get_order(self, cid):
        from trading.brokers.base import BrokerOrder

        return BrokerOrder(cid, "b-" + cid, "CANCELED")


def test_stale_unfilled_entry_orders_expire(s, env):
    from trading.db import utcnow

    old = utcnow() - dt.timedelta(minutes=300)
    common = dict(broker="fake", is_live=False, symbol="AAPL", order_type="limit", quantity=D(5),
                  limit_price=D(200), currency="USD", created_at=old)
    s.add_all([
        Order(client_order_id="stale", side="BUY", status="SUBMITTED", **common),
        Order(client_order_id="partial", side="BUY", status="PARTIALLY_FILLED", filled_qty=D(2), **common),
        Order(client_order_id="stop", side="SELL", status="SUBMITTED", parent_client_order_id="x", **common),
        Order(client_order_id="fresh", side="BUY", status="SUBMITTED",
              **{**common, "created_at": utcnow() - dt.timedelta(minutes=10)}),
    ])
    s.commit()
    b = _CancelTracker()
    expired = OMS(s, env, b, StaticQuoteProvider("USD")).expire_stale_entries(240)
    assert expired == ["stale"] and b.canceled == ["stale"]
    assert s.query(Order).filter_by(client_order_id="stale").one().status == "CANCELED"


def test_audit_chain_fork_from_parallel_writers_is_not_tampering(env, s):
    from trading.audit.log import _digest, chain_report
    from trading.db import utcnow

    for i in range(3):
        audit(s, "system:test", "E", {"i": i})
    s.commit()
    # dwa procesy przeczytały ten sam „ostatni” wpis (#2) i oba dopisały się do niego
    second = s.get(AuditEvent, 2)
    ts = utcnow().replace(microsecond=0)
    s.add(AuditEvent(ts=ts, actor="system:other", action="E2", payload={}, prev_hash=second.hash,
                     hash=_digest(second.hash, ts.isoformat(), "system:other", "E2", {})))
    s.commit()
    audit(s, "system:test", "E", {"i": 4})
    s.commit()
    assert chain_report(s) == {"critical": None, "forks": [4]}
    assert verify_chain(s) == (True, None)
    # usunięcie wpisu zostawia „wiszący” poprzednik — to nadal alarm krytyczny
    s.delete(s.get(AuditEvent, 4))
    s.commit()
    assert verify_chain(s) == (False, 5)


def test_gold_group_limit(env):
    uni = {"GLD": Instrument("GLD", "NYSEARCA", "USD", "etf", "Gold"),
           "IAU": Instrument("IAU", "NYSEARCA", "USD", "etf", "Gold")}
    held = {"IAU": Position("IAU", D(150), D(50), D(50), "USD", "Gold")}  # 7 500 = 7,5% z 100 000
    q = Quote("GLD", D(200), NOW, "USD", bid=D("199.98"), ask=D("200.02"), avg_daily_volume=D(10_000_000))
    i = OrderIntent("GLD", Side.BUY, D(7), OrderType.LIMIT, D(200), "USD", D(1400), stop_loss=D(185), take_profit=D(240),
                    asset_class="etf")
    eng = RiskEngine(limits(env), uni)
    d = eng.evaluate(i, acct(cash=D(92500), positions=held), q, COSTS, NOW)  # 7,5% + 1,4% = 8,9% — OK
    assert "asset_group_limit" not in {v.name for v in d.violations}, [v.detail for v in d.violations]
    held["IAU"] = Position("IAU", D(180), D(50), D(50), "USD", "Gold")  # 9% + 1,4% > 10%
    d = eng.evaluate(i, acct(cash=D(91000), positions=held), q, COSTS, NOW)
    assert "asset_group_limit" in {v.name for v in d.violations}


def test_vol_scale_lets_calm_assets_trend():
    from trading.data.indicators import quant_score, vol_scale

    bond = {"px_vs_sma200": 0.03, "px_vs_sma50": 0.012, "mom_12_1": 0.05, "vol60_ann": 0.06}
    assert vol_scale(bond) == 4.0 and vol_scale({"vol60_ann": 0.4}) == 1.0
    assert quant_score(bond, vol_scale(bond)) > 0.25 > quant_score(bond)
