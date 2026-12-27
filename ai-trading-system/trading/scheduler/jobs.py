"""Harmonogram 24/7 (APScheduler) z monitoringiem i bezpiecznym odzyskiwaniem.

Uruchomienie: `python -m trading.scheduler.jobs` (osobny kontener `scheduler`).

Bezpieczeństwo pracy ciągłej:
- dzierżawa (lease) w bazie — tylko jedna instancja harmonogramu działa naraz,
- max_instances=1, coalesce=True — brak nakładających się i zdublowanych uruchomień,
- przy starcie: rekonsyliacja zleceń; zlecenia UNKNOWN ⇒ wstrzymanie handlu,
- heartbeat co minutę; niezależny watchdog (scripts/watchdog.py) alarmuje przy braku heartbeatu,
- każdy błąd zadania ⇒ wpis JobRun + powiadomienie; nieobsłużony błąd w monitoringu ⇒ wstrzymanie handlu.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import socket
import traceback
from decimal import Decimal
from zoneinfo import ZoneInfo

import pandas as pd
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from .. import market_calendar
from ..agents.pipeline import DecisionPipeline
from ..audit.log import audit
from ..audit.review import run_review
from ..brokers.base import describe_error
from ..brokers.factory import make_broker, make_quotes
from ..config import Settings, TradingMode, get_settings
from ..data.providers import AlpacaDataProvider, DataError
from ..db import EquitySnapshot, JobRun, Order, get_state, init_engine, session, set_state, utcnow
from ..execution.oms import OMS, build_snapshot
from ..notify.notifier import notify
from ..risk import state as rstate
from ..risk.engine import RiskEngine
from ..risk.service import active_limits, load_benchmarks, load_universe

log = logging.getLogger("ats.scheduler")
NY = ZoneInfo("America/New_York")
HOLDER = f"{socket.gethostname()}:{os.getpid()}"


class CachedHistory:
    """Świece dzienne z dostawcy z cache w pamięci (1 pobranie/dzień/symbol)."""

    def __init__(self, inner):
        self.inner = inner
        self._c: dict[tuple, pd.DataFrame] = {}

    def get_daily_bars(self, symbol, start, end=None):
        k = (symbol, dt.date.today())
        if k not in self._c:
            self._c[k] = self.inner.get_daily_bars(symbol, start, end)
        return self._c[k]


class _NoHistory:
    def get_daily_bars(self, symbol, start, end=None):
        raise DataError("Brak dostawcy świec (skonfiguruj klucze Alpaca)")


_hist = None


def history_provider(st: Settings):
    global _hist
    if isinstance(getattr(_hist, "inner", None), _NoHistory) and st.secret("ALPACA_API_KEY"):
        _hist = None  # klucze dodane po starcie (kreator w panelu)
    if _hist is None and st.demo_data:
        from ..data.demo import DemoHistory

        _hist = DemoHistory()
    if _hist is None:
        key, sec = st.secret("ALPACA_API_KEY"), st.secret("ALPACA_API_SECRET")
        _hist = CachedHistory(AlpacaDataProvider(key, sec) if key and sec else _NoHistory())
    return _hist


def market_open_now() -> bool:
    return market_calendar.is_open()


def _closed_today() -> str | None:
    """Powód, dla którego dziś nie ma sesji (weekend/święto), albo None."""
    today = dt.datetime.now(NY).date()
    if market_calendar.is_trading_day(today):
        return None
    return market_calendar.holiday_name(today) or "weekend"


def _lease(s, ttl_s: int = 180) -> bool:
    cur = get_state(s, "scheduler_lease")
    now = utcnow()
    if cur and cur.get("holder") != HOLDER and dt.datetime.fromisoformat(cur["until"]) > now:
        return False
    set_state(s, "scheduler_lease", {"holder": HOLDER, "until": (now + dt.timedelta(seconds=ttl_s)).isoformat()})
    s.commit()
    return True


def job(name: str, halt_on_error: bool = False):
    def deco(fn):
        def wrapper():
            st = get_settings()
            with session() as s:
                if not _lease(s):
                    log.warning("Inna instancja harmonogramu aktywna — pomijam %s", name)
                    return
                run = JobRun(job=name)
                s.add(run)
                s.commit()
                try:
                    detail = fn(s, st) or ""
                    run.status, run.detail = "OK", str(detail)[:2000]
                except Exception as e:  # noqa: BLE001
                    s.rollback()
                    run.status, run.detail = "ERROR", traceback.format_exc()[-2000:]
                    notify(f"Błąd zadania {name}", f"{type(e).__name__}: {e}", "high")
                    if halt_on_error:
                        rstate.halt_trading(s, "system:scheduler", f"Błąd monitoringu: {describe_error(e)}")
                run.finished_at = utcnow()
                s.add(run)
                s.commit()
        wrapper.__name__ = wrapper.__qualname__ = name
        return wrapper
    return deco


def _ctx(s, st):
    mode = rstate.current_mode(s)
    q = make_quotes(st)
    b = make_broker(st, s, mode if mode.is_live else TradingMode.PAPER, q)
    return mode, q, b


BIG_MOVE = 0.05  # ruch posiadanej pozycji względem wczorajszego zamknięcia, od którego wysyłamy alert


def _big_moves(s, st, q, snap) -> None:
    """Alert (raz dziennie na spółkę), gdy posiadana pozycja rusza się o ≥5% w ciągu sesji."""
    today = dt.datetime.now(NY).date()
    sent = get_state(s, "big_move_alerts")
    if sent.get("date") != today.isoformat():
        sent = {"date": today.isoformat(), "symbols": []}
    hist = history_provider(st)
    for sym in snap.positions:
        if sym in sent["symbols"]:
            continue
        try:
            bars = hist.get_daily_bars(sym, today - dt.timedelta(days=10), today)
            prev = [c for d, c in zip(bars.index, bars["close"], strict=False) if d.date() < today]
            qt = q.get_quote(sym)
            if not prev or not qt:
                continue
            move = float(qt.price) / float(prev[-1]) - 1
        except Exception as e:  # noqa: BLE001 — alert pomocniczy, brak danych nie jest błędem
            log.warning("%s: brak danych do alertu ruchu (%s)", sym, type(e).__name__)
            continue
        if abs(move) >= BIG_MOVE:
            sent["symbols"].append(sym)
            notify(f"Duży ruch: {sym} {move:+.1%}", f"{sym} {qt.price} vs wczorajsze zamknięcie {prev[-1]:.2f}. "
                   "Stop-loss u brokera działa niezależnie; sprawdź wiadomości w panelu.",
                   "high" if move < 0 else "default")
    set_state(s, "big_move_alerts", sent)


def trail_stops(s, st, b) -> list[str]:
    """Po sesji: podciąga stop-lossy posiadanych pozycji za zyskiem (nigdy w dół)."""
    from ..data import indicators as ind_mod
    from ..db import Proposal
    from ..execution.trailing import proposed_stop

    if rstate.kill_switch_active(s, st):
        return []
    done, hist = [], history_provider(st)
    for sym, pos in build_snapshot(s, b).positions.items():
        try:
            cur = b.protective_stop(sym)
            buy = s.query(Proposal).filter(Proposal.symbol == sym, Proposal.action == "BUY",
                                           Proposal.status == "EXECUTED").order_by(Proposal.id.desc()).first()
            if not cur or not buy or not buy.stop_loss:
                continue
            start = buy.created_at.date()
            bars = hist.get_daily_bars(sym, start - dt.timedelta(days=60), dt.datetime.now(NY).date())
            atr = Decimal(str(ind_mod.summarize(bars).get("atr14") or 0))
            since = bars[bars.index >= pd.Timestamp(start)]
            new, why = proposed_stop(pos.avg_price, Decimal(str(buy.stop_loss)), cur["stop"], since, atr)
            if new is None:
                continue
            b.move_stop(cur["id"], new)
            audit(s, "system:trailing", "STOP_RAISED", {"symbol": sym, "from": str(cur["stop"]), "to": str(new), "why": why})
            notify(f"Stop-loss podniesiony: {sym}", f"{cur['stop']} → {new} ({why}).")
            done.append(f"{sym}:{cur['stop']}->{new}")
        except Exception as e:  # noqa: BLE001 — pojedyncza pozycja nie zatrzymuje raportu
            log.warning("%s: podciąganie stopu nieudane (%s)", sym, describe_error(e))
            audit(s, "system:trailing", "STOP_RAISE_FAILED", {"symbol": sym, "error": describe_error(e)})
    s.commit()
    return done


@job("heartbeat")
def heartbeat(s, st):
    set_state(s, "heartbeat", {"at": utcnow().isoformat(), "holder": HOLDER})
    s.commit()


@job("monitor", halt_on_error=True)
def monitor(s, st):
    """Monitorowanie pozycji (etap 12): zlecenia oczekujące, stan rachunku, limity, świeżość danych."""
    mode, q, b = _ctx(s, st)
    if hasattr(b, "process_resting"):
        for cid in b.process_resting():
            audit(s, "system:paper", "PAPER_FILL", {"client_order_id": cid})
    oms = OMS(s, st, b, q)
    oms.sync_open_orders()
    limits, _, _ = active_limits(s, st)
    expired = oms.expire_stale_entries(limits.approval.proposal_ttl_minutes)
    if expired:
        notify("Wygasłe zlecenia kupna", f"Anulowano {len(expired)} niewypełnionych zleceń (starszych niż TTL).")
    snap = build_snapshot(s, b)
    from ..agents import guards

    today = dt.datetime.now(NY).date()

    def exit_price(sym):
        try:
            sells = [f for f in b.get_fills(today - dt.timedelta(days=5), today) if f.symbol == sym and f.side == "SELL"]
        except Exception as e:  # noqa: BLE001
            log.warning("Brak historii transakcji (%s)", describe_error(e))
            return None
        return max(sells, key=lambda f: f.ts).price if sells else None

    for ex in guards.record_exits(s, {k: p.avg_price for k, p in snap.positions.items()}, today, exit_price):
        how = ("ze stratą — ponowny zakup zablokowany na 14 dni" if ex["loss"] else
               "z zyskiem — spółkę można kupić ponownie po pełnej analizie" if ex["loss"] is False else
               "(cena wyjścia nieznana — ostrożnie: blokada zakupu na 14 dni)")
        px = f" po {ex['exit_price']} (zakup {float(ex['avg_price']):.2f})" if ex["exit_price"] and ex["avg_price"] else ""
        notify("Pozycja zamknięta", f"{ex['symbol']}: pozycja zamknięta{px} {how}.")
    fx = get_state(s, f"fx_{snap.currency}PLN").get("rate")
    bench = {}
    for bm in load_benchmarks(st.universe_file):
        bq = q.get_quote(bm["symbol"])
        if bq:
            bench[bm["symbol"]] = float(bq.price)
    s.add(EquitySnapshot(is_live=b.is_live, equity=snap.equity, cash=snap.cash, invested=snap.invested,
                         currency=snap.currency, fx_to_pln=Decimal(str(fx)) if fx else None, benchmark=bench))
    checks = RiskEngine(limits, load_universe(st.universe_file)).portfolio_state_checks(snap, utcnow())
    bad = [c for c in checks if not c.ok]
    if bad:
        reason = "; ".join(c.detail for c in bad)
        if not rstate.halt_state(s).get("active"):
            notify("Przekroczenie limitu — handel wstrzymany", reason, "high")
        rstate.halt_trading(s, "system:monitor", reason)
    if market_open_now():
        _big_moves(s, st, q, snap)
        stale = [sym for sym in snap.positions if (qq := q.get_quote(sym)) is None
                 or (utcnow() - qq.ts).total_seconds() > st.max_quote_age_seconds]
        if stale:
            rstate.halt_trading(s, "system:monitor", f"Nieaktualne dane rynkowe: {', '.join(stale)}")
            notify("Nieaktualne dane — handel wstrzymany", ", ".join(stale), "high")
    s.commit()
    return f"equity={snap.equity} positions={len(snap.positions)} violations={len(bad)}"


@job("premarket_briefing")
def premarket(s, st):
    """Przed otwarciem: raport makro + screening (bez składania zleceń)."""
    if why := _closed_today():
        return f"pominięto: giełda zamknięta ({why})"
    mode, q, b = _ctx(s, st)
    p = DecisionPipeline(s, st, b, q, history_provider(st))
    macro = p.macro_report(dt.date.today())
    msg = f"Reżim: {macro.regime}, ocena {macro.stance:+.2f}. {macro.summary[:300]}"
    from ..data import research

    soon = []
    for sym in build_snapshot(s, b).positions:
        try:
            e = research.earnings_calendar(sym, dt.date.today())
        except Exception as ex:  # noqa: BLE001
            log.warning("%s: brak kalendarza wyników (%s)", sym, type(ex).__name__)
            continue
        if e.get("available") and e["days_to_next"] <= 5:
            soon.append(f"{sym} ~{e['next_estimate']}")
    if soon:
        msg += ("\nUWAGA — wyniki posiadanych spółek w ciągu 5 dni (szacunek): " + ", ".join(soon)
                + ". Możliwa luka cenowa poniżej stop-lossa.")
    notify("Raport przed sesją", msg)
    return macro.regime


@job("decision_cycle")
def decision_cycle(s, st):
    """Po otwarciu (świeże notowania): pełny proces decyzyjny dla kandydatów."""
    if why := _closed_today():
        return f"pominięto: giełda zamknięta ({why})"
    mode, q, b = _ctx(s, st)
    try:
        rstate.assert_can_trade(s, st)
    except rstate.TradingBlocked as e:
        if mode != TradingMode.RESEARCH:
            return f"pominięto: {e}"
    props = DecisionPipeline(s, st, b, q, history_provider(st)).run_cycle()
    return ", ".join(f"{p.symbol}:{p.action}:{p.status}" for p in props)


@job("daily_report")
def daily_report(s, st):
    if why := _closed_today():
        return f"pominięto: giełda zamknięta ({why})"
    rep = run_review(s, st, 1)
    mode, q, b = _ctx(s, st)
    trail_stops(s, st, b)
    snap = build_snapshot(s, b)
    pnl = float(snap.equity / snap.equity_start_of_day - 1)
    extra = ""
    try:
        left = (dt.date.fromisoformat(st.anthropic_key_expires) - dt.date.today()).days
        if left <= 14:
            extra = (f" UWAGA: klucz Claude API wygasa za {left} dni ({st.anthropic_key_expires}) — "
                     "wygeneruj nowy w konsoli Anthropic i wpisz go w panelu (Ustawienia).")
    except ValueError:
        pass
    notify("Raport po sesji", f"Wartość {snap.equity:.2f} {snap.currency} ({pnl:+.2%} dziś). Audyt: {rep.status}. "
           f"{len(rep.findings)} ustaleń.{extra}", "high" if (rep.status == "critical" or extra) else "default")


@job("weekly_report")
def weekly_report(s, st):
    rep = run_review(s, st, 7)
    from ..audit.review import ai_vs_quant, ai_vs_quant_text

    _, q, _ = _ctx(s, st)

    def price_now(sym):
        qt = q.get_quote(sym)
        return float(qt.price) if qt else None

    cmp = ai_vs_quant(s, utcnow() - dt.timedelta(days=28), price_now)
    audit(s, "system:review", "AI_VS_QUANT", cmp)
    from ..audit import journal

    try:
        jr = journal.summarize(journal.outcomes(s, history_provider(st), dt.datetime.now(NY).date()))
        audit(s, "system:review", "DECISION_OUTCOMES", jr)
        jtxt = journal.text(jr)
    except Exception as e:  # noqa: BLE001
        jtxt = f"Skutki decyzji: niedostępne ({type(e).__name__})."
    try:
        _, _, b = _ctx(s, st)
        today = dt.datetime.now(NY).date()
        ct = journal.closed_trades(b.get_fills(today - dt.timedelta(days=365), today))
        audit(s, "system:review", "CLOSED_TRADES", {k: v for k, v in ct.items() if k != "trades"})
        jtxt += "\n" + journal.closed_text(ct)
    except Exception as e:  # noqa: BLE001
        log.warning("Statystyki transakcji niedostępne (%s)", describe_error(e))
    notify("Podsumowanie tygodnia", rep.summary[:600] + "\n" + ai_vs_quant_text(cmp)[:300] + "\n" + jtxt[:300])


@job("monthly_report")
def monthly_report(s, st):
    rep = run_review(s, st, 31)
    from ..audit import journal

    try:
        r = journal.live_readiness(s, history_provider(st), dt.datetime.now(NY).date(), rep.status)
        audit(s, "system:review", "LIVE_READINESS", r)
        rtxt = "\n" + journal.readiness_text(r)
    except Exception as e:  # noqa: BLE001
        rtxt = f"\nGotowość: niedostępna ({type(e).__name__})."
    notify("Podsumowanie miesiąca", rep.summary[:600] + rtxt[:500])


def recover_on_start() -> None:
    """Bezpieczne odzyskiwanie po awarii/restarcie."""
    st = get_settings()
    with session() as s:
        audit(s, "system:scheduler", "SCHEDULER_START", {"holder": HOLDER})
        try:
            mode, q, b = _ctx(s, st)
            if hasattr(b, "harden_account"):
                # Druga linia obrony po stronie brokera: bez krótkiej sprzedaży i bez dźwigni.
                cfg = b.harden_account()
                audit(s, "system:recovery", "BROKER_ACCOUNT_HARDENED",
                      {"no_shorting": cfg.get("no_shorting"), "max_margin_multiplier": cfg.get("max_margin_multiplier")})
            OMS(s, st, b, q).sync_open_orders()
            unknown = s.query(Order).filter(Order.status.in_(["UNKNOWN", "SUBMITTING"])).count()
            if unknown:
                rstate.halt_trading(s, "system:recovery", f"{unknown} zleceń o niepewnym statusie po restarcie")
                notify("Restart: niepewne zlecenia", f"{unknown} zleceń wymaga weryfikacji. Handel wstrzymany.", "high")
        except Exception as e:  # noqa: BLE001
            rstate.halt_trading(s, "system:recovery", f"Rekonsyliacja po restarcie nieudana: {type(e).__name__}")
            notify("Restart: rekonsyliacja nieudana", str(e)[:300], "high")
        s.commit()


def build_scheduler(cls=BlockingScheduler):
    sch = cls(timezone=NY, job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300})
    sch.add_job(heartbeat, CronTrigger(minute="*", timezone=NY))
    sch.add_job(monitor, CronTrigger(day_of_week="mon-fri", hour="9-16", minute="*/5", timezone=NY))
    sch.add_job(monitor, CronTrigger(minute="17", timezone=NY))  # poza sesją: co godzinę
    sch.add_job(premarket, CronTrigger(day_of_week="mon-fri", hour=8, minute=35, timezone=NY))
    sch.add_job(decision_cycle, CronTrigger(day_of_week="mon-fri", hour=9, minute=50, timezone=NY))
    sch.add_job(daily_report, CronTrigger(day_of_week="mon-fri", hour=16, minute=20, timezone=NY))
    sch.add_job(weekly_report, CronTrigger(day_of_week="fri", hour=17, minute=5, timezone=NY))
    sch.add_job(monthly_report, CronTrigger(day=1, hour=7, minute=10, timezone=NY))
    return sch


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_engine()
    recover_on_start()
    # UWAGA: CronTrigger utworzony bezpośrednio NIE dziedziczy strefy schedulera (APScheduler 3) —
    # każdy wyzwalacz musi mieć jawne timezone=NY, inaczej działa w UTC kontenera.
    sch = build_scheduler()
    sch.start()


if __name__ == "__main__":
    main()
