"""Phase 4 — the fundamental analysis engine (orchestrator).

Given a provider-independent `CompanyFinancials` view (built from any FinStore or
a list of normalised statements) and an optional sector + market snapshot, it runs
every analysis module and returns ONE structured, machine-readable report:

  identity · sector framework (with applicability + rationale) · growth ·
  profitability · financial health · cash flow & earnings quality · valuation ·
  sector-specific metrics · per-metric assessments (no universal score) ·
  plain-language findings · data limitations.

The engine depends only on `access` + the calculation modules. It never imports a
provider, the scoring engine in `intel/fundamentals.py`, or any UI. The same
normalised statements yield the same report regardless of provider origin.
"""
import datetime as _dt
from typing import Any, Dict, List, Optional

from intel.finstore.model import Company, PeriodType, StatementType

from . import METHODOLOGY_VERSION
from .access import CompanyFinancials, from_store
from .metrics import MetricResult
from . import growth as _growth
from . import profitability as _prof
from . import health as _health
from . import cashflow as _cash
from . import valuation as _val
from . import sectors as _sectors
from . import findings as _findings
from . import scoring as _scoring


def _flatten(report: Dict[str, Any]) -> Dict[str, MetricResult]:
    """Map module outputs onto the standard metric names used by the sector
    framework and scoring (so each is assessed against the right benchmark)."""
    flat: Dict[str, MetricResult] = {}
    cagr = report["growth"]["cagr"]
    if "revenue" in cagr:
        flat["revenue_cagr"] = cagr["revenue"]
    if "net_profit" in cagr:
        flat["net_profit_cagr"] = cagr["net_profit"]
    for k, v in report["profitability"].items():
        flat[k] = v
    for k in ("debt_to_equity", "interest_coverage", "current_ratio", "net_debt"):
        if k in report["health"]:
            flat[k] = report["health"][k]
    for k in ("fcf", "cfo_to_pat", "cfo", "capex"):
        if k in report["cashflow"]:
            flat[k] = report["cashflow"][k]
    for k in ("pe", "pb", "ev_ebitda", "earnings_yield", "price_to_sales"):
        if k in report["valuation"]:
            flat[k] = report["valuation"][k]
    for k, v in report["sector_metrics"].items():
        flat[k] = v
    return flat


def analyse_company(cf: CompanyFinancials, *, company: Optional[Company] = None,
                    sector: Optional[str] = None, industry: Optional[str] = None,
                    market: Optional["_val.MarketData"] = None,
                    today: Optional[_dt.date] = None,
                    weights: Optional[Dict[str, float]] = None,
                    use_sector_weights: bool = False,
                    period_type: PeriodType = PeriodType.ANNUAL) -> Dict[str, Any]:
    sector = sector or (company.sector if company else None)
    industry = industry or (company.industry if company else None)
    fw = _sectors.classify(sector, industry)
    # Opt-in only: a sector-weighted composite is produced solely when asked for,
    # and only where a defensible profile exists (brief §7/§8 — no score by default).
    if weights is None and use_sector_weights:
        weights = _scoring.default_weights(fw)

    report: Dict[str, Any] = {
        "company_id": cf.company_id,
        "identity": {
            "internal_id": cf.company_id,
            "name": (company.name if company else None),
            "isin": (company.isin if company else None),
            "sector_input": sector, "industry_input": industry,
        },
        "methodology_version": METHODOLOGY_VERSION,
        "analysed_at": (today or _dt.datetime.now(_dt.timezone.utc).date()).isoformat(),
        "basis_annual": (cf.basis_in_use(PeriodType.ANNUAL).value
                         if cf.basis_in_use(PeriodType.ANNUAL) else None),
        "sector_framework": {
            "key": fw.key, "label": fw.label, "applies": fw.applies,
            "excludes": fw.excludes, "specific": fw.specific,
            "rationale": fw.rationale,
        },
        "growth": _growth.analyse(cf),
        "profitability": _prof.analyse(cf, period_type),
        "health": _health.analyse(cf, period_type),
        "cashflow": _cash.analyse(cf, period_type),
        "valuation": _val.analyse(cf, market, today=today, period_type=period_type),
        "sector_metrics": _sectors.compute_specific(cf, fw, period_type),
    }

    flat = _flatten(report)
    assessments = _scoring.assess(fw, flat)
    score, score_reason = _scoring.composite(assessments, weights=weights)
    report["assessments"] = [a.__dict__ for a in assessments]
    report["composite_score"] = score
    report["composite_note"] = score_reason
    report["findings"] = [f.__dict__ for f in _findings.generate(report)]
    report["data_limitations"] = _data_limitations(cf, report)
    return report


def analyse_from_store(store, company_id: str, **kw) -> Dict[str, Any]:
    cf = from_store(store, company_id)
    company = store.get_company(company_id)
    return analyse_company(cf, company=company, **kw)


def _data_limitations(cf: CompanyFinancials, report: Dict[str, Any]) -> List[str]:
    lims: List[str] = []
    n_ann = len(cf.series(StatementType.INCOME, PeriodType.ANNUAL))
    if n_ann < 3:
        lims.append("Only %d annual income statement(s) available — CAGR and trend "
                    "findings need ≥3 years and are limited or omitted." % n_ann)
    if not cf.latest(StatementType.CASHFLOW, PeriodType.ANNUAL):
        lims.append("No cash-flow statement available — FCF, cash conversion and "
                    "earnings-quality checks could not be computed.")
    if not cf.latest(StatementType.BALANCE, PeriodType.ANNUAL):
        lims.append("No balance sheet available — leverage, liquidity and return "
                    "ratios could not be computed.")
    if report["valuation"].get("pe") and not report["valuation"]["pe"].ok:
        lims.append("Valuation metrics were not computed (no current market data), "
                    "or were flagged stale — they are market-dependent.")
    if cf.has_restatements():
        lims.append("One or more periods were restated; the engine analyses the "
                    "latest corrected figures and retains the originals for audit.")
    lims += _scoring.limitations()
    return lims
