"""Phase 4 §3D — cash flow and earnings quality.

CFO, capex, free cash flow, CFO-versus-PAT (cash conversion of profit), and a
persistent-divergence check across the available annual series — the classic
earnings-quality red flag where reported profit is not backed by cash.

Nothing is zero-filled; a missing capex or CFO yields NOT_AVAILABLE, not a FCF of
"CFO − 0".
"""
from typing import Dict, List, Optional

from intel.finstore.model import PeriodType, StatementType

from .access import CompanyFinancials
from .metrics import (MetricResult, MetricStatus, na, safe_ratio, worst_quality)


def analyse(cf: CompanyFinancials, period_type: PeriodType = PeriodType.ANNUAL
            ) -> Dict[str, MetricResult]:
    out: Dict[str, MetricResult] = {}
    cfs = cf.latest(StatementType.CASHFLOW, period_type)
    inc = cf.latest(StatementType.INCOME, period_type)

    cfo, _, _ = cf.value(cfs, "cf_operating")
    capex, _, _ = cf.value(cfs, "capex")
    cfq = cfs.quality if cfs else None
    prov_cf = [cf.provenance_of(cfs)] if cfs else []
    per_cf = [cfs.period.period_end] if cfs else []
    basis = cfs.period.basis.value if cfs else None

    out["cfo"] = _passthrough("Cash flow from operations", cfo, "cf_operating",
                              cfq, prov_cf, per_cf, basis)
    out["capex"] = _passthrough("Capital expenditure", capex, "capex",
                                cfq, prov_cf, per_cf, basis)

    # free cash flow = CFO − capex (capex reported as a positive outflow)
    if cfo is not None and capex is not None:
        fcf = round(cfo - capex, 4)
        out["fcf"] = MetricResult(
            name="Free cash flow", value=fcf, unit="₹ crore",
            status=MetricStatus.CALCULATED,
            methodology="CFO − capex", inputs={"cfo": cfo, "capex": capex},
            data_quality=worst_quality([cfq]), provenance=prov_cf,
            periods=per_cf, basis=basis,
            notes=["free cash generative" if fcf > 0 else "free cash flow negative"])
    else:
        out["fcf"] = na("Free cash flow", "₹ crore", "needs CFO and capex",
                        inputs={"cfo": cfo, "capex": capex})

    # cash conversion: CFO / PAT (how much reported profit shows up as cash)
    pat, _, _ = cf.value(inc, "net_profit")
    out["cfo_to_pat"] = safe_ratio(
        "CFO / PAT", cfo, pat, unit="x",
        methodology="cash flow from operations / profit after tax",
        inputs={"cfo": cfo, "net_profit": pat},
        data_quality=worst_quality([cfq, inc.quality if inc else None]),
        provenance=prov_cf + ([cf.provenance_of(inc)] if inc else []),
        periods=per_cf + ([inc.period.period_end] if inc else []), basis=basis)
    if out["cfo_to_pat"].ok and out["cfo_to_pat"].value < 0.8:
        out["cfo_to_pat"].notes.append(
            "CFO is below 80% of reported PAT this period — watch earnings quality")

    out["earnings_quality"] = _divergence(cf, period_type)
    return out


def _passthrough(name, value, key, quality, prov, periods, basis) -> MetricResult:
    if value is None:
        return na(name, "₹ crore", "reported directly on the cash-flow statement",
                  inputs={key: None})
    return MetricResult(name=name, value=value, unit="₹ crore",
                        status=MetricStatus.CALCULATED,
                        methodology="reported on the cash-flow statement",
                        inputs={key: value}, data_quality=worst_quality([quality]),
                        provenance=prov, periods=periods, basis=basis)


def _divergence(cf: CompanyFinancials, period_type: PeriodType) -> MetricResult:
    """Persistent CFO-vs-PAT divergence over the annual series: count years where
    CFO < PAT (both positive). Persistent shortfall is the earnings-quality flag
    the brief asks for. Needs ≥3 comparable years."""
    name = "Earnings quality (CFO vs PAT trend)"
    cf_s = cf.series(StatementType.CASHFLOW, period_type)
    inc_s = cf.series(StatementType.INCOME, period_type)
    inc_by_end = {r.period.period_end: r for r in inc_s}
    years, shortfalls, qualities = 0, 0, []
    detail = []
    for c in cf_s:
        inc = inc_by_end.get(c.period.period_end)
        if inc is None:
            continue
        cfo, _, _ = cf.value(c, "cf_operating")
        pat, _, _ = cf.value(inc, "net_profit")
        if cfo is None or pat is None or pat <= 0:
            continue
        years += 1
        qualities += [c.quality, inc.quality]
        ratio = cfo / pat
        detail.append({"period_end": c.period.period_end, "cfo_to_pat": round(ratio, 3)})
        if ratio < 0.8:
            shortfalls += 1
    if years < 3:
        return na(name, "label",
                  "needs ≥3 years with both CFO and positive PAT",
                  status=MetricStatus.INSUFFICIENT_PERIODS,
                  inputs={"comparable_years": years})
    note = ("persistent divergence: CFO < 80%% of PAT in %d of %d years"
            % (shortfalls, years)) if shortfalls >= max(2, years - 1) else (
            "profits are broadly cash-backed (%d of %d years above 80%%)"
            % (years - shortfalls, years))
    return MetricResult(
        name=name, value=None, unit="label", status=MetricStatus.CALCULATED,
        methodology="count of years where CFO < 80% of positive PAT, over the series",
        inputs={"years": years, "shortfall_years": shortfalls, "detail": detail},
        data_quality=worst_quality(qualities), notes=[note])
