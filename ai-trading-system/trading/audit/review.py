"""Auditor: kontrole deterministyczne + opcjonalna ocena jakościowa LLM."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.llm import LLM, LLMUnavailable, month_spend
from ..agents.schemas import AuditReport, Finding
from ..config import Settings
from ..db import AuditEvent, EquitySnapshot, Order, Proposal, utcnow
from ..risk.service import active_limits
from .log import audit, chain_report


def deterministic_findings(s: Session, settings: Settings, since: dt.datetime) -> tuple[list[Finding], dict]:
    f: list[Finding] = []
    chain = chain_report(s)
    ok, bad = chain["critical"] is None, chain["critical"]
    if not ok:
        f.append(Finding(severity="critical", title="Naruszona integralność dziennika audytowego",
                         detail=f"Wpis #{bad} ma zmienioną treść albo brakuje jego poprzednika."))
    if chain["forks"]:
        f.append(Finding(severity="warning", title="Rozwidlenia łańcucha dziennika (równoległe zapisy)",
                         detail=f"Wpisy {', '.join('#' + str(i) for i in chain['forks'][:10])}: treść nienaruszona, "
                                "ale dopisane równolegle przez dwa procesy (błąd naprawiony 25.12.2026). "
                                "Nowe rozwidlenia po tej dacie należy wyjaśnić."))
    limits, _, _ = active_limits(s, settings)
    orders = s.execute(select(Order).where(Order.created_at >= since)).scalars().all()
    unknown = [o for o in orders if o.status == "UNKNOWN"]
    if unknown:
        f.append(Finding(severity="critical", title="Zlecenia o nieznanym statusie",
                         detail=", ".join(o.client_order_id for o in unknown)))
    for o in orders:
        if o.side == "BUY" and o.parent_client_order_id is None and o.limit_price is not None:
            val = float(o.quantity * o.limit_price)
            if val > limits.orders.max_order_value * 1.0001:
                f.append(Finding(severity="critical", title="Zlecenie ponad limit wartości",
                                 detail=f"{o.symbol} {val:.2f} > {limits.orders.max_order_value}"))
    rejected = [o for o in orders if o.status == "REJECTED"]
    if len(rejected) >= 3:
        f.append(Finding(severity="warning", title="Wiele odrzuconych zleceń", detail=f"{len(rejected)} w okresie"))
    comm = sum(float(o.commission) for o in orders)
    fx = sum(float(o.fx_cost) for o in orders)
    traded = sum(float(o.filled_qty * (o.avg_fill_price or 0)) for o in orders)
    if traded and (comm + fx) / traded > limits.costs.max_total_cost_pct:
        f.append(Finding(severity="warning", title="Wysokie koszty transakcyjne",
                         detail=f"{(comm + fx) / traded:.3%} obrotu"))
    halts = s.execute(select(func.count(AuditEvent.id)).where(AuditEvent.ts >= since,
                                                              AuditEvent.action == "TRADING_HALTED")).scalar() or 0
    if halts:
        f.append(Finding(severity="warning", title="Automatyczne wstrzymania handlu", detail=f"{halts} w okresie"))
    inj = s.execute(select(func.count(AuditEvent.id)).where(AuditEvent.ts >= since,
                                                            AuditEvent.action == "PROMPT_INJECTION_SUSPECTED")).scalar() or 0
    if inj:
        f.append(Finding(severity="info", title="Wykryte próby manipulacji treściami", detail=f"{inj} źródeł oznaczonych"))
    spend = month_spend(s)
    if spend > 0.8 * settings.llm_monthly_budget_usd:
        f.append(Finding(severity="warning", title="Budżet LLM bliski wyczerpania",
                         detail=f"{spend:.2f} / {settings.llm_monthly_budget_usd:.2f} USD"))
    props = s.execute(select(Proposal).where(Proposal.created_at >= since)).scalars().all()
    eq = s.execute(select(EquitySnapshot).where(EquitySnapshot.ts >= since).order_by(EquitySnapshot.ts)).scalars().all()
    stats = {
        "orders": len(orders), "rejected": len(rejected), "commission": round(comm, 2), "fx_cost": round(fx, 2),
        "proposals": len(props), "executed": sum(p.status == "EXECUTED" for p in props),
        "no_action": sum(p.status == "NO_ACTION" for p in props),
        "blocked_by_risk": sum(p.status == "BLOCKED_BY_RISK" for p in props),
        "return": (float(eq[-1].equity) / float(eq[0].equity) - 1) if len(eq) > 1 else None,
        "llm_month_usd": round(spend, 2), "audit_chain_ok": ok, "audit_chain_forks": chain["forks"],
    }
    return f, stats


def run_review(s: Session, settings: Settings, period_days: int, actor: str = "agent:auditor") -> AuditReport:
    since = utcnow() - dt.timedelta(days=period_days)
    findings, stats = deterministic_findings(s, settings, since)
    status = "critical" if any(x.severity == "critical" for x in findings) else (
        "warning" if any(x.severity == "warning" for x in findings) else "ok")
    report = AuditReport(status=status, findings=findings, recommendations=[],
                         summary=f"Kontrola deterministyczna za {period_days} dni: {stats}")
    try:
        props = s.execute(select(Proposal).where(Proposal.created_at >= since).limit(30)).scalars().all()
        llm_rep = LLM(settings, s).run("auditor", AuditReport, {
            "period_days": period_days, "deterministic_findings": [x.model_dump() for x in findings], "stats": stats,
            "decisions": [{"symbol": p.symbol, "action": p.action, "status": p.status, "confidence": p.confidence,
                           "rationale": p.rationale[:600]} for p in props]}, effort="medium")
        # Ustalenia deterministyczne są nadrzędne — LLM może je tylko uzupełnić.
        report = AuditReport(status=max(status, llm_rep.status, key=["ok", "warning", "critical"].index),
                             findings=findings + llm_rep.findings, recommendations=llm_rep.recommendations,
                             summary=llm_rep.summary)
    except LLMUnavailable:
        pass
    audit(s, actor, "AUDIT_REVIEW", {"period_days": period_days, **report.model_dump()})
    s.commit()
    return report


def ai_vs_quant(s: Session, since: dt.datetime, price_now=None) -> dict:
    """Porównanie decyzji AI z decyzjami „w cieniu” samych reguł ilościowych.

    price_now(symbol) -> float | None: bieżąca cena do policzenia hipotetycznego wyniku
    od momentu decyzji (bez kosztów; miara kierunkowa, nie wynik portfela).
    """
    props = s.execute(select(Proposal).where(Proposal.created_at >= since)).scalars().all()
    rows = []
    for p in props:
        sh = (p.opinions or {}).get("shadow_quant")
        if not sh:
            continue
        ai = (p.opinions.get("cio") or {}).get("action", p.action)
        ref = sh.get("ref_price")
        now = price_now(p.symbol) if price_now else None
        ret = (now / ref - 1) if (now and ref) else None
        rows.append({"symbol": p.symbol, "ai": ai, "quant": sh.get("action"), "ret": ret})

    def avg(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 4) if xs else None

    ai_only = [r for r in rows if r["ai"] == "BUY" and r["quant"] != "BUY"]
    q_only = [r for r in rows if r["quant"] == "BUY" and r["ai"] != "BUY"]
    return {
        "decisions": len(rows),
        "agree": sum(r["ai"] == r["quant"] for r in rows),
        "ai_only_buys": [r["symbol"] for r in ai_only], "ai_only_avg_return": avg([r["ret"] for r in ai_only]),
        "quant_only_buys": [r["symbol"] for r in q_only], "quant_only_avg_return": avg([r["ret"] for r in q_only]),
    }


def ai_vs_quant_text(c: dict) -> str:
    if not c["decisions"]:
        return "AI vs reguły: brak decyzji AI w okresie."
    pct = lambda x: "—" if x is None else f"{x:+.1%}"  # noqa: E731
    return (f"AI vs reguły: {c['decisions']} decyzji, zgodnych {c['agree']}. "
            f"Tylko AI kupiło: {', '.join(c['ai_only_buys']) or '—'} (średnio {pct(c['ai_only_avg_return'])}). "
            f"Tylko reguły kupiłyby: {', '.join(c['quant_only_buys']) or '—'} (średnio {pct(c['quant_only_avg_return'])}).")
