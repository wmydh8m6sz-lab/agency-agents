"""Ładowanie aktywnych limitów i uniwersum."""

from __future__ import annotations

from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import RiskLimitOverride, utcnow
from ..domain import Instrument
from .limits import RiskLimits, apply_overrides, load_ceilings


def load_universe(path: Path) -> dict[str, Instrument]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {i["symbol"]: Instrument(**i) for i in data.get("instruments", [])}


def load_benchmarks(path: Path) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8")).get("benchmarks", [])


def latest_override(s: Session) -> RiskLimitOverride | None:
    now = utcnow()
    rows = s.execute(select(RiskLimitOverride).order_by(RiskLimitOverride.id.desc())).scalars().all()
    for r in rows:
        eff = r.effective_at if r.effective_at.tzinfo else r.effective_at.replace(tzinfo=now.tzinfo)
        if eff <= now:
            return r
    return None


def active_limits(s: Session, settings: Settings) -> tuple[RiskLimits, RiskLimits, list[str]]:
    """Zwraca (aktywne, sufity, zignorowane_klucze)."""
    ceilings = load_ceilings(settings.risk_limits_file)
    ov = latest_override(s)
    active, ignored = apply_overrides(ceilings, ov.values if ov else None)
    return active, ceilings, ignored
