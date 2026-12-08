"""Phase 4 §4 — sector-specific analytical frameworks.

There is NO single universal model. Each sector declares which standard metrics
apply, which are deliberately EXCLUDED (with the reason), and which sector-specific
metrics it adds — and the engine computes only those. A bank is judged on NIM /
asset quality / CASA / capital adequacy / credit cost, never on D/E or ROCE; a
manufacturer on margins, working capital, asset turnover and capex intensity.

`classify()` maps a free-text sector/industry onto one framework key. The mapping
is conservative: anything it cannot place becomes `other`, which applies only the
universally-meaningful metrics and excludes nothing silently.
"""
from typing import Dict, List, Optional

import dataclasses as _dc

from intel.finstore.model import PeriodType, StatementType

from .access import CompanyFinancials
from .metrics import (MetricKind, MetricResult, MetricStatus, na, safe_ratio,
                      worst_quality)


@_dc.dataclass
class SectorFramework:
    key: str
    label: str
    applies: List[str]              # standard metric names surfaced for this sector
    excludes: Dict[str, str]        # metric name -> why it is NOT applied
    specific: List[str]             # sector-specific metric names added
    rationale: str


# Standard metric names (match the keys produced by the other modules).
_CORE = ["revenue_cagr", "net_profit_cagr", "gross_margin", "operating_margin",
         "net_margin", "roe", "roce", "roa", "debt_to_equity", "interest_coverage",
         "current_ratio", "fcf", "cfo_to_pat", "pe", "pb", "ev_ebitda"]
_LENDER = ["net_profit_cagr", "roe", "roa", "pe", "pb"]

FRAMEWORKS: Dict[str, SectorFramework] = {
    "banks": SectorFramework(
        "banks", "Banks", _LENDER,
        {"debt_to_equity": "deposits/borrowings ARE the raw material of a bank — "
                           "a D/E gate is meaningless", "roce": "capital-employed "
         "ROCE does not fit a balance sheet that is mostly financial assets/liabs",
         "ev_ebitda": "EBITDA is not meaningful for a financial institution",
         "current_ratio": "current/non-current split does not apply to banks"},
        ["nim", "gnpa_pct", "nnpa_pct", "casa_ratio", "capital_adequacy", "credit_cost"],
        "A bank earns a spread on assets funded by deposits. Judge the spread (NIM), "
        "asset quality (GNPA/NNPA, credit cost), funding mix (CASA) and solvency "
        "(capital adequacy) — not industrial leverage or ROCE."),
    "nbfc": SectorFramework(
        "nbfc", "NBFCs", _LENDER,
        {"debt_to_equity": "leverage is the business model for a lender",
         "roce": "not meaningful for a financial intermediary",
         "ev_ebitda": "EBITDA not meaningful for a lender"},
        ["nim", "gnpa_pct", "nnpa_pct", "capital_adequacy", "credit_cost"],
        "Like a bank but usually without a deposit franchise: asset quality, NIM/spread, "
        "capital adequacy and credit cost drive returns; ROE/ROA over D/E."),
    "insurance": SectorFramework(
        "insurance", "Insurance", ["net_profit_cagr", "roe", "pe", "pb"],
        {"debt_to_equity": "an insurer's liabilities are policy reserves, not debt",
         "roce": "not meaningful", "ev_ebitda": "EBITDA not meaningful",
         "operating_margin": "underwriting + float economics, not an opex margin"},
        ["solvency_ratio", "combined_ratio", "vnb_margin", "claims_ratio"],
        "Judge on float economics, solvency and embedded value. Solvency, combined "
        "ratio and VNB margin are taken verbatim where the insurer discloses them "
        "(REPORTED); claims ratio is computed from net claims / net premium when both "
        "are present. None is approximated — absent inputs are NOT_AVAILABLE."),
    "it": SectorFramework(
        "it", "Information technology", [m for m in _CORE if m != "ev_ebitda"] + ["ev_ebitda"],
        {}, [],
        "Asset-light services: revenue growth, operating/net margins and cash "
        "conversion are the story; balance sheets are typically net-cash. "
        "Employee-cost and per-head metrics need data outside the canonical set."),
    "fmcg": SectorFramework(
        "fmcg", "FMCG / consumer", _CORE, {}, [],
        "Brand-led, high-ROCE, low-capital businesses: watch margins, ROCE and cash "
        "conversion; growth is volume + price/mix."),
    "manufacturing": SectorFramework(
        "manufacturing", "Manufacturing", _CORE, {},
        ["asset_turnover", "working_capital", "capex_intensity"],
        "Capital- and working-capital-intensive: margins, asset turnover, working "
        "capital discipline, capex intensity and return ratios together tell whether "
        "capital is being deployed productively."),
    "infrastructure": SectorFramework(
        "infrastructure", "Infrastructure / construction", _CORE, {},
        ["asset_turnover", "working_capital", "capex_intensity"],
        "Long-gestation, highly capital-intensive and often leveraged: execution and "
        "working capital matter; interpret D/E against concession-backed cash flows."),
    "pharma": SectorFramework(
        "pharma", "Pharmaceuticals", _CORE, {}, ["capex_intensity"],
        "R&D- and capex-heavy with regulatory risk: margins, return ratios, cash "
        "generation and reinvestment intensity."),
    "energy": SectorFramework(
        "energy", "Energy / utilities", _CORE, {},
        ["asset_turnover", "capex_intensity"],
        "Capital-intensive and often regulated: return ratios on a large asset base, "
        "capex intensity and leverage servicing are the focus."),
    "real_estate": SectorFramework(
        "real_estate", "Real estate", [m for m in _CORE if m != "current_ratio"], {},
        ["working_capital"],
        "Inventory (projects) and pre-sales drive value; book ratios are noisy and "
        "the current ratio is distorted by project inventory accounting."),
    "other": SectorFramework(
        "other", "Other / unclassified",
        ["revenue_cagr", "net_profit_cagr", "net_margin", "roe", "debt_to_equity",
         "fcf", "cfo_to_pat", "pe", "pb"], {}, [],
        "No sector-specific model matched. Only the universally-meaningful metrics "
        "are surfaced; nothing is excluded silently and no sector metric is forced."),
}

