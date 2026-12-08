"""Phase 4 §3A — growth analysis.

Revenue, EBITDA, operating-profit, PAT and EPS growth (year-over-year) plus CAGR
over the available annual series. Every result carries the two periods it used,
the basis, provenance and data quality. Growth is only computed from genuinely
comparable periods (same statement type, same basis, ~1 year apart); CAGR only
from a positive start and end (see metrics.safe_cagr).
"""
from typing import Dict, List, Optional

from intel.finstore.model import PeriodType, StatementType

from .access import CompanyFinancials
from .metrics import (MetricResult, MetricStatus, na, safe_cagr, safe_growth,
                      worst_quality)

# canonical income keys we grow, and derived EBITDA / gross-profit fallbacks
_INCOME_LINES = ["revenue", "gross_profit", "operating_profit", "ebitda",
                 "net_profit", "eps"]
_LABELS = {
    "revenue": "Revenue growth", "gross_profit": "Gross profit growth",
    "operating_profit": "Operating profit growth",
    "ebitda": "EBITDA growth", "net_profit": "PAT growth", "eps": "EPS growth",
}


def _ebitda(cf: CompanyFinancials, rec) -> Optional[float]:
    """EBITDA = reported, else operating_profit + depreciation if both present."""
    v, _, _ = cf.value(rec, "ebitda")
    if v is not None:
        return v
    op, _, _ = cf.value(rec, "operating_profit")
    dep, _, _ = cf.value(rec, "depreciation")
    if op is not None and dep is not None:
        return op + dep
    return None


def _gross_profit(cf: CompanyFinancials, rec) -> Optional[float]:
    """Gross profit = reported, else revenue − COGS when both present. This is an
    identity, not an estimate (brief §6: nothing is ESTIMATED this phase)."""
    v, _, _ = cf.value(rec, "gross_profit")
    if v is not None:
        return v
    rev, _, _ = cf.value(rec, "revenue")
    cogs, _, _ = cf.value(rec, "cogs")
    if rev is not None and cogs is not None:
        return rev - cogs
    return None


def _read(cf: CompanyFinancials, rec, key) -> Optional[float]:
    if key == "ebitda":
        return _ebitda(cf, rec)
    if key == "gross_profit":
        return _gross_profit(cf, rec)
    v, _, _ = cf.value(rec, key)
    return v


def yoy_growth(cf: CompanyFinancials, period_type: PeriodType = PeriodType.ANNUAL
               ) -> Dict[str, MetricResult]:
    """Year-over-year growth for each income line, annual or quarterly."""
    out: Dict[str, MetricResult] = {}
    pair = cf.yoy_pair(StatementType.INCOME, period_type)
    span = "YoY" if period_type == PeriodType.QUARTERLY else "annual"
    for key in _INCOME_LINES:
        label = "%s (%s)" % (_LABELS[key], span)
        if pair is None:
            out[key] = na(label, "%",
                          "needs two comparable %s income statements" % span,
                          status=MetricStatus.INSUFFICIENT_PERIODS)
            continue
        prior, latest = pair
        cur_v, pr_v = _read(cf, latest, key), _read(cf, prior, key)
        prov = [cf.provenance_of(prior), cf.provenance_of(latest)]
        out[key] = safe_growth(
            label, cur_v, pr_v,
            methodology="(%s_latest − %s_prior) / |%s_prior| × 100" % (key, key, key),
            inputs={"%s_latest" % key: cur_v, "%s_prior" % key: pr_v},
            data_quality=worst_quality([latest.quality, prior.quality]),
            provenance=prov,
            periods=[prior.period.period_end, latest.period.period_end],
            basis=latest.period.basis.value)
    return out


def cagr(cf: CompanyFinancials) -> Dict[str, MetricResult]:
    """CAGR over the full available ANNUAL series (earliest → latest)."""
    out: Dict[str, MetricResult] = {}
    s = cf.series(StatementType.INCOME, PeriodType.ANNUAL)
    for key in _INCOME_LINES:
        label = "%s CAGR" % _LABELS[key].replace(" growth", "")
        # build the series of present values with their periods
        pts = [(r, _read(cf, r, key)) for r in s]
        pts = [(r, v) for r, v in pts if v is not None]
        if len(pts) < 2:
            out[key] = na(label, "%", "needs ≥2 annual points with %s present" % key,
                          status=MetricStatus.INSUFFICIENT_PERIODS,
                          inputs={"points": len(pts)})
            continue
        first_r, first_v = pts[0]
        last_r, last_v = pts[-1]
        import datetime as _dt
        try:
            y = (_dt.date.fromisoformat(last_r.period.period_end)
                 - _dt.date.fromisoformat(first_r.period.period_end)).days / 365.25
        except (TypeError, ValueError):
            y = None
        out[key] = safe_cagr(
            label, last_v, first_v, y,
            methodology="(end/start)^(1/years) − 1, over the annual series",
            inputs={"start": first_v, "end": last_v, "years": y,
                    "n_points": len(pts)},
            data_quality=worst_quality([r.quality for r, _ in pts]),
            provenance=[cf.provenance_of(first_r), cf.provenance_of(last_r)],
            periods=[first_r.period.period_end, last_r.period.period_end],
            basis=last_r.period.basis.value)
    return out


def analyse(cf: CompanyFinancials) -> Dict[str, Dict[str, MetricResult]]:
    return {
        "annual_yoy": yoy_growth(cf, PeriodType.ANNUAL),
        "quarterly_yoy": yoy_growth(cf, PeriodType.QUARTERLY),
        "cagr": cagr(cf),
    }
