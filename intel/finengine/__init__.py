"""TradeResearch Phase 4 — fundamental analysis engine.

A reliable, provider-independent engine that turns VALIDATED, normalised financial
data (the Phase 3 `intel/finstore` model) into traceable fundamental analysis for
Indian listed companies. Pure standard library; no network, no provider import, no
frontend. The dependency points one way only:

    finstore (model/validation)  →  finengine.access  →  calculation modules
                                                        →  sectors / scoring / findings
                                                        →  engine (orchestrator)

Nothing here imports a concrete data provider or the curated-scalar scoring engine
in `intel/fundamentals.py`; the same normalised statements produce the same result
regardless of which provider originally supplied them.

Design guarantees (brief §§5,6,7):
  * A missing value is NOT_AVAILABLE, never 0; an invalid denominator is flagged.
  * Every metric carries its formula, inputs, periods, basis, provenance and a
    transparent data-quality class.
  * Metrics are CALCULATED vs REPORTED; nothing is ESTIMATED in this phase.
  * No universal 0–100 score by default — scoring is per-metric and explainable.
  * Sector-specific frameworks; no single universal model is forced on every company.
"""

METHODOLOGY_VERSION = "finengine-v0.1"

from .metrics import (DataQuality, MetricKind, MetricResult, MetricStatus,  # noqa: E402,F401
                      worst_quality)
from .access import CompanyFinancials, from_store                           # noqa: E402,F401
from .valuation import MarketData                                           # noqa: E402,F401
from .sectors import SectorFramework, classify                             # noqa: E402,F401
from .engine import analyse_company, analyse_from_store                     # noqa: E402,F401