# free-text → framework key (substring match on sector + industry, lowercased)
_ALIASES = {
    "banks": ["bank"],
    "nbfc": ["nbfc", "finance", "financial services", "housing finance", "lending",
             "microfinance"],
    "insurance": ["insurance", "insurer", "life insurance", "general insurance"],
    "it": ["it", "software", "information technology", "tech", "it services"],
    "fmcg": ["fmcg", "consumer", "staples", "personal care", "household"],
    "pharma": ["pharma", "pharmaceutical", "healthcare", "hospital", "drug", "api"],
    "manufacturing": ["manufactur", "auto", "automobile", "industrial", "capital goods",
                      "engineering", "electrical", "metals", "steel", "cement",
                      "chemical", "defence", "defense"],
    "infrastructure": ["infra", "construction", "epc", "roads", "ports", "logistics"],
    "energy": ["energy", "power", "oil", "gas", "utilit", "renewable", "coal"],
    "real_estate": ["real estate", "realty", "property", "developer"],
}


def classify(sector: Optional[str], industry: Optional[str] = None) -> SectorFramework:
    text = " ".join([(sector or ""), (industry or "")]).lower()
    # most specific first: lenders/insurance before generic "financial"
    order = ["insurance", "banks", "nbfc", "it", "fmcg", "pharma", "real_estate",
             "energy", "infrastructure", "manufacturing"]
    for key in order:
        if any(alias in text for alias in _ALIASES[key]):
            return FRAMEWORKS[key]
    return FRAMEWORKS["other"]


