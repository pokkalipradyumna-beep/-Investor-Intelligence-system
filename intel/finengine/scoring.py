"""Phase 4 §7 — scoring scaffold (deliberately NOT a universal 0–100 score).

The brief is explicit: do not ship a universal composite score before the
definitions, sector benchmarks, weighting and missing-data treatment are
established and defensible. This module therefore provides the *scaffolding* —
benchmark definitions, an explainable per-metric assessment, and a missing-data
policy — and returns the individual assessments, NOT a single number.

Rules enforced here:
  * A missing metric is `UNSCORED`, never a zero and never a penalty.
  * A metric is only assessed against a benchmark that is defined for its sector.
  * Every assessment carries the benchmark it used, so it is fully explainable.
  * `composite()` returns None with its reason unless EXPLICIT weights are supplied
    AND enough metrics are present — the engine does not invent a headline score.
"""
import dataclasses as _dc
from typing import Any, Dict, List, Optional, Tuple

from .metrics import MetricResult
from .sectors import SectorFramework

# Benchmark bands per metric: (good_at_or_beyond, weak_beyond), direction "higher"
# means higher is better. These are DEFINED, documented defaults — not calibrated
# truth; they are transparent and overridable. Metrics with no entry are reported,
# never scored (honesty over false precision).
BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "roe":            {"good": 18, "weak": 10, "dir": "higher", "unit": "%"},
    "roce":           {"good": 15, "weak": 10, "dir": "higher", "unit": "%"},
    "net_margin":     {"good": 12, "weak": 4,  "dir": "higher", "unit": "%"},
    "operating_margin": {"good": 15, "weak": 6, "dir": "higher", "unit": "%"},
    "revenue_cagr":   {"good": 12, "weak": 4,  "dir": "higher", "unit": "%"},
    "net_profit_cagr": {"good": 12, "weak": 4, "dir": "higher", "unit": "%"},
    "debt_to_equity": {"good": 0.5, "weak": 1.5, "dir": "lower", "unit": "x"},
    "interest_coverage": {"good": 4, "weak": 2, "dir": "higher", "unit": "x"},
    "current_ratio":  {"good": 1.5, "weak": 1.0, "dir": "higher", "unit": "x"},
    "cfo_to_pat":     {"good": 0.9, "weak": 0.6, "dir": "higher", "unit": "x"},
    # lenders
    "nim":            {"good": 3.5, "weak": 2.5, "dir": "higher", "unit": "%"},
    "gnpa_pct":       {"good": 2.0, "weak": 4.0, "dir": "lower", "unit": "%"},
    "nnpa_pct":       {"good": 0.8, "weak": 1.5, "dir": "lower", "unit": "%"},
    "capital_adequacy": {"good": 15, "weak": 12, "dir": "higher", "unit": "%"},
    "credit_cost":    {"good": 0.8, "weak": 2.0, "dir": "lower", "unit": "%"},
}


# ─────────────────────── sector-specific weighting (opt-in) ───────────────────────
# Brief §8 asks us to ESTABLISH defensible sector weighting before any score —
# not to emit a universal score by default. These are documented, transparent
# weight profiles the caller may opt into; they reference only metrics that have a
# benchmark above, so an un-benchmarkable metric is never silently weighted. Nothing
# here is emitted unless the caller explicitly requests a sector-weighted composite.
_INDUSTRIAL_WEIGHTS = {
    "roe": 2.0, "roce": 2.0, "net_margin": 1.5, "operating_margin": 1.0,
    "revenue_cagr": 1.5, "net_profit_cagr": 1.5, "debt_to_equity": 1.5,
    "interest_coverage": 1.0, "cfo_to_pat": 1.5, "current_ratio": 0.5,
}
_LENDER_WEIGHTS = {
    "roe": 2.0, "net_profit_cagr": 1.5, "nim": 2.0, "gnpa_pct": 2.0,
    "nnpa_pct": 1.5, "capital_adequacy": 2.0, "credit_cost": 1.5,
}
SECTOR_WEIGHTS: Dict[str, Dict[str, float]] = {
    "banks": _LENDER_WEIGHTS, "nbfc": _LENDER_WEIGHTS,
    "it": _INDUSTRIAL_WEIGHTS, "fmcg": _INDUSTRIAL_WEIGHTS,
    "manufacturing": _INDUSTRIAL_WEIGHTS, "infrastructure": _INDUSTRIAL_WEIGHTS,
    "pharma": _INDUSTRIAL_WEIGHTS, "energy": _INDUSTRIAL_WEIGHTS,
    "real_estate": _INDUSTRIAL_WEIGHTS, "other": _INDUSTRIAL_WEIGHTS,
    # insurance deliberately has no default profile: too few of its disclosed
    # metrics carry a defensible benchmark, so a weighted score would be fragile.
}


