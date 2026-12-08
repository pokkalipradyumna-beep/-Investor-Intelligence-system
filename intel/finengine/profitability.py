"""Phase 4 §3B — profitability analysis.

Margins (gross, operating, EBITDA, net) off the latest income statement, and the
return ratios ROE, ROCE, ROA using average balance-sheet denominators where two
balance sheets are available (a single balance sheet falls back to the period-end
figure, flagged). India convention: ROCE uses EBIT / capital employed — not ROIC.

Margins are computed on ONE statement; returns cross the income and balance
statements of the SAME basis and period. Nothing is zero-filled.
"""
from typing import Dict, List, Optional

from intel.finstore.model import PeriodType, StatementType

from .access import CompanyFinancials
from .growth import _ebitda, _gross_profit
from .metrics import (MetricResult, MetricStatus, na, safe_ratio, worst_quality)


def _avg(cf, key, latest_bs, series_bs) -> (Optional[float], bool, list):
    """Average of this and the prior period's balance-sheet value; fall back to
    the period-end value (flagged) when only one balance sheet exists."""
    cur, _, _ = cf.value(latest_bs, key)
    if len(series_bs) >= 2:
        prev, _, _ = cf.value(series_bs[-2], key)
        if cur is not None and prev is not None:
            return (cur + prev) / 2.0, True, [series_bs[-2], latest_bs]
    return cur, False, [latest_bs]


def analyse(cf: CompanyFinancials, period_type: PeriodType = PeriodType.ANNUAL
            ) -> Dict[str, MetricResult]:
    out: Dict[str, MetricResult] = {}
    inc = cf.latest(StatementType.INCOME, period_type)
    bs_series = cf.series(StatementType.BALANCE, period_type)
    bs = bs_series[-1] if bs_series else None

    rev, _, _ = cf.value(inc, "revenue")
    gp = _gross_profit(cf, inc) if inc else None   # reported, else revenue − COGS
    op, _, _ = cf.value(inc, "operating_profit")
    ebitda = _ebitda(cf, inc) if inc else None
    npat, _, _ = cf.value(inc, "net_profit")
    incq = inc.quality if inc else None
    prov_inc = [cf.provenance_of(inc)] if inc else []
    per_inc = [inc.period.period_end] if inc else []
    basis = inc.period.basis.value if inc else None

    def margin(name, num, label):
        return safe_ratio("%s margin" % name, num, rev, unit="%", pct=True,
                          methodology="%s / revenue × 100" % label,
                          inputs={label: num, "revenue": rev},
                          data_quality=worst_quality([incq]), provenance=prov_inc,
                          periods=per_inc, basis=basis)

    out["gross_margin"] = margin("Gross", gp, "gross_profit")
    out["operating_margin"] = margin("Operating", op, "operating_profit")
    out["ebitda_margin"] = margin("EBITDA", ebitda, "ebitda")
    out["net_margin"] = margin("Net profit", npat, "net_profit")

    # ── return ratios (cross income × balance, same basis) ──
    if bs is None or inc is None:
        for k, lbl in (("roe", "ROE"), ("roce", "ROCE"), ("roa", "ROA")):
            out[k] = na(lbl, "%", "needs income + balance sheet on the same basis",
                        status=MetricStatus.NOT_AVAILABLE)
        return out

    equity_avg, eq_is_avg, eq_recs = _avg(cf, "total_equity", bs, bs_series)
    assets_avg, as_is_avg, as_recs = _avg(cf, "total_assets", bs, bs_series)
    debt, _, _ = cf.value(bs, "total_debt")
    equity_pe, _, _ = cf.value(bs, "total_equity")
    bq = bs.quality
    pbt, _, _ = cf.value(inc, "pbt")
    interest, _, _ = cf.value(inc, "interest")
    ebit = op if op is not None else (
        (pbt + interest) if (pbt is not None and interest is not None) else None)

    def _note(is_avg):
        return [] if is_avg else ["single balance sheet — used period-end value, "
                                  "not a 2-period average"]

    out["roe"] = safe_ratio(
        "ROE", npat, equity_avg, unit="%", pct=True,
        methodology="PAT / average shareholders' equity × 100",
        inputs={"net_profit": npat, "equity": equity_avg, "averaged": eq_is_avg},
        data_quality=worst_quality([incq, bq]),
        provenance=prov_inc + [cf.provenance_of(r) for r in eq_recs],
        periods=per_inc + [r.period.period_end for r in eq_recs], basis=basis,
        notes=_note(eq_is_avg))

    # capital employed = equity + total debt (period-end); EBIT / capital employed
    cap_emp = (equity_pe + debt) if (equity_pe is not None and debt is not None) else None
    out["roce"] = safe_ratio(
        "ROCE", ebit, cap_emp, unit="%", pct=True,
        methodology="EBIT / capital employed (equity + total debt) × 100 "
                    "[India convention: ROCE, not ROIC]",
        inputs={"ebit": ebit, "equity": equity_pe, "total_debt": debt,
                "capital_employed": cap_emp},
        data_quality=worst_quality([incq, bq]),
        provenance=prov_inc + [cf.provenance_of(bs)],
        periods=per_inc + [bs.period.period_end], basis=basis)

    out["roa"] = safe_ratio(
        "ROA", npat, assets_avg, unit="%", pct=True,
        methodology="PAT / average total assets × 100",
        inputs={"net_profit": npat, "total_assets": assets_avg, "averaged": as_is_avg},
        data_quality=worst_quality([incq, bq]),
        provenance=prov_inc + [cf.provenance_of(r) for r in as_recs],
        periods=per_inc + [r.period.period_end for r in as_recs], basis=basis,
        notes=_note(as_is_avg))
    return out