# ───────────────────── sector-specific computations ─────────────────────
def compute_specific(cf: CompanyFinancials, fw: SectorFramework,
                     period_type: PeriodType = PeriodType.ANNUAL
                     ) -> Dict[str, MetricResult]:
    """Compute only the sector-specific metrics this framework declares, from the
    sector line items where present. Absent inputs ⇒ NOT_AVAILABLE, never guessed."""
    out: Dict[str, MetricResult] = {}
    inc = cf.latest(StatementType.INCOME, period_type)
    bs = cf.latest(StatementType.BALANCE, period_type)
    cfs = cf.latest(StatementType.CASHFLOW, period_type)

    def g(rec, k):
        v, _, _ = cf.value(rec, k)
        return v

    for name in fw.specific:
        if name == "nim":
            nii = g(inc, "net_interest_income")
            if nii is None:
                ie, iex = g(inc, "interest_earned"), g(inc, "interest_expended")
                nii = (ie - iex) if (ie is not None and iex is not None) else None
            earning = g(bs, "average_earning_assets") or g(bs, "total_assets")
            out[name] = safe_ratio(
                "Net interest margin (NIM)", nii, earning, unit="%", pct=True,
                methodology="net interest income / avg interest-earning assets × 100 "
                            "(falls back to total assets if earning-assets absent)",
                inputs={"net_interest_income": nii, "earning_assets": earning},
                data_quality=worst_quality([inc.quality if inc else None,
                                            bs.quality if bs else None]),
                provenance=_prov(cf, inc, bs), basis=_basis(inc, bs))
        elif name in ("gnpa_pct", "nnpa_pct"):
            reported_key = "gross_npa_pct" if name == "gnpa_pct" else "net_npa_pct"
            raw_key = "gross_npa" if name == "gnpa_pct" else "net_npa"
            rptd = g(bs, reported_key)
            raw = g(bs, raw_key)
            advances = g(bs, "advances")
            if rptd is not None:
                out[name] = MetricResult(
                    name=name.upper().replace("_PCT", " ratio"), value=rptd, unit="%",
                    status=MetricStatus.CALCULATED,
                    methodology="reported NPA ratio",
                    inputs={"reported": rptd},
                    data_quality=worst_quality([bs.quality if bs else None]),
                    provenance=_prov(cf, bs), basis=_basis(bs))
            else:
                out[name] = safe_ratio(
                    name.upper().replace("_PCT", " ratio"), raw, advances, unit="%",
                    pct=True, methodology="NPA / advances × 100",
                    inputs={"npa": raw, "advances": advances},
                    data_quality=worst_quality([bs.quality if bs else None]),
                    provenance=_prov(cf, bs), basis=_basis(bs))
        elif name == "casa_ratio":
            casa, dep = g(bs, "casa_deposits"), g(bs, "deposits")
            out[name] = safe_ratio(
                "CASA ratio", casa, dep, unit="%", pct=True,
                methodology="CASA deposits / total deposits × 100",
                inputs={"casa_deposits": casa, "deposits": dep},
                data_quality=worst_quality([bs.quality if bs else None]),
                provenance=_prov(cf, bs), basis=_basis(bs))
        elif name == "capital_adequacy":
            car = g(bs, "capital_adequacy")
            out[name] = (MetricResult(
                name="Capital adequacy (CRAR)", value=car, unit="%",
                status=MetricStatus.CALCULATED, methodology="reported CRAR",
                inputs={"reported": car},
                data_quality=worst_quality([bs.quality if bs else None]),
                provenance=_prov(cf, bs), basis=_basis(bs))
                if car is not None else
                na("Capital adequacy (CRAR)", "%", "reported by the bank", inputs={"reported": None}))
        elif name == "credit_cost":
            prov, advances = g(inc, "provisions"), g(bs, "advances")
            out[name] = safe_ratio(
                "Credit cost", prov, advances, unit="%", pct=True,
                methodology="provisions & contingencies / advances × 100",
                inputs={"provisions": prov, "advances": advances},
                data_quality=worst_quality([inc.quality if inc else None,
                                            bs.quality if bs else None]),
                provenance=_prov(cf, inc, bs), basis=_basis(inc, bs))
        elif name in ("solvency_ratio", "combined_ratio", "vnb_margin"):
            # disclosed by the insurer and taken verbatim — never approximated.
            unit = "x" if name == "solvency_ratio" else "%"
            lbl = {"solvency_ratio": "Solvency ratio",
                   "combined_ratio": "Combined ratio",
                   "vnb_margin": "VNB margin"}[name]
            rptd = g(inc, name)
            out[name] = (MetricResult(
                name=lbl, value=rptd, unit=unit,
                status=MetricStatus.CALCULATED, kind=MetricKind.REPORTED,
                methodology="reported by the insurer (not recomputed)",
                inputs={"reported": rptd},
                data_quality=worst_quality([inc.quality if inc else None]),
                provenance=_prov(cf, inc), basis=_basis(inc))
                if rptd is not None else
                na(lbl, unit, "reported by the insurer where disclosed",
                   inputs={"reported": None}, kind=MetricKind.REPORTED))
        elif name == "claims_ratio":
            claims, prem = g(inc, "claims_incurred"), g(inc, "net_premium_income")
            out[name] = safe_ratio(
                "Claims ratio", claims, prem, unit="%", pct=True,
                methodology="net claims incurred / net premium earned × 100",
                inputs={"claims_incurred": claims, "net_premium_income": prem},
                data_quality=worst_quality([inc.quality if inc else None]),
                provenance=_prov(cf, inc), basis=_basis(inc))
        elif name == "asset_turnover":
            rev, ta = g(inc, "revenue"), g(bs, "total_assets")
            out[name] = safe_ratio(
                "Asset turnover", rev, ta, unit="x",
                methodology="revenue / total assets",
                inputs={"revenue": rev, "total_assets": ta},
                data_quality=worst_quality([inc.quality if inc else None,
                                            bs.quality if bs else None]),
                provenance=_prov(cf, inc, bs), basis=_basis(inc, bs))
        elif name == "working_capital":
            ca, cl = g(bs, "current_assets"), g(bs, "current_liabilities")
            if ca is not None and cl is not None:
                out[name] = MetricResult(
                    name="Working capital", value=round(ca - cl, 4), unit="₹ crore",
                    status=MetricStatus.CALCULATED,
                    methodology="current assets − current liabilities",
                    inputs={"current_assets": ca, "current_liabilities": cl},
                    data_quality=worst_quality([bs.quality if bs else None]),
                    provenance=_prov(cf, bs), basis=_basis(bs))
            else:
                out[name] = na("Working capital", "₹ crore",
                               "needs current assets and current liabilities",
                               inputs={"current_assets": ca, "current_liabilities": cl})
        elif name == "capex_intensity":
            capex, rev = g(cfs, "capex"), g(inc, "revenue")
            out[name] = safe_ratio(
                "Capex intensity", capex, rev, unit="%", pct=True,
                methodology="capex / revenue × 100",
                inputs={"capex": capex, "revenue": rev},
                data_quality=worst_quality([cfs.quality if cfs else None,
                                            inc.quality if inc else None]),
                provenance=_prov(cf, cfs, inc), basis=_basis(cfs, inc))
    return out


def _prov(cf, *recs):
    return [cf.provenance_of(r) for r in recs if r is not None]


def _basis(*recs):
    for r in recs:
        if r is not None:
            return r.period.basis.value
    return None
