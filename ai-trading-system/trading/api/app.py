"""API panelu zarządzania (FastAPI) + serwowanie statycznego frontendu (web/)."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.llm import LLM, month_spend
from ..audit.log import audit, chain_report
from ..brokers.base import describe_error
from ..brokers.factory import make_broker, make_quotes
from ..config import ROOT, TradingMode, get_settings
from ..data.providers import StaticQuoteProvider
from ..db import AuditEvent, EquitySnapshot, LLMUsage, Order, Proposal, RiskLimitOverride, get_state, session, set_state, utcnow
from ..execution.oms import build_snapshot
from ..notify.notifier import notify
from ..notify.notifier import recent as recent_notifications
from ..risk import state as rstate
from ..risk.limits import editable_keys, is_tighter_or_equal
from ..risk.service import active_limits, load_benchmarks, load_universe
from . import auth
from .setup import ensure_session_secret
from .setup import router as setup_router


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    ensure_session_secret()  # losowy sekret sesji przy pierwszym starcie (var/secrets)
    yield


log = logging.getLogger("ats.api")
app = FastAPI(title="ATS — panel", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
app.include_router(setup_router)
_quotes = None


def quotes():
    global _quotes
    st = get_settings()
    # Klucze mogły zostać dodane w kreatorze po starcie — wtedy przełączamy się na prawdziwe notowania.
    if _quotes is None or (isinstance(_quotes, StaticQuoteProvider) and st.secret("ALPACA_API_KEY")):
        _quotes = make_quotes(st)
    return _quotes


def db():
    with session() as s:
        yield s


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp: Response = await call_next(request)
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return resp


def _f(x: Any) -> float | None:
    return None if x is None else float(x)


# ---------------------------------------------------------------- auth -------
class LoginIn(BaseModel):
    username: str
    password: str
    totp: str


@app.post("/api/login")
def login(body: LoginIn, request: Request, s: Session = Depends(db)):
    ip = request.client.host if request.client else "?"
    if not auth.check_login(ip, body.username, body.password, body.totp):
        audit(s, f"anon:{ip}", "LOGIN_FAILED", {"username": body.username[:32]})
        s.commit()
        raise HTTPException(401, "Nieprawidłowe dane logowania lub kod 2FA")
    audit(s, f"user:{body.username}", "LOGIN", {"ip": ip})
    s.commit()
    r = JSONResponse({"ok": True})
    r.set_cookie(auth.COOKIE, auth.issue(body.username), httponly=True, samesite="strict",
                 secure=get_settings().cookie_secure, max_age=auth.SESSION_TTL)
    return r


@app.post("/api/logout")
def logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE)
    return r


@app.get("/api/health")
def health(s: Session = Depends(db)):
    hb = get_state(s, "heartbeat")
    return {"ok": True, "scheduler_heartbeat": hb.get("at"), "kill_switch": rstate.kill_switch_active(s, get_settings())}


# --------------------------------------------------------------- status ------
def _fx_pln(s: Session, ccy: str) -> float | None:
    if ccy == "PLN":
        return 1.0
    key = f"fx_{ccy}PLN"
    st = get_state(s, key)
    if st.get("date") == dt.date.today().isoformat():
        return st["rate"]
    try:
        from ..data.public import nbp_rate

        rate = nbp_rate(ccy, dt.date.today() + dt.timedelta(days=1))
        set_state(s, key, {"date": dt.date.today().isoformat(), "rate": rate})
        s.commit()
        return rate
    except Exception:  # noqa: BLE001
        return st.get("rate")


@app.get("/api/status")
def status(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    mode = rstate.current_mode(s)
    ok, why = rstate.mandate_valid(s, st)
    return {
        "mode": mode.value, "mode_label": mode.label_pl, "is_live": mode.is_live,
        "money": "RZECZYWISTE" if mode.is_live else "WIRTUALNE",
        "env": st.env.value, "broker": st.broker, "live_enabled_on_server": st.live_trading_enabled,
        "kill_switch": rstate.kill_switch_active(s, st), "halt": rstate.halt_state(s),
        "heartbeat": get_state(s, "heartbeat").get("at"),
        "mandate": {"valid": ok, "reason": why}, "user": user,
        "llm": {"enabled": LLM(st, s).available, "switch": LLM(st, s).enabled,
                "has_key": bool(st.secret("ANTHROPIC_API_KEY")), "model": st.llm_model, "month_usd": round(month_spend(s), 2),
                "budget_usd": st.llm_monthly_budget_usd},
        "base_currency": st.base_currency, "report_currency": st.report_currency,
        "confirmation_phrase": rstate.LIVE_CONFIRMATION_PHRASE,
        "demo_data": st.demo_data,
    }


def _perf(s: Session, is_live: bool, equity: float) -> dict:
    now = utcnow()
    out = {}
    for key, days in (("day", 1), ("week", 7), ("month", 30), ("year", 365)):
        row = s.execute(select(EquitySnapshot).where(EquitySnapshot.is_live == is_live,
                                                     EquitySnapshot.ts <= now - dt.timedelta(days=days))
                        .order_by(EquitySnapshot.ts.desc()).limit(1)).scalar_one_or_none()
        if row is None:
            row = s.execute(select(EquitySnapshot).where(EquitySnapshot.is_live == is_live)
                            .order_by(EquitySnapshot.ts).limit(1)).scalar_one_or_none()
        out[key] = (equity / float(row.equity) - 1) if row and float(row.equity) > 0 else None
    return out


@app.get("/api/portfolio")
def portfolio(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    mode = rstate.current_mode(s)
    broker_mode = mode if mode.is_live else TradingMode.PAPER
    try:
        broker = make_broker(st, s, broker_mode, quotes())
        snap = build_snapshot(s, broker)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Brak połączenia z brokerem: {describe_error(e)}") from e
    fx = _fx_pln(s, snap.currency)
    eq, cash, inv = float(snap.equity), float(snap.cash), float(snap.invested)
    first = s.execute(select(EquitySnapshot).where(EquitySnapshot.is_live == broker.is_live)
                      .order_by(EquitySnapshot.ts).limit(1)).scalar_one_or_none()
    start_eq = float(first.equity) if first else eq
    costs = s.execute(select(func.coalesce(func.sum(Order.commission), 0), func.coalesce(func.sum(Order.fx_cost), 0))
                      .where(Order.is_live == broker.is_live)).one()
    return {
        "currency": snap.currency, "fx_pln": fx, "is_live": broker.is_live,
        "equity": eq, "cash": cash, "invested": inv, "pnl": eq - start_eq,
        "pnl_pct": (eq / start_eq - 1) if start_eq else None,
        "performance": _perf(s, broker.is_live, eq),
        "costs": {"commission": float(costs[0]), "fx": float(costs[1]),
                  "llm_month_usd": round(month_spend(s), 2)},
        "positions": [{"symbol": p.symbol, "quantity": float(p.quantity), "avg_price": float(p.avg_price),
                       "price": float(p.market_price), "value": float(p.market_value), "sector": p.sector,
                       "pnl": float(p.unrealized_pnl), "pnl_pct": float(p.market_price / p.avg_price - 1) if p.avg_price else None,
                       "weight": float(p.market_value / snap.equity) if snap.equity else None}
                      for p in snap.positions.values()],
        "open_orders": snap.open_orders,
    }


@app.get("/api/equity-history")
def equity_history(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    live = rstate.current_mode(s).is_live
    rows = s.execute(select(EquitySnapshot).where(EquitySnapshot.is_live == live).order_by(EquitySnapshot.ts)).scalars().all()
    return {"benchmarks": load_benchmarks(get_settings().universe_file),
            "points": [{"ts": r.ts.isoformat(), "equity": float(r.equity), "cash": float(r.cash),
                        "fx_pln": _f(r.fx_to_pln), "benchmark": r.benchmark} for r in rows]}


@app.get("/api/orders")
def orders(user: str = Depends(auth.current_user), s: Session = Depends(db), limit: int = 200):
    rows = s.execute(select(Order).order_by(Order.id.desc()).limit(min(limit, 1000))).scalars().all()
    return [{"id": o.id, "ts": o.created_at.isoformat(), "symbol": o.symbol, "side": o.side, "type": o.order_type,
             "qty": float(o.quantity), "limit": _f(o.limit_price), "stop": _f(o.stop_price), "status": o.status,
             "filled": float(o.filled_qty), "price": _f(o.avg_fill_price), "commission": float(o.commission),
             "fx_cost": float(o.fx_cost), "currency": o.currency, "live": o.is_live, "broker": o.broker,
             "proposal_id": o.proposal_id, "error": o.error} for o in rows]


def _prop(p: Proposal, full: bool = False) -> dict:
    d = {"id": p.id, "ts": p.created_at.isoformat(), "symbol": p.symbol, "action": p.action,
         "quantity": float(p.quantity), "limit_price": _f(p.limit_price), "stop_loss": _f(p.stop_loss),
         "take_profit": _f(p.take_profit), "currency": p.currency, "confidence": p.confidence,
         "rationale": p.rationale, "status": p.status, "mode": p.mode, "decided_by": p.decided_by,
         "expires_at": p.expires_at.isoformat() if p.expires_at else None}
    if full:
        d["opinions"] = p.opinions
        d["risk_decision"] = p.risk_decision
    return d


@app.get("/api/proposals")
def proposals(user: str = Depends(auth.current_user), s: Session = Depends(db), status: str | None = None,
              limit: int = 100):
    q = select(Proposal).order_by(Proposal.id.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Proposal.status == status)
    return [_prop(p) for p in s.execute(q).scalars()]


@app.get("/api/proposals/{pid}")
def proposal(pid: int, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    p = s.get(Proposal, pid)
    if not p:
        raise HTTPException(404)
    return _prop(p, full=True)


class Decision(BaseModel):
    totp: str | None = None
    reason: str | None = None


@app.post("/api/proposals/{pid}/approve")
def approve(pid: int, body: Decision, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    p = s.get(Proposal, pid)
    if not p or p.status != "PENDING_APPROVAL":
        raise HTTPException(409, "Propozycja nie oczekuje na zatwierdzenie")
    if p.expires_at and p.expires_at.replace(tzinfo=dt.UTC) < utcnow():
        p.status = "EXPIRED"
        s.commit()
        raise HTTPException(409, "Propozycja wygasła — ceny mogły się zmienić")
    mode = rstate.current_mode(s)
    if mode.is_live and not auth.verify_totp(body.totp):
        raise HTTPException(403, "Zatwierdzenie transakcji rzeczywistej wymaga kodu 2FA")
    p.status, p.decided_by, p.decided_at = "APPROVED", user, utcnow()
    audit(s, user, "PROPOSAL_APPROVED", {"proposal_id": pid, "live": mode.is_live})
    s.commit()
    from ..agents.pipeline import DecisionPipeline

    broker = make_broker(st, s, mode, quotes())
    DecisionPipeline(s, st, broker, quotes(), history=None).execute(p, actor="agent:execution")  # type: ignore[arg-type]
    return _prop(p)


@app.post("/api/proposals/{pid}/reject")
def reject(pid: int, body: Decision, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    p = s.get(Proposal, pid)
    if not p or p.status not in ("PENDING_APPROVAL", "RESEARCH_ONLY"):
        raise HTTPException(409, "Nie można odrzucić")
    p.status, p.decided_by, p.decided_at = "REJECTED", user, utcnow()
    audit(s, user, "PROPOSAL_REJECTED", {"proposal_id": pid, "reason": (body.reason or "")[:500]})
    s.commit()
    return _prop(p)


# ------------------------------------------------------------- ryzyko --------
@app.get("/api/risk")
def risk(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    limits, ceilings, ignored = active_limits(s, st)
    util: dict[str, Any] = {}
    try:
        mode = rstate.current_mode(s)
        snap = build_snapshot(s, make_broker(st, s, mode if mode.is_live else TradingMode.PAPER, quotes()))
        eq = float(snap.equity) or 1
        sectors: dict[str, float] = {}
        for p in snap.positions.values():
            sectors[p.sector or "?"] = sectors.get(p.sector or "?", 0) + float(p.market_value) / eq
        util = {
            "daily_loss": 1 - eq / float(snap.equity_start_of_day), "weekly_loss": 1 - eq / float(snap.equity_start_of_week),
            "drawdown": 1 - eq / float(snap.equity_peak), "cash_pct": float(snap.cash) / eq,
            "invested": float(snap.invested), "trades_today": snap.trades_today,
            "max_position": max((float(p.market_value) / eq for p in snap.positions.values()), default=0.0),
            "sectors": sectors,
        }
        L = limits.loss
        ratios = [util["daily_loss"] / L.max_daily_loss_pct, util["weekly_loss"] / L.max_weekly_loss_pct,
                  util["drawdown"] / L.max_drawdown_pct, util["max_position"] / limits.exposure.max_position_pct,
                  max(sectors.values(), default=0) / limits.exposure.max_sector_pct]
        worst = max(ratios)
        util["risk_level"] = "niski" if worst < 0.5 else "umiarkowany" if worst < 0.8 else "wysoki"
        util["risk_score"] = worst
    except Exception as e:  # noqa: BLE001
        util = {"error": f"Brak stanu rachunku: {describe_error(e)}", "risk_level": "nieznany"}
    from ..risk.limits import HARD_PROHIBITIONS

    return {"active": limits.flat(), "ceilings": ceilings.flat(), "editable": editable_keys(limits),
            "ignored_overrides": ignored, "utilization": util, "hard_prohibitions": HARD_PROHIBITIONS}


class LimitsIn(BaseModel):
    values: dict[str, float | int | bool]
    totp: str | None = None


@app.put("/api/limits")
def set_limits(body: LimitsIn, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    active, ceilings, _ = active_limits(s, st)
    cur, ceil = active.flat(), ceilings.flat()
    allowed = set(editable_keys(active))
    new = dict(cur)
    loosening = []
    for k, v in body.values.items():
        if k not in allowed:
            raise HTTPException(400, f"Pole {k} nie jest edytowalne")
        if not is_tighter_or_equal(k, v, ceil[k]):
            raise HTTPException(400, f"{k}: wartość luźniejsza niż sufit z pliku ({ceil[k]}) — niedozwolone")
        if not is_tighter_or_equal(k, v, cur[k]):
            loosening.append(k)
        new[k] = v
    effective = utcnow()
    if loosening:
        if not auth.verify_totp(body.totp):
            raise HTTPException(403, "Poluzowanie limitów wymaga kodu 2FA")
        if rstate.current_mode(s).is_live:
            effective += dt.timedelta(hours=active.approval.live_limit_loosening_cooldown_hours)
    s.add(RiskLimitOverride(values={k: new[k] for k in allowed}, changed_by=user, effective_at=effective))
    audit(s, user, "LIMITS_CHANGED", {"changes": body.values, "loosening": loosening, "effective_at": effective.isoformat()})
    s.commit()
    return {"ok": True, "effective_at": effective.isoformat(), "loosening": loosening}


# ---------------------------------------------------------- sterowanie -------
class Totp(BaseModel):
    totp: str | None = None
    reason: str | None = None


@app.post("/api/kill-switch")
def kill(body: Totp, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    st = get_settings()
    rstate.activate_kill_switch(s, st, user, body.reason or "Panel: przycisk awaryjny")
    s.commit()
    canceled = 0
    try:  # anulujemy zlecenia oczekujące na wejście (BUY); zlecenia ochronne stop-loss zostają
        mode = rstate.current_mode(s)
        b = make_broker(st, s, mode if mode.is_live else TradingMode.PAPER, quotes())
        for o in b.get_account().open_orders:
            if o.get("side") == "BUY" and o.get("client_order_id"):
                b.cancel_order(o["client_order_id"])
                canceled += 1
        audit(s, user, "KILL_SWITCH_CANCELED_ORDERS", {"count": canceled})
        s.commit()
    except Exception as e:  # noqa: BLE001
        audit(s, user, "KILL_SWITCH_CANCEL_FAILED", {"error": type(e).__name__})
        s.commit()
    from ..notify.notifier import notify

    notify("KILL SWITCH aktywowany", f"{user}: {body.reason or 'panel'}; anulowano {canceled} zleceń kupna", "high")
    return {"ok": True, "canceled_buy_orders": canceled}


@app.post("/api/kill-switch/release")
def kill_release(body: Totp, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    try:
        rstate.release_kill_switch(s, get_settings(), user, auth.verify_totp(body.totp))
    except rstate.TradingBlocked as e:
        raise HTTPException(403, str(e)) from e
    s.commit()
    return {"ok": True}


@app.post("/api/resume")
def resume(body: Totp, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    try:
        rstate.resume_trading(s, user, auth.verify_totp(body.totp))
    except rstate.TradingBlocked as e:
        raise HTTPException(403, str(e)) from e
    s.commit()
    return {"ok": True}


class ModeIn(BaseModel):
    mode: TradingMode
    totp: str | None = None
    confirmation: str = ""


@app.post("/api/mode")
def mode(body: ModeIn, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    try:
        totp_ok = auth.verify_totp(body.totp) if body.mode.is_live else True
        m = rstate.set_mode(s, get_settings(), body.mode, user, totp_ok=totp_ok, confirmation=body.confirmation)
    except rstate.TradingBlocked as e:
        s.commit()
        raise HTTPException(403, str(e)) from e
    s.commit()
    return {"mode": m.value}


@app.post("/api/mandate/approve")
def mandate(body: Totp, user: str = Depends(auth.current_user), s: Session = Depends(db)):
    try:
        h = rstate.approve_mandate(s, get_settings(), user, auth.verify_totp(body.totp))
    except rstate.TradingBlocked as e:
        raise HTTPException(403, str(e)) from e
    s.commit()
    return {"sha256": h}


class AnalyzeIn(BaseModel):
    symbol: str


_analysis_lock = threading.Lock()


def _run_analysis(symbol: str, user: str) -> None:
    from ..agents.pipeline import DecisionPipeline
    from ..scheduler.jobs import history_provider

    try:
        with session() as s:
            st = get_settings()
            mode = rstate.current_mode(s)
            broker = make_broker(st, s, mode if mode.is_live else TradingMode.PAPER, quotes())
            DecisionPipeline(s, st, broker, quotes(), history_provider(st)).analyze(symbol, actor=user)
    except Exception as e:  # noqa: BLE001
        log.error("analiza na żądanie %s: %s", symbol, type(e).__name__)
        notify("Analiza na żądanie nieudana", f"{symbol}: {describe_error(e)}")
    finally:
        _analysis_lock.release()


@app.post("/api/analyze", status_code=202)
def analyze(body: AnalyzeIn, user: str = Depends(auth.current_user)):
    """Analiza z AI trwa kilka minut — uruchamiana w tle; wynik pojawia się na liście propozycji."""
    st = get_settings()
    if body.symbol not in load_universe(st.universe_file):
        raise HTTPException(400, "Symbol spoza uniwersum")
    if not _analysis_lock.acquire(blocking=False):
        raise HTTPException(409, "Inna analiza jest w toku — poczekaj na jej wynik.")
    threading.Thread(target=_run_analysis, args=(body.symbol, user), daemon=True, name=f"analyze-{body.symbol}").start()
    return {"started": True, "symbol": body.symbol}


# ---------------------------------------------------------- raporty ----------
@app.get("/api/tax/{year}")
def tax_report(year: int, user: str = Depends(auth.current_user), s: Session = Depends(db), fmt: str = "json"):
    """Zestawienie do PIT-38 (FIFO, kursy NBP z dnia przed transakcją). Dla konta testowego — tylko podgląd."""
    from ..audit import tax

    if not 2000 <= year <= utcnow().year:
        raise HTTPException(400, "Niepoprawny rok")
    st = get_settings()
    mode = rstate.current_mode(s)
    try:
        broker = make_broker(st, s, mode if mode.is_live else TradingMode.PAPER, quotes())
        start, end = dt.date(2015, 1, 1), min(dt.date(year, 12, 31), utcnow().date())
        rates = tax.nbp_rate_lookup(start, end)
        rep = tax.pit38(broker.get_fills(start, end), year, rates)
        rep["dividends"] = tax.dividends_pl(broker.get_dividends(dt.date(year, 1, 1), end), year, rates)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Nie udało się przygotować zestawienia: {describe_error(e)}") from e
    rep["account"] = "RZECZYWISTE" if broker.is_live else "TESTOWE (paper) — bez znaczenia podatkowego"
    audit(s, f"user:{user}", "TAX_REPORT_VIEWED", {"year": year, "sales": len(rep["sales"])})
    s.commit()
    if fmt == "csv":
        return Response(tax.to_csv(rep), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="pit38-{year}.csv"'})
    return rep


@app.get("/api/universe")
def universe(user: str = Depends(auth.current_user)):
    return list(load_universe(get_settings().universe_file))


@app.get("/api/backtest")
def backtest(user: str = Depends(auth.current_user)):
    p = ROOT / "var" / "backtest.json"
    if not p.exists():
        raise HTTPException(404, "Brak wyników — uruchom: python -m trading.backtest.report")
    # Starsze pliki mogą zawierać NaN (niedozwolone w JSON) — zamieniamy na null.
    data = json.loads(p.read_text(), parse_constant=lambda _c: None)
    data.pop("walk_forward_logs", None)
    return data


@app.get("/api/audit")
def audit_log(user: str = Depends(auth.current_user), s: Session = Depends(db), limit: int = 200):
    chain = chain_report(s)
    ok, bad = chain["critical"] is None, chain["critical"]
    rows = s.execute(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(min(limit, 1000))).scalars().all()
    return {"chain_ok": ok, "first_bad_id": bad, "forks": chain["forks"],
            "events": [{"id": e.id, "ts": e.ts.isoformat(), "actor": e.actor, "action": e.action, "payload": e.payload}
                       for e in rows]}


@app.get("/api/jobs")
def job_runs(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    """Ostatnie uruchomienia zadań harmonogramu (bez heartbeat i rutynowego monitoringu OK)."""
    from ..db import JobRun

    rows = s.execute(select(JobRun).where(JobRun.job.notin_(["heartbeat"])).order_by(JobRun.id.desc()).limit(300)).scalars().all()
    rows = [r for r in rows if not (r.job == "monitor" and r.status == "OK")][:40]
    return [{"job": r.job, "status": r.status, "started_at": r.started_at.isoformat(),
             "detail": (r.detail or "")[:300] if r.status == "OK" else (r.detail or "").strip().splitlines()[-1][:300] if r.detail else ""}
            for r in rows]


@app.get("/api/costs")
def costs(user: str = Depends(auth.current_user), s: Session = Depends(db)):
    rows = s.execute(select(LLMUsage.agent, func.count(), func.sum(LLMUsage.input_tokens), func.sum(LLMUsage.output_tokens),
                            func.sum(LLMUsage.cost_usd)).group_by(LLMUsage.agent)).all()
    return {"llm_by_agent": [{"agent": a, "calls": n, "input": i, "output": o, "usd": round(c or 0, 4)} for a, n, i, o, c in rows],
            "llm_month_usd": round(month_spend(s), 2), "notifications": recent_notifications()[:50]}


# ---------------------------------------------------------- frontend ---------
WEB = ROOT / "web"
app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