def default_weights(fw: "SectorFramework") -> Optional[Dict[str, float]]:
    """The documented weight profile for a framework, or None where none is
    defensible (then `composite` declines to produce a score — by design)."""
    return SECTOR_WEIGHTS.get(fw.key)


@_dc.dataclass
class Assessment:
    metric: str
    value: Optional[float]
    rating: str                   # GOOD | ADEQUATE | WEAK | UNSCORED
    benchmark: Optional[Dict[str, Any]]
    reason: str


def assess_one(name: str, m: Optional[MetricResult]) -> Assessment:
    bm = BENCHMARKS.get(name)
    if bm is None:
        return Assessment(name, (m.value if m else None), "UNSCORED", None,
                          "no defensible benchmark defined for this metric")
    if m is None or not m.ok:
        return Assessment(name, None, "UNSCORED", bm,
                          "metric not available — not scored, not penalised")
    v = m.value
    if bm["dir"] == "higher":
        rating = "GOOD" if v >= bm["good"] else "WEAK" if v < bm["weak"] else "ADEQUATE"
    else:
        rating = "GOOD" if v <= bm["good"] else "WEAK" if v > bm["weak"] else "ADEQUATE"
    return Assessment(name, v, rating, bm,
                      "%s %s vs good %s / weak %s (%s is better)"
                      % (v, bm["unit"], bm["good"], bm["weak"], bm["dir"]))


def assess(fw: SectorFramework, flat_metrics: Dict[str, MetricResult]
           ) -> List[Assessment]:
    """Assess ONLY the metrics the sector framework applies, each against its own
    benchmark. Returns per-metric assessments — never a single score."""
    names = list(fw.applies) + list(fw.specific)
    seen, out = set(), []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        out.append(assess_one(name, flat_metrics.get(name)))
    return out


def composite(assessments: List[Assessment],
              weights: Optional[Dict[str, float]] = None,
              min_scored: int = 5) -> Tuple[Optional[float], str]:
    """A composite score ONLY when explicit weights are supplied and enough metrics
    are scored. Otherwise returns (None, reason) — the engine will not fabricate a
    headline number. Score is the weighted mean of GOOD=1 / ADEQUATE=0.5 / WEAK=0
    over the scored, weighted metrics, rescaled to 0–100.
    """
    if not weights:
        return None, ("no composite produced: explicit, defensible weights were not "
                      "supplied (brief §7 — no universal score by default)")
    pts = {"GOOD": 1.0, "ADEQUATE": 0.5, "WEAK": 0.0}
    num = den = scored = 0.0
    for a in assessments:
        w = weights.get(a.metric)
        if w is None or a.rating == "UNSCORED":
            continue
        num += pts[a.rating] * w
        den += w
        scored += 1
    if scored < min_scored or den <= 0:
        return None, ("no composite produced: only %d metrics scored (min %d) — a "
                      "missing metric is never treated as a poor score"
                      % (int(scored), min_scored))
    return round(100.0 * num / den, 1), ("weighted over %d scored metrics" % int(scored))


def limitations() -> List[str]:
    return [
        "Benchmarks are documented defaults, not calibrated against a sector "
        "distribution; they are transparent and overridable.",
        "No universal 0–100 score is emitted by default; a composite requires "
        "explicit weights (or an opt-in sector weight profile) and a minimum "
        "number of scored metrics.",
        "Sector weight profiles are documented defaults; insurance has none, so a "
        "sector-weighted composite is declined there rather than fabricated.",
        "A missing metric is UNSCORED — never zero and never a penalty.",
        "The underlying measurements remain available independently of any score.",
    ]
