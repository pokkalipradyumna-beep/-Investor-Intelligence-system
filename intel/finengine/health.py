"""Phase 4 §3C — financial health / balance-sheet strength.

Debt-to-equity, interest coverage, current ratio, net debt, and a qualitative
balance-sheet-strength read built only from the ratios that could be computed.
Leverage ratios are NOT applied blindly to lenders — the sector layer decides
applicability; here we compute where the inputs exist and flag what is missing.
"""
from typing import Dict, Optional

from intel.finstore.model import PeriodType, StatementType

from .access import CompanyFinancials
from .metrics import (MetricResult, MetricStatus, na, safe_ratio, worst_quality)


def analyse(cf: CompanyFinancials, period_type: PeriodType = PeriodType.ANNUAL
            ) -> Dict[str, MetricResult]:
    out: Dict[str, MetricResult] = {}
    bs = cf.latest(StatementType.BALANCE, period_type)
    inc = cf.latest(StatementType.INCOME, period_type)

    if bs is None:
        for k, lbl, u in (("debt_to_equity", "Debt / equity", "x"),
                          ("current_ratio", "Current ratio", "x"),
                          ("net_debt", "Net debt", "₹ crore")):
            out[k] = na(lbl, u, "needs a balance sheet", status=MetricStatus.NOT_AVAILABLE)
    else:
        debt, _, _ = cf.value(bs, "total_debt")
        equity, _, _ = cf.value(bs, "total_equity")
        ca, _, _ = cf.value(bs, "current_assets")
        cl, _, _ = cf.value(bs, "current_liabilities")
        cash, _, _ = cf.value(bs, "cash_and_equivalents")
        bq = bs.quality
        prov_bs = [cf.provenance_of(bs)]
        per_bs = [bs.period.period_end]
        basis = bs.period.basis.value

        out["debt_to_equity"] = safe_ratio(
            "Debt / equity", debt, equity, unit="x",
            methodology="total debt / total equity",
            inputs={"total_debt": debt, "total_equity": equity},
            data_quality=worst_quality([bq]), provenance=prov_bs,
            periods=per_bs, basis=basis)

        out["current_ratio"] = safe_ratio(
            "Current ratio", ca, cl, unit="x",
            methodology="current assets / current liabilities",
            inputs={"current_assets": ca, "current_liabilities": cl},
            data_quality=worst_quality([bq]), provenance=prov_bs,
            periods=per_bs, basis=basis)

        # net debt = total debt − cash (negative ⇒ net cash); needs both inputs
        if debt is not None and cash is not None:
            nd = round(debt - cash, 4)
            out["net_debt"] = MetricResult(
                name="Net debt", value=nd, unit="₹ crore",
                status=MetricStatus.CALCULATED,
                methodology="total debt − cash & equivalents (negative = net cash)",
                inputs={"total_debt": debt, "cash_and_equivalents": cash},
                data_quality=worst_quality([bq]), provenance=prov_bs,
                periods=per_bs, basis=basis,
                notes=["net cash position" if nd < 0 else "net debt position"])
        else:
            out["net_debt"] = na("Net debt", "₹ crore",
                                 "needs total debt and cash",
                                 inputs={"total_debt": debt, "cash_and_equivalents": cash})

    # interest coverage crosses income statement items
    if inc is None:
        out["interest_coverage"] = na("Interest coverage", "x",
                                      "needs an income statement",
                                      status=MetricStatus.NOT_AVAILABLE)
    else:
        op, _, _ = cf.value(inc, "operating_profit")
        pbt, _, _ = cf.value(inc, "pbt")
        interest, _, _ = cf.value(inc, "interest")
        ebit = op if op is not None else (
            (pbt + interest) if (pbt is not None and interest is not None) else None)
        out["interest_coverage"] = safe_ratio(
            "Interest coverage", ebit, interest, unit="x",
            methodology="EBIT / interest (finance cost)",
            inputs={"ebit": ebit, "interest": interest},
            data_quality=worst_quality([inc.quality]),
            provenance=[cf.provenance_of(inc)],
            periods=[inc.period.period_end], basis=inc.period.basis.value)

    out["balance_sheet_strength"] = _strength(out)
    return out


def _strength(metrics: Dict[str, MetricResult]) -> MetricResult:
    """A transparent, rule-based read built ONLY from ratios that computed. It is
    not a hidden score: it lists exactly which signals it saw, and says so when
    too few were available to judge."""
    signals, considered = [], 0
    de = metrics.get("debt_to_equity")
    cr = metrics.get("current_ratio")
    ic = metrics.get("interest_coverage")
    nd = metrics.get("net_debt")
    if de and de.ok:
        considered += 1
        signals.append(("low leverage" if de.value <= 0.5 else
                        "moderate leverage" if de.value <= 1.0 else "high leverage")
                       + " (D/E %.2fx)" % de.value)
    if ic and ic.ok:
        considered += 1
        signals.append(("comfortable interest cover" if ic.value >= 3 else
                        "thin interest cover") + " (%.1fx)" % ic.value)
    if cr and cr.ok:
        considered += 1
        signals.append(("healthy liquidity" if cr.value >= 1.5 else
                        "tight liquidity") + " (current %.2fx)" % cr.value)
    if nd and nd.ok and nd.value < 0:
        signals.append("net cash balance sheet")
    if considered < 2:
        return na("Balance-sheet strength", "label",
                  "too few leverage/liquidity ratios available to judge",
                  status=MetricStatus.NOT_AVAILABLE, notes=signals)
    quality = worst_quality([m.data_quality for m in (de, cr, ic)
                             if m and m.ok])
    return MetricResult(
        name="Balance-sheet strength", value=None, unit="label",
        status=MetricStatus.CALCULATED,
        methodology="qualitative read over the computed leverage/liquidity ratios",
        inputs={"signals_considered": considered},
        data_quality=quality, notes=signals)
