"""Proces decyzyjny — 13 etapów (sekcja 4 specyfikacji).

 1. Zebranie aktualnych danych           (kod: notowanie, świece, fundamenty, wiadomości)
 2. Analiza fundamentalna                 (agent fundamental-analyst)
 3. Analiza techniczna                    (kod liczy wskaźniki → agent technical-analyst)
 4. Analiza wiadomości i sentymentu       (news-analyst, market-sentiment-analyst)
 5. Analiza makroekonomiczna              (macroeconomic-analyst — raz dziennie, współdzielona)
 6. Debata Bull vs Bear                   (bull-researcher, bear-researcher)
 7. Ocena ryzyka                          (silnik ryzyka w kodzie + risk-manager z prawem weta)
 8. Wpływ na portfel                      (kod wylicza rozmiar → portfolio-manager może zmniejszyć)
 9. Decyzja inwestycyjna                  (chief-investment-officer)
10. Zatwierdzenie wg trybu                (RESEARCH / PAPER / LIVE_APPROVAL / LIVE_AUTO)
11. Realizacja                            (OMS — kod)
12. Monitorowanie                         (harmonogram: scheduler/jobs.py)
13. Dziennik audytowy                     (każdy etap)
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import journal
from ..audit.log import audit
from ..backtest import odds as odds_mod
from ..brokers.base import Broker
from ..config import Settings, TradingMode
from ..data import indicators as ind_mod
from ..data import research
from ..data.providers import HistoryProvider, QuoteProvider
from ..data.public import fomc_decision_days
from ..db import Order, Proposal, get_state, set_state, utcnow
from ..domain import OrderIntent, OrderType, Side
from ..execution.oms import OMS, build_snapshot
from ..notify.notifier import notify
from ..risk.service import active_limits, load_universe
from ..risk.state import TradingBlocked, current_mode, mandate_valid
from . import guards, quant
from .llm import LLM, LLMUnavailable
from .sanitize import wrap_untrusted
from .schemas import AnalystReport, CIODecision, DebateCase, MacroReport, PortfolioAssessment, RiskAssessment

log = logging.getLogger("ats.pipeline")
RISK_PER_TRADE = 0.01
REVIEW_EVERY_DAYS = 14  # każda posiadana pozycja dostaje pełną analizę co najmniej co 2 tygodnie  # ryzyko 1% kapitału na pozycję (odległość do stop-loss)


# Kontekst dla agentów przy funduszach spoza akcji (sektor z uniwersum).
ASSET_NOTES = {
    "Gold": ("Fundusz z fizycznym złotem: brak zysków, dywidend i raportów spółki. Cena zależy od realnych stóp "
             "procentowych (niższe = korzystniej), siły dolara, popytu banków centralnych i ucieczki od ryzyka. "
             "W portfelu pełni rolę dywersyfikacji; łączny limit złota jest egzekwowany przez kod."),
    "Bonds": ("Fundusz obligacji skarbowych USA: cena rośnie, gdy rentowności spadają (np. cięcia stóp Fed, "
              "spowolnienie, krach na akcjach), i spada, gdy rosną (inflacja). Dochód = odsetki. Ryzyko kredytowe "
              "minimalne, główne ryzyko to stopy procentowe. Łączny limit obligacji jest egzekwowany przez kod."),
}


def _blind(base: dict, ind: dict) -> dict:
    """Analityk techniczny widzi tylko wykres w liczbach — bez nazwy spółki i sektora. Model nie może
    wtedy „pamiętać” historii znanej spółki z czasu nauki; ceny są przeliczone na indeks (ostatnia = 100)."""
    px = ind.get("price") or 1.0
    price_keys = {"price", "live_price", "high_52w", "low_52w", "atr14", "macd", "macd_signal", "macd_hist"}
    price_keys |= {k for k in ind if k.startswith("sma") and k[3:].isdigit()}
    scaled = {k: (round(v / px * 100, 4) if k in price_keys and isinstance(v, int | float) else v) for k, v in ind.items()}
    return {"as_of": base["as_of"], "symbol": "INSTRUMENT_X",
            "instrument": {"asset_class": base["instrument"]["asset_class"],
                           "asset_type": {"Gold": "złoto", "Bonds": "obligacje skarbowe"}.get(
                               base["instrument"].get("sector"), "akcje")},
            "note": "Instrument zanonimizowany; poziomy cen jako indeks (ostatnie zamknięcie = 100).",
            "indicators": scaled}


def _scale(inst, ind: dict) -> float:
    return ind_mod.vol_scale(ind) if inst is not None and inst.sector in ASSET_NOTES else 1.0


# Twarda reguła (kod): bez nowych zakupów, gdy publikacja wyników wypada w ciągu tylu dni —
# luka cenowa po wynikach „przeskakuje” stop-loss, więc ryzyko pozycji przestaje być znane.
EARNINGS_BLACKOUT_DAYS = 7


@dataclass
class Sources:
    fundamentals = staticmethod(research.fundamentals)
    news = staticmethod(research.news)
    macro = staticmethod(research.macro_snapshot)
    market_news = staticmethod(research.market_news)
    earnings = staticmethod(research.earnings_calendar)
    insiders = staticmethod(research.insiders)
    fomc = staticmethod(fomc_decision_days)


class DecisionPipeline:
    def __init__(self, s: Session, settings: Settings, broker: Broker, quotes: QuoteProvider,
                 history: HistoryProvider, llm: LLM | None = None, sources: Sources | None = None):
        self.s, self.settings, self.broker, self.quotes, self.history = s, settings, broker, quotes, history
        self.llm = llm or LLM(settings, s)
        self.src = sources or Sources()
        self.universe = load_universe(settings.universe_file)
        self.oms = OMS(s, settings, broker, quotes)
        self.llm_used = False

    # ---- pomocnicze --------------------------------------------------------
    def _agent(self, agent: str, schema, payload: dict, fallback, untrusted: str | None = None, effort: str | None = None):
        try:
            out = self.llm.run(agent, schema, payload, untrusted=untrusted, effort=effort)
            self.llm_used = True
            return out, "llm"
        except LLMUnavailable as e:
            log.info("%s: tryb ilościowy (%s)", agent, e)
            return fallback(), "quant"
        except Exception as e:  # noqa: BLE001 — nieoczekiwany błąd AI nie może zatrzymać procesu decyzyjnego
            log.error("%s: nieoczekiwany błąd LLM (%s) — tryb ilościowy", agent, type(e).__name__)
            audit(self.s, "system:llm", "LLM_ERROR", {"agent": agent, "error": type(e).__name__})
            return fallback(), "quant"

    def _cross_asset(self, as_of: dt.date) -> dict:
        """Złoto i obligacje z notowań funduszy (FRED nie publikuje już ceny złota)."""
        out = {}
        for key, sym in (("gold_gld", "GLD"), ("treasury_7_10y_ief", "IEF")):
            try:
                c = self.history.get_daily_bars(sym, as_of - dt.timedelta(days=420), as_of)["close"]
                out[key] = {"price": round(float(c.iloc[-1]), 2), "date": str(c.index[-1].date()),
                            "ret_1m": round(float(c.iloc[-1] / c.iloc[-22] - 1), 4),
                            "ret_3m": round(float(c.iloc[-1] / c.iloc[-64] - 1), 4),
                            "vs_sma200": round(float(c.iloc[-1] / c.tail(200).mean() - 1), 4)}
            except Exception as e:  # noqa: BLE001
                out.setdefault("data_gaps", []).append(f"{sym}: {type(e).__name__}")
        return out

    def macro_report(self, as_of: dt.date) -> MacroReport:
        key = f"macro_{as_of.isoformat()}"
        cached = get_state(self.s, key)
        if cached:
            return MacroReport.model_validate(cached)
        data = self.src.macro(as_of)
        cross = self._cross_asset(as_of)
        data["data_gaps"] = list(data.get("data_gaps", [])) + cross.pop("data_gaps", [])
        data.update(cross)
        set_state(self.s, f"macro_raw_{as_of.isoformat()}", data)
        news = self.src.market_news(utcnow())
        block, flagged = wrap_untrusted(news, max_items=30) if news else (None, 0)
        if flagged:
            audit(self.s, "system:sanitizer", "PROMPT_INJECTION_SUSPECTED", {"source": "market_news", "items": flagged})
        rep, _ = self._agent("macroeconomic-analyst", MacroReport, {**data, "market_news_items": len(news)},
                             lambda: quant.macro(data), untrusted=block, effort="low")
        set_state(self.s, key, rep.model_dump())
        audit(self.s, "agent:macroeconomic_analyst", "MACRO_REPORT", rep.model_dump())
        self.s.commit()
        return rep

    # ---- główny proces dla jednego instrumentu -----------------------------
    def analyze(self, symbol: str, actor: str = "system:scheduler") -> Proposal:
        s, st = self.s, self.settings
        now = utcnow()
        as_of = now.date()
        mode = current_mode(s)
        inst = self.universe.get(symbol)
        prop = Proposal(symbol=symbol, action="HOLD", mode=mode.value, status="ANALYZING",
                        currency=inst.currency if inst else st.base_currency, opinions={})
        s.add(prop)
        s.flush()
        audit(s, actor, "ANALYSIS_STARTED", {"proposal_id": prop.id, "symbol": symbol, "mode": mode.value})

        def finish(status: str, rationale: str) -> Proposal:
            prop.status = status
            prop.rationale = prop.rationale or rationale
            audit(s, "agent:cio", "PROPOSAL_FINAL", {"proposal_id": prop.id, "status": status, "action": prop.action,
                                                     "qty": str(prop.quantity), "confidence": prop.confidence})
            s.commit()
            return prop

        # 1. Dane
        if inst is None:
            return finish("NO_ACTION", "Instrument spoza zatwierdzonego uniwersum.")
        quote = self.quotes.get_quote(symbol)
        if quote is None or (now - quote.ts).total_seconds() > st.max_quote_age_seconds * 4:
            return finish("NO_ACTION", "Brak aktualnego notowania — analiza przerwana (dane nieaktualne).")
        try:
            bars = self.history.get_daily_bars(symbol, as_of - dt.timedelta(days=420), as_of)
        except Exception as e:  # noqa: BLE001
            return finish("NO_ACTION", f"Brak danych historycznych: {type(e).__name__}")
        if len(bars) < 60:
            return finish("NO_ACTION", "Za krótka historia notowań.")
        ind = ind_mod.summarize(bars, partial_last=ind_mod.last_bar_partial(bars, now))
        ind["live_price"] = float(quote.price)
        try:  # siła względna: zwrot instrumentu minus S&P 500 (SPY)
            spy = self.history.get_daily_bars("SPY", as_of - dt.timedelta(days=420), as_of)["close"]
            for n, k in ((63, "3m"), (126, "6m")):
                if len(bars) > n and len(spy) > n:
                    ind[f"rel_strength_vs_spy_{k}"] = round(float(
                        bars["close"].iloc[-1] / bars["close"].iloc[-1 - n] - spy.iloc[-1] / spy.iloc[-1 - n]), 4)
        except Exception as e:  # noqa: BLE001
            log.warning("SPY: brak danych do siły względnej (%s)", type(e).__name__)
        qscore = ind_mod.quant_score(ind, _scale(inst, ind))
        fund = self.src.fundamentals(symbol, as_of) if inst.asset_class.endswith("equity") else {
            "available": False, "reason": "ETF — analiza fundamentalna spółki nie dotyczy"}
        if inst.sector in ASSET_NOTES:
            fund["asset_note"] = ASSET_NOTES[inst.sector]
        if inst.asset_class.endswith("equity"):
            try:
                fund["insiders_90d"] = self.src.insiders(symbol, as_of)
            except Exception as e:  # noqa: BLE001
                fund["insiders_90d"] = {"available": False, "reason": type(e).__name__}
        news = self.src.news(symbol, now)
        news_block, flagged = wrap_untrusted(news)
        if flagged:
            audit(s, "system:sanitizer", "PROMPT_INJECTION_SUSPECTED", {"symbol": symbol, "items": flagged})
        snap = build_snapshot(s, self.broker, now)
        held = snap.positions.get(symbol)
        try:
            earn = self.src.earnings(symbol, as_of) if inst.asset_class.endswith("equity") else {"available": False}
        except Exception as e:  # noqa: BLE001
            earn = {"available": False, "reason": type(e).__name__}
        base = {"as_of": as_of.isoformat(), "symbol": symbol, "instrument": inst.__dict__, "earnings_calendar": earn,
                **({"asset_note": ASSET_NOTES[inst.sector]} if inst.sector in ASSET_NOTES else {})}

        # 2–5. Analitycy
        macro = self.macro_report(as_of)
        reports: dict[str, AnalystReport] = {}
        modes: dict[str, str] = {}
        reports["fundamental"], modes["fundamental"] = self._agent(
            "fundamental-analyst", AnalystReport, {**base, "fundamentals": fund, "price": ind["price"]},
            lambda: quant.fundamental(fund), effort="low")
        reports["technical"], modes["technical"] = self._agent(
            "technical-analyst", AnalystReport, _blind(base, ind), lambda: quant.technical(ind, qscore), effort="low")
        if news:
            reports["news"], modes["news"] = self._agent(
                "news-analyst", AnalystReport, base, lambda: quant.neutral("wiadomości", "LLM niedostępny"),
                untrusted=news_block, effort="low")
        else:
            reports["news"], modes["news"] = quant.neutral("wiadomości", "Brak źródła wiadomości (klucz Alpaca)"), "quant"
        mkt = research_macro_subset(self, as_of)
        reports["sentiment"], modes["sentiment"] = self._agent(
            "market-sentiment-analyst", AnalystReport,
            {**base, "market_indicators": mkt,
             "stock_price_context": {k: ind.get(k) for k in ("price", "live_price", "ret_1m", "ret_3m", "mom_12_1",
                                                             "px_vs_sma50", "px_vs_sma200", "rsi14",
                                                             "dist_52w_high", "volume_vs_avg20", "vol20_ann")}},
            lambda: quant.neutral("sentyment", "Brak danych o sentymencie"),
            untrusted=news_block if news else None, effort="low")
        audit(s, "agent:analysts", "ANALYST_REPORTS", {"proposal_id": prop.id, "modes": modes,
                                                       **{k: v.model_dump() for k, v in reports.items()}})

        # 6. Debata
        rep_payload = {**base, "reports": {k: v.model_dump() for k, v in reports.items()}, "macro": macro.model_dump()}
        qb, qr = quant.debate(reports)
        bull, _ = self._agent("bull-researcher", DebateCase, rep_payload, lambda: qb, effort="low")
        bear, _ = self._agent("bear-researcher", DebateCase, rep_payload, lambda: qr, effort="low")

        # 8 (wyliczenie rozmiaru przez kod — potrzebne do oceny ryzyka)
        limits, _, _ = active_limits(s, st)
        px = quote.price
        atr_pct = Decimal(str(ind.get("atr14_pct") or 0.02))
        sl_pct = min(max(Decimal(2) * atr_pct, Decimal(str(limits.exits.default_stop_loss_pct)) / 2),
                     Decimal(str(limits.exits.max_stop_loss_pct)))
        side = Side.SELL if held else Side.BUY
        risk_off = None
        if side == Side.BUY:
            limit_px = (px * Decimal("1.002")).quantize(Decimal("0.01"))
            eq = snap.equity
            by_risk = eq * Decimal(str(RISK_PER_TRADE)) / sl_pct
            target = min(by_risk, eq * Decimal(str(limits.exposure.max_position_pct)),
                         Decimal(str(limits.orders.max_order_value)))
            risk_off = guards.risk_off(get_state(s, f"macro_raw_{as_of.isoformat()}")) if inst.sector not in ASSET_NOTES else None
            if risk_off:
                target = target / 2
            qty = (target / limit_px).to_integral_value(rounding=ROUND_DOWN)
            stop = (limit_px * (1 - sl_pct)).quantize(Decimal("0.01"))
            tp = (limit_px * (1 + Decimal(str(limits.exits.default_take_profit_pct)))).quantize(Decimal("0.01"))
        else:
            limit_px = (px * Decimal("0.998")).quantize(Decimal("0.01"))
            qty, stop, tp = held.quantity, None, None
        intent = OrderIntent(symbol, side, qty, OrderType.LIMIT, limit_px, inst.currency, qty * limit_px,
                             stop_loss=stop, take_profit=tp, proposal_id=prop.id, asset_class=inst.asset_class)

        corr = {}
        if side == Side.BUY and snap.positions:
            others = {}
            for sym in snap.positions:
                try:
                    others[sym] = self.history.get_daily_bars(sym, as_of - dt.timedelta(days=420), as_of)
                except Exception as e:  # noqa: BLE001
                    log.warning("%s: brak notowań do korelacji (%s)", sym, type(e).__name__)
            corr = guards.correlations(bars, others)
        trade_plan = {"side": side.value, "currency": inst.currency, "entry_limit": str(limit_px), "qty": str(qty),
                      "stop_loss": str(stop) if stop else None, "take_profit": str(tp) if tp else None,
                      "high_52w": ind.get("high_52w"), "low_52w": ind.get("low_52w"),
                      "correlation_with_holdings": corr,
                      **({"risk_off_half_size": risk_off} if side == Side.BUY and risk_off else {})}
        if side == Side.BUY and stop and tp:
            trade_plan.update(stop_pct=round(float(1 - stop / limit_px), 4), take_profit_pct=round(float(tp / limit_px - 1), 4),
                              reward_risk_to_take_profit=round(float((tp - limit_px) / (limit_px - stop)), 2),
                              exit_rules="stop-loss i take-profit składane razem ze zleceniem (bracket); "
                                         "pozycja jest też przeglądana do sprzedaży, gdy ocena ilościowa spadnie poniżej 0")
            if ind.get("high_52w") and ind["high_52w"] > float(limit_px):
                trade_plan["reward_risk_to_52w_high"] = round((ind["high_52w"] - float(limit_px)) / float(limit_px - stop), 2)
            # Realne szanse planu z historii spółki (kod, nie LLM): stop najpierw / cel najpierw / nic.
            try:
                e, sl = float(limit_px), float(stop)
                trade_plan["odds"] = {
                    "to_take_profit_20d": odds_mod.outcome_odds(bars, e, sl, float(tp), horizon=20),
                    "to_take_profit_60d": odds_mod.outcome_odds(bars, e, sl, float(tp), horizon=60),
                }
                if ind.get("high_52w") and ind["high_52w"] > e * 1.01:
                    trade_plan["odds"]["to_52w_high_20d"] = odds_mod.outcome_odds(bars, e, sl, ind["high_52w"], horizon=20)
            except Exception as ex:  # noqa: BLE001 — brak szans nie może zatrzymać analizy
                trade_plan["odds"] = {"available": False, "reason": type(ex).__name__}

        # 7. Ryzyko: silnik (kod) + Risk Manager (weto)
        engine = self.oms.preview(intent) if qty > 0 else None
        engine_ok = bool(engine and engine.approved)
        mandate = yaml.safe_load(st.mandate_file.read_text())
        risk, _ = self._agent("risk-manager", RiskAssessment,
                              {**base, "engine_decision": engine.to_dict() if engine else {"approved": False, "reason": "ilość = 0"},
                               "trade_plan": trade_plan,
                               "bull": bull.model_dump(), "bear": bear.model_dump(), "mode": mode.value,
                               "mandate": mandate if mode == TradingMode.LIVE_AUTO else {"applies": False, "note": "Mandat obowiązuje wyłącznie w trybie LIVE_AUTO. W tym trybie NIE oceniaj zgodności z mandatem ani jego progów; oceniaj propozycję merytorycznie."},
                               "reports": {k: v.model_dump() for k, v in reports.items()}},
                              lambda: quant.risk(engine_ok, bull, bear), effort="medium")
        risk_veto = risk.veto or not engine_ok

        # 8. Portfolio Manager
        port_payload = {"portfolio": {"currency": st.base_currency, "equity": str(snap.equity), "cash": str(snap.cash),
                                      "positions": {k: {"value": str(p.market_value), "sector": p.sector}
                                                    for k, p in snap.positions.items()}},
                        "proposed": {"side": side.value, "qty": str(qty), "value": str(qty * limit_px),
                                     "currency": inst.currency, "stop_loss": str(stop), "take_profit": str(tp),
                                     "sector": inst.sector},
                        "costs": [f"{c.name}: {c.detail}" for c in engine.checks
                                  if c.name in ("commission_limit", "fx_cost_limit", "total_cost_limit")] if engine else None,
                        "fx_note": ("Rachunek i instrument w tej samej walucie — brak przewalutowania przy transakcji."
                                    if inst.currency == st.base_currency else
                                    f"Instrument w {inst.currency}, rachunek w {st.base_currency} — koszt FX w kontrolach silnika."),
                        "limits": limits.exposure.model_dump()}
        pm, _ = self._agent("portfolio-manager", PortfolioAssessment, {**base, **port_payload}, quant.portfolio, effort="low")

        # 9. CIO — z pamięcią: skutki naszych wcześniejszych decyzji (kod, nie LLM)
        try:
            record = journal.track_record(s, self.history, as_of, symbol)
        except Exception as e:  # noqa: BLE001
            record = {"available": False, "reason": type(e).__name__}
        cio_fallback = lambda: quant.cio(qscore * 0.6 + reports["fundamental"].stance * 0.4 if fund.get("available") else qscore,  # noqa: E731
                                         held is not None, risk_veto, macro.stance)
        cio_payload = {**base, "reports": rep_payload["reports"], "macro": macro.model_dump(),
                       "bull": bull.model_dump(), "bear": bear.model_dump(), "risk_assessment": risk.model_dump(),
                       "trade_plan": trade_plan, "track_record": record,
                       "engine_approved": engine_ok, "portfolio_assessment": pm.model_dump(),
                       "position": {"held": bool(held), "qty": str(held.quantity) if held else "0"},
                       "proposed_action": side.value, "mode": mode.value}
        cio, cio_mode = self._agent("chief-investment-officer", CIODecision, cio_payload, cio_fallback, effort="medium")
        second = None
        if cio_mode == "llm" and cio.action == "BUY":
            # Druga, niezależna opinia CIO: kupujemy tylko, gdy obie są zgodne (mniej przypadkowych zakupów).
            second, mode2 = self._agent("chief-investment-officer", CIODecision, cio_payload,
                                        lambda: cio, effort="medium")
            if mode2 == "llm" and second.action != "BUY":
                cio = cio.model_copy(update={
                    "action": "HOLD", "confidence": min(cio.confidence, second.confidence),
                    "rationale": cio.rationale + f" [Druga opinia CIO: {second.action} — brak zgody, więc TRZYMAJ. "
                                                 f"{second.rationale[:300]}]"})
            elif mode2 == "llm":
                cio = cio.model_copy(update={"confidence": round(min(cio.confidence, second.confidence), 2),
                                             "quantity_fraction": min(cio.quantity_fraction, second.quantity_fraction)})
        if cio_mode == "llm":
            # Decyzja „w cieniu”: co zrobiłyby same reguły ilościowe (bez żadnego wkładu LLM).
            raw_macro = get_state(s, f"macro_raw_{as_of.isoformat()}")
            q_macro = quant.macro(raw_macro).stance if raw_macro else 0.0
            q_fund = quant.fundamental(fund).stance
            q_veto = quant.risk(engine_ok, qb, qr).veto or not engine_ok
            q = quant.cio(qscore * 0.6 + q_fund * 0.4 if fund.get("available") else qscore,
                          held is not None, q_veto, q_macro)
            prop.opinions = {**(prop.opinions or {}), "shadow_quant": {
                "action": q.action, "confidence": q.confidence, "rationale": q.rationale, "ref_price": float(px)}}
            audit(s, "system:shadow", "SHADOW_QUANT_DECISION", {"proposal_id": prop.id, "symbol": symbol,
                                                                "action": q.action, "ref_price": float(px)})
        # Twarde reguły nad decyzją modelu:
        if risk_veto and cio.action == "BUY":
            cio.action, cio.rationale = "HOLD", cio.rationale + " [Zablokowane: weto Risk Managera / silnika ryzyka]"
        if cio.action == "SELL" and not held:
            cio.action = "HOLD"  # brak krótkiej sprzedaży
        if cio.action == "BUY" and held:
            cio.action = "HOLD"  # dokupywanie poza zakresem v1 (prostsza kontrola ekspozycji)
        if cio.action == "BUY" and earn.get("available") and earn["days_to_next"] <= EARNINGS_BLACKOUT_DAYS:
            cio.action = "HOLD"
            cio.rationale += (f" [Zablokowane regułą: szacowana publikacja wyników {earn['next_estimate']} "
                              f"(za {earn['days_to_next']} dni) — bez nowych zakupów {EARNINGS_BLACKOUT_DAYS} dni przed wynikami]")
        if cio.action == "BUY":
            for why in (guards.cooldown(s, symbol, as_of), guards.correlation_block(corr), guards.fomc_day(as_of, self._fomc())):
                if why:
                    cio.action = "HOLD"
                    cio.rationale += f" [Zablokowane regułą: {why}]"
                    break
        final_qty = Decimal(0)
        if cio.action in ("BUY", "SELL"):
            frac = Decimal(str(min(cio.quantity_fraction, pm.size_multiplier if cio.action == "BUY" else 1.0)))
            final_qty = (qty * frac).to_integral_value(rounding=ROUND_DOWN)
            if final_qty <= 0:
                cio.action = "HOLD"

        prop.action = cio.action
        prop.quantity = final_qty
        prop.limit_price = limit_px if cio.action != "HOLD" else None
        prop.stop_loss = stop if cio.action == "BUY" else None
        prop.take_profit = tp if cio.action == "BUY" else None
        prop.confidence = cio.confidence
        prop.rationale = cio.rationale
        prop.opinions = {
            **({"shadow_quant": prop.opinions["shadow_quant"]} if (prop.opinions or {}).get("shadow_quant") else {}),
            "analysts": {k: v.model_dump() for k, v in reports.items()}, "analyst_modes": modes,
            "macro": macro.model_dump(), "bull": bull.model_dump(), "bear": bear.model_dump(),
            "risk_manager": risk.model_dump(), "portfolio_manager": pm.model_dump(), "cio": cio.model_dump(),
            **({"cio_second_opinion": second.model_dump()} if second is not None else {}),
            "cio_mode": cio_mode, "indicators": ind, "quant_score": qscore, "ref_price": float(px),
        }
        prop.risk_decision = engine.to_dict() if engine else {}
        audit(s, "agent:cio", "CIO_DECISION", {"proposal_id": prop.id, **cio.model_dump()})

        if cio.action == "HOLD":
            return finish("NO_ACTION", cio.rationale)

        # 10. Zatwierdzenie wg trybu
        prop.expires_at = now + dt.timedelta(minutes=limits.approval.proposal_ttl_minutes)
        if mode == TradingMode.RESEARCH:
            return finish("RESEARCH_ONLY", cio.rationale)
        if mode == TradingMode.PAPER:
            prop.status, prop.decided_by, prop.decided_at = "APPROVED", "system:paper_auto", now
        elif mode == TradingMode.LIVE_APPROVAL:
            notify("Nowa propozycja do zatwierdzenia",
                   f"{cio.action} {final_qty} {symbol} @ {limit_px} {inst.currency} (pewność {cio.confidence:.0%})")
            return finish("PENDING_APPROVAL", cio.rationale)
        elif mode == TradingMode.LIVE_AUTO:
            ok, why = self._within_mandate(cio, risk, symbol, mandate)
            if not ok:
                notify("Propozycja poza mandatem — wymaga zatwierdzenia", f"{symbol}: {why}")
                return finish("PENDING_APPROVAL", f"{cio.rationale} [Poza mandatem: {why}]")
            prop.status, prop.decided_by, prop.decided_at = "APPROVED", "system:mandate", now
        audit(s, prop.decided_by or "system", "PROPOSAL_APPROVED", {"proposal_id": prop.id})
        s.commit()

        # 11. Realizacja
        return self.execute(prop)

    def execute(self, prop: Proposal, actor: str = "agent:execution") -> Proposal:
        inst = self.universe[prop.symbol]
        side = Side(prop.action)
        if side == Side.SELL:
            # Zamknięcie pozycji: najpierw anulujemy jej zlecenia ochronne (stop-loss/take-profit),
            # inaczej broker zablokuje ilość, a kontrola duplikatów odrzuci sprzedaż.
            for o in self.broker.get_account().open_orders:
                if o.get("symbol") == prop.symbol and o.get("side") == "SELL" and o.get("client_order_id"):
                    self.broker.cancel_order(o["client_order_id"])
                    audit(self.s, actor, "PROTECTIVE_ORDER_CANCELED", {"client_order_id": o["client_order_id"]})
        intent = OrderIntent(prop.symbol, side, prop.quantity, OrderType.LIMIT, prop.limit_price, prop.currency,
                             prop.quantity * prop.limit_price, stop_loss=prop.stop_loss, take_profit=prop.take_profit,
                             proposal_id=prop.id, asset_class=inst.asset_class)
        try:
            order = self.oms.place(intent, actor)
            tag = "RZECZYWISTE" if self.broker.is_live else "PAPER"
            what = "Kupno" if side == Side.BUY else "Sprzedaż"
            stop = f", stop-loss {prop.stop_loss}" if side == Side.BUY and prop.stop_loss else ""
            notify(f"[{tag}] Zlecenie: {what} {prop.symbol}",
                   f"{prop.quantity} szt., limit {prop.limit_price} {prop.currency}{stop}. Status: {order.status}")
            if side == Side.BUY and order.status == "FILLED" and prop.stop_loss and not self.broker.name == "alpaca":
                # Broker paper/IBKR-bez-bracket: osobne zlecenie stop-loss chroniące pozycję.
                self.oms_stop(prop, order.client_order_id)
        except TradingBlocked as e:
            prop.status = "BLOCKED_BY_RISK" if "ryzyka" in str(e) else "BLOCKED"
            prop.rationale += f"\n[Realizacja zablokowana: {e}]"
            audit(self.s, actor, "EXECUTION_BLOCKED", {"proposal_id": prop.id, "reason": str(e)})
            self.s.commit()
        return prop

    def oms_stop(self, prop: Proposal, parent_cid: str) -> None:
        if self.broker.name == "ibkr":
            return  # IBKR: stop-loss dołączany jako zlecenie podrzędne w adapterze
        cid = parent_cid + "-SL"
        intent = OrderIntent(prop.symbol, Side.SELL, prop.quantity, OrderType.STOP, None, prop.currency, Decimal(0),
                             stop_loss=prop.stop_loss)
        r = self.broker.submit_order(cid, intent)
        self.s.add(Order(client_order_id=cid, proposal_id=prop.id, broker=self.broker.name, is_live=self.broker.is_live,
                         symbol=prop.symbol, side="SELL", order_type="stop", quantity=prop.quantity,
                         stop_price=prop.stop_loss, currency=prop.currency, status=r.status,
                         broker_order_id=r.broker_order_id, parent_client_order_id=parent_cid))
        audit(self.s, "agent:execution", "STOP_LOSS_PLACED", {"proposal_id": prop.id, "stop": str(prop.stop_loss)})
        self.s.commit()

    def _within_mandate(self, cio: CIODecision, risk: RiskAssessment, symbol: str, mandate: dict) -> tuple[bool, str]:
        ok, why = mandate_valid(self.s, self.settings)
        if not ok:
            return False, why
        if cio.action not in mandate.get("allowed_actions", []):
            return False, f"akcja {cio.action} poza mandatem"
        if cio.confidence < float(mandate.get("min_confidence", 1)):
            return False, f"pewność {cio.confidence:.2f} < {mandate.get('min_confidence')}"
        if risk.bull_bear_margin < float(mandate.get("min_bull_bear_margin", 1)):
            return False, f"przewaga bull/bear {risk.bull_bear_margin:.2f} za mała"
        if cio.action == "BUY":
            week_ago = utcnow() - dt.timedelta(days=7)
            n = self.s.execute(select(func.count(Proposal.id)).where(
                Proposal.created_at >= week_ago, Proposal.action == "BUY", Proposal.status == "EXECUTED")).scalar() or 0
            if n >= int(mandate.get("max_new_positions_per_week", 0)):
                return False, "limit nowych pozycji w tygodniu"
        return True, "OK"

    # ---- cykl dla całego uniwersum (pre-screening oszczędza tokeny) ---------
    def _llm_slots(self, as_of: dt.date, cap: int) -> int:
        """Ile pełnych analiz AI można dziś zrobić, żeby budżet miesięczny starczył do końca miesiąca.

        (budżet × 0,9 − wydane) / pozostałe sesje / średni koszt analizy; 10% rezerwy na raporty i makro.
        Twarda blokada budżetu w LLM działa niezależnie — to tylko równomierne rozłożenie wydatków."""
        if not self.settings.llm_enabled:
            return cap
        from .. import market_calendar
        from .llm import month_spend

        left = self.settings.llm_monthly_budget_usd * 0.9 - month_spend(self.s)
        d, sessions = as_of, 0
        while d.month == as_of.month:
            sessions += market_calendar.is_trading_day(d)
            d += dt.timedelta(days=1)
        from ..db import LLMUsage

        since = utcnow() - dt.timedelta(days=30)
        cost = self.s.execute(select(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0)).where(
            LLMUsage.ts >= since, LLMUsage.agent.not_in(["macroeconomic-analyst", "auditor"]))).scalar() or 0.0
        n = sum(1 for op in self.s.execute(select(Proposal.opinions).where(Proposal.created_at >= since)).scalars()
                if (op or {}).get("cio_mode") == "llm")
        avg = cost / n if n >= 3 and cost > 0 else 1.2  # średni koszt jednej pełnej analizy spółki
        return int(max(1, min(cap, left / max(sessions, 1) / float(avg))))

    def _fomc(self) -> list[dt.date]:
        try:
            return self.src.fomc()
        except Exception as e:  # noqa: BLE001
            log.warning("Kalendarz FOMC niedostępny (%s)", type(e).__name__)
            return []

    def _days_since_analysis(self, symbol: str, as_of: dt.date) -> int:
        last = self.s.execute(select(Proposal.created_at).where(Proposal.symbol == symbol)
                              .order_by(Proposal.id.desc()).limit(1)).scalar()
        return 9999 if last is None else (as_of - last.date()).days

    def run_cycle(self, max_candidates: int = 3, actor: str = "system:scheduler") -> list[Proposal]:
        as_of = utcnow().date()
        scored = []
        for sym in self.universe:
            try:
                bars = self.history.get_daily_bars(sym, as_of - dt.timedelta(days=420), as_of)
                if len(bars) >= 60:
                    ind = ind_mod.summarize(bars)
                    scored.append((ind_mod.quant_score(ind, _scale(self.universe[sym], ind)), sym))
            except Exception as e:  # noqa: BLE001
                log.warning("%s: brak danych (%s)", sym, type(e).__name__)
        held = set(build_snapshot(self.s, self.broker).positions)
        scored.sort(reverse=True)
        # Przegląd posiadanych: słaby wynik ilościowy ALBO brak analizy od REVIEW_EVERY_DAYS (nic nie leży bez nadzoru).
        # Przegląd ma pierwszeństwo przed nowymi zakupami (ochrona kapitału), zakupy biorą resztę dziennej puli AI.
        stale = {sym for sym in held if self._days_since_analysis(sym, as_of) >= REVIEW_EVERY_DAYS}
        sells = [sym for sc, sym in scored if sym in held and (sc < 0 or sym in stale)][:max_candidates]
        slots = self._llm_slots(as_of, max_candidates)
        buys = [sym for sc, sym in scored if sc > 0.25 and sym not in held][:max(1, slots - len(sells))]
        audit(self.s, actor, "CYCLE_SCREEN", {"scores": {sym: sc for sc, sym in scored}, "candidates": buys,
                                              "review_held": sells, "llm_slots": slots})
        self.s.commit()
        return [self.analyze(sym, actor) for sym in buys + sells]


def research_macro_subset(p: DecisionPipeline, as_of: dt.date) -> dict:
    """Wskaźniki rynkowe dla analityka sentymentu (z raportu makro w cache)."""
    raw = get_state(p.s, f"macro_raw_{as_of.isoformat()}")
    if not raw:
        try:
            raw = p.src.macro(as_of)
        except Exception:  # noqa: BLE001
            raw = {}
        set_state(p.s, f"macro_raw_{as_of.isoformat()}", raw)
    return {k: raw.get(k) for k in ("vix", "vix_1m_change", "nasdaq_vs_sma200", "nasdaq_ret_3m")}
