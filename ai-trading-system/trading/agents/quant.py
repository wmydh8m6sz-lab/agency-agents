"""Tryb ilościowy (bez LLM): deterministyczne odpowiedniki agentów.

Używany, gdy brak klucza API, przekroczono budżet LLM lub API jest niedostępne.
Dzięki temu system działa (i jest testowalny) bez kosztów, a LLM jest warstwą
interpretacyjną, nie krytyczną zależnością.
"""

from __future__ import annotations

from .schemas import AnalystReport, Argument, CIODecision, DebateCase, MacroReport, PortfolioAssessment, RiskAssessment

NOTE = "Tryb ilościowy (bez LLM)"


def technical(ind: dict, score: float) -> AnalystReport:
    pts = []
    if ind.get("px_vs_sma200") is not None:
        pts.append(f"Cena {'powyżej' if ind['px_vs_sma200'] > 0 else 'poniżej'} SMA200 ({ind['px_vs_sma200']:+.1%})")
    if ind.get("rsi14") is not None:
        pts.append(f"RSI14 = {ind['rsi14']:.0f}")
    if ind.get("mom_12_1") is not None:
        pts.append(f"Momentum 12-1: {ind['mom_12_1']:+.1%}")
    return AnalystReport(stance=score, confidence=0.45, summary=f"{NOTE}: wynik techniczny {score:+.2f}",
                         key_points=pts, risks=["Sygnały techniczne mają ograniczoną moc prognostyczną"],
                         data_quality="good" if ind.get("bars", 0) > 250 else "partial", data_gaps=[])


def fundamental(f: dict) -> AnalystReport:
    if not f.get("available") or len(f.get("annual", [])) < 2:
        return AnalystReport(stance=0, confidence=0.1, summary=f"{NOTE}: brak danych fundamentalnych",
                             key_points=[], risks=[], data_quality="poor",
                             data_gaps=[f.get("reason", "brak danych")])
    a, b = f["annual"][-1], f["annual"][-2]
    s, pts = 0.0, []
    if a.get("revenue") and b.get("revenue"):
        g = a["revenue"] / b["revenue"] - 1
        s += max(-1, min(1, g * 4)) * 0.4
        pts.append(f"Przychody r/r {g:+.1%}")
    if a.get("net_income") and a.get("revenue"):
        m = a["net_income"] / a["revenue"]
        s += max(-1, min(1, m * 5)) * 0.3
        pts.append(f"Marża netto {m:.1%}")
    if a.get("long_term_debt") is not None and a.get("equity"):
        de = a["long_term_debt"] / a["equity"] if a["equity"] > 0 else 9
        s += (-0.3 if de > 2 else 0.1)
        pts.append(f"Dług długoterminowy / kapitał {de:.2f}")
    return AnalystReport(stance=round(max(-1, min(1, s)), 3), confidence=0.4, summary=f"{NOTE}: ocena fundamentalna",
                         key_points=pts, risks=["Brak oceny wyceny względem sektora w trybie ilościowym"],
                         data_quality="partial", data_gaps=[])


def neutral(name: str, gap: str) -> AnalystReport:
    return AnalystReport(stance=0, confidence=0.1, summary=f"{NOTE}: {name} — brak analizy",
                         key_points=[], risks=[], data_quality="poor", data_gaps=[gap])


def macro(m: dict) -> MacroReport:
    s = 0.0
    if (m.get("nasdaq_vs_sma200") or {}).get("value") is not None:
        s += 0.5 if m["nasdaq_vs_sma200"]["value"] > 0 else -0.5
    if (m.get("vix") or {}).get("value") is not None:
        s += -0.3 if m["vix"]["value"] > 30 else 0.1
    if m.get("curve_10y_3m") is not None and m["curve_10y_3m"] < 0:
        s -= 0.2
    regime = "expansion" if s > 0.3 else ("slowdown" if s < -0.3 else "uncertain")
    return MacroReport(regime=regime, stance=round(max(-1, min(1, s)), 2), confidence=0.35,
                       summary=f"{NOTE}: reżim wg trendu rynku, VIX i krzywej", sector_tilts={},
                       fx_view_usdpln="brak oceny", risks=[], data_gaps=m.get("data_gaps", []))


def debate(reports: dict[str, AnalystReport]) -> tuple[DebateCase, DebateCase]:
    pos = [Argument(claim=f"{k}: {r.summary}", evidence="; ".join(r.key_points[:2]), strength=min(1, abs(r.stance)))
           for k, r in reports.items() if r.stance > 0.1]
    neg = [Argument(claim=f"{k}: {r.summary}", evidence="; ".join(r.risks[:2] or r.key_points[:2]), strength=min(1, abs(r.stance)))
           for k, r in reports.items() if r.stance < -0.1]
    st = lambda a: round(sum(x.strength for x in a) / max(len(reports), 1), 3)  # noqa: E731
    return (DebateCase(arguments=pos, catalysts=[], rebuttals=[], overall_strength=st(pos)),
            DebateCase(arguments=neg, catalysts=[], rebuttals=[], overall_strength=st(neg)))


def risk(engine_ok: bool, bull: DebateCase, bear: DebateCase) -> RiskAssessment:
    margin = round(bull.overall_strength - bear.overall_strength, 3)
    return RiskAssessment(veto=not engine_ok, risk_level="medium" if engine_ok else "high",
                          bull_bear_margin=max(-1, min(1, margin)),
                          summary=f"{NOTE}: weto={'tak' if not engine_ok else 'nie'}", concerns=[])


def portfolio() -> PortfolioAssessment:
    return PortfolioAssessment(fit="neutral", size_multiplier=1.0, summary=f"{NOTE}: rozmiar wg kodu", concerns=[])


def cio(score: float, held: bool, risk_veto: bool, macro_stance: float) -> CIODecision:
    combined = 0.75 * score + 0.25 * macro_stance
    if risk_veto:
        return CIODecision(action="HOLD", confidence=0.5, quantity_fraction=0, rationale=f"{NOTE}: weto ryzyka.",
                           invalidation=[], key_risks=[])
    if combined > 0.35 and not held:
        return CIODecision(action="BUY", confidence=round(min(0.5 + combined / 2, 0.8), 2), quantity_fraction=1.0,
                           rationale=f"{NOTE}: łączny wynik {combined:+.2f} powyżej progu 0,35.",
                           invalidation=["Spadek ceny poniżej SMA200", "Uruchomienie stop-loss"], key_risks=[])
    if combined < -0.25 and held:
        return CIODecision(action="SELL", confidence=round(min(0.5 - combined / 2, 0.8), 2), quantity_fraction=1.0,
                           rationale=f"{NOTE}: łączny wynik {combined:+.2f} poniżej progu −0,25.",
                           invalidation=["Powrót ceny powyżej SMA50"], key_risks=[])
    return CIODecision(action="HOLD", confidence=0.5, quantity_fraction=0,
                       rationale=f"{NOTE}: brak wystarczającego sygnału (wynik {combined:+.2f}).",
                       invalidation=[], key_risks=[])
