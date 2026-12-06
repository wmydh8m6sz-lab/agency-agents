"""Schematy wyjść agentów (structured outputs). Walidowane przez Pydantic."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AnalystReport(BaseModel):
    stance: float = Field(ge=-1, le=1, description="-1 bardzo negatywnie … +1 bardzo pozytywnie")
    confidence: float = Field(ge=0, le=1)
    summary: str
    key_points: list[str]
    risks: list[str]
    data_quality: Literal["good", "partial", "poor"]
    data_gaps: list[str]


class MacroReport(BaseModel):
    regime: Literal["expansion", "slowdown", "recession", "recovery", "uncertain"]
    stance: float = Field(ge=-1, le=1)
    confidence: float = Field(ge=0, le=1)
    summary: str
    sector_tilts: dict[str, float]
    fx_view_usdpln: str
    risks: list[str]
    data_gaps: list[str]


class Argument(BaseModel):
    claim: str
    evidence: str
    strength: float = Field(ge=0, le=1)


class DebateCase(BaseModel):
    arguments: list[Argument]
    catalysts: list[str]
    rebuttals: list[str]
    overall_strength: float = Field(ge=0, le=1)


class RiskAssessment(BaseModel):
    veto: bool
    risk_level: Literal["low", "medium", "high", "extreme"]
    bull_bear_margin: float = Field(ge=-1, le=1)
    summary: str
    concerns: list[str]


class PortfolioAssessment(BaseModel):
    fit: Literal["good", "neutral", "poor"]
    size_multiplier: float = Field(ge=0, le=1)
    summary: str
    concerns: list[str]


class CIODecision(BaseModel):
    action: Literal["BUY", "SELL", "HOLD"]
    confidence: float = Field(ge=0, le=1)
    quantity_fraction: float = Field(ge=0, le=1)
    rationale: str
    invalidation: list[str]
    key_risks: list[str]


class Finding(BaseModel):
    severity: Literal["info", "warning", "critical"]
    title: str
    detail: str


class AuditReport(BaseModel):
    status: Literal["ok", "warning", "critical"]
    findings: list[Finding]
    recommendations: list[str]
    summary: str
