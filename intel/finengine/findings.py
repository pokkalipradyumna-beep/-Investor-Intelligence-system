"""Phase 4 §6 — analytical findings in plain language.

Every finding is generated FROM computed metrics and carries the exact evidence
(metric name, value, periods) it rests on. If the supporting metrics are not
available, the finding is simply not emitted — the engine never asserts a
conclusion it cannot back with data.
"""
import dataclasses as _dc
from typing import Any, Dict, List

from .metrics import MetricResult


@_dc.dataclass
class Finding:
    category: str                       # growth | profitability | health | cashflow | valuation
    text: str
    evidence: List[Dict[str, Any]] = _dc.field(default_factory=list)


def _ev(m: MetricResult) -> Dict[str, Any]:
    return {"metric": m.name, "value": m.value, "unit": m.unit,
            "periods": m.periods, "data_quality": m.data_quality.value}


def generate(report: Dict[str, Any]) -> List[Finding]:
    f: List[Finding] = []
    g = report.get("growth", {})
    prof = report.get("profitability", {})
    health = report.get("health", {})
    cflow = report.get("cashflow", {})
    val = report.get("valuation", {})

    cagr = g.get("cagr", {})
    rev_cagr = cagr.get("revenue")
    pat_cagr = cagr.get("net_profit")

    # growth: revenue vs profit CAGR
    if rev_cagr and rev_cagr.ok and pat_cagr and pat_cagr.ok:
        if pat_cagr.value + 1e-9 < rev_cagr.value:
            f.append(Finding("growth",
                "Revenue compounded at %.1f%% a year while PAT grew only %.1f%% — "
                "profit has not kept pace with the top line, pointing to margin "
                "pressure or rising costs." % (rev_cagr.value, pat_cagr.value),
                [_ev(rev_cagr), _ev(pat_cagr)]))
        elif pat_cagr.value > rev_cagr.value + 1e-9:
            f.append(Finding("growth",
                "PAT compounded faster (%.1f%%) than revenue (%.1f%%), indicating "
                "operating leverage or margin expansion."
                % (pat_cagr.value, rev_cagr.value), [_ev(pat_cagr), _ev(rev_cagr)]))

    # profitability: margin trend from YoY operating margin — compare op margin to net
    om = prof.get("operating_margin")
    if om and om.ok:
        f.append(Finding("profitability",
            "Operating margin in the latest period is %.1f%%." % om.value, [_ev(om)]))
    roe, roce = prof.get("roe"), prof.get("roce")
    if roe and roe.ok:
        verdict = ("strong" if roe.value >= 18 else "moderate" if roe.value >= 12
                   else "weak")
        f.append(Finding("profitability",
            "Return on equity is %.1f%% (%s)." % (roe.value, verdict), [_ev(roe)]))
    if roce and roce.ok and roe and roe.ok and roce.value + 2 < roe.value:
        f.append(Finding("profitability",
            "ROCE (%.1f%%) trails ROE (%.1f%%), which is consistent with leverage "
            "lifting equity returns above the return on total capital."
            % (roce.value, roe.value), [_ev(roce), _ev(roe)]))

    # health
    de = health.get("debt_to_equity")
    if de and de.ok:
        f.append(Finding("health",
            ("Low leverage: debt/equity of %.2fx." if de.value <= 0.5 else
             "Debt/equity is %.2fx." if de.value <= 1.0 else
             "Elevated leverage: debt/equity of %.2fx.") % de.value, [_ev(de)]))
    ic = health.get("interest_coverage")
    if ic and ic.ok and ic.value < 3:
        f.append(Finding("health",
            "Interest coverage is thin at %.1fx — earnings provide limited cushion "
            "over finance costs." % ic.value, [_ev(ic)]))
    nd = health.get("net_debt")
    if nd and nd.ok and nd.value < 0:
        f.append(Finding("health",
            "The company is in a net-cash position (net debt %.0f ₹cr)." % nd.value,
            [_ev(nd)]))

    # cashflow / earnings quality
    cfo_pat = cflow.get("cfo_to_pat")
    if cfo_pat and cfo_pat.ok:
        if cfo_pat.value < 0.8:
            f.append(Finding("cashflow",
                "Operating cash flow was only %.0f%% of reported PAT this period, so "
                "a meaningful part of profit did not convert to cash."
                % (cfo_pat.value * 100), [_ev(cfo_pat)]))
        else:
            f.append(Finding("cashflow",
                "Profit is well cash-backed: CFO was %.0f%% of PAT."
                % (cfo_pat.value * 100), [_ev(cfo_pat)]))
    eq = cflow.get("earnings_quality")
    if eq and eq.notes:
        f.append(Finding("cashflow", eq.notes[0], [_ev(eq)]))

    # valuation (clearly flagged as market-dependent)
    pe = val.get("pe")
    if pe and pe.ok:
        stale = " (on a stale market price)" if pe.status.value == "STALE_MARKET_DATA" else ""
        f.append(Finding("valuation",
            "Trades at a trailing P/E of %.1fx%s — a market-dependent figure, "
            "separate from the historical results above." % (pe.value, stale),
            [_ev(pe)]))
    return f
