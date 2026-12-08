"""Phase 4.1 — REAL-COMPANY VALIDATION of the fundamental engine.

THIS IS REAL, SOURCED FINANCIAL DATA — NOT a synthetic unit-test fixture.
It is kept OUTSIDE tests/ on purpose so it is never confused with the engine's
synthetic test fixtures (tests/test_finengine.py).

Source for every statement figure below: screener.in consolidated pages,
retrieved 2026-12-08 (URLs per company). screener.in is a SECONDARY aggregator,
not the primary filing, so every record is tagged DataQuality.SUPPLEMENTARY and
every derived metric inherits that quality — the engine never presents these as
filing-verified. Figures are reproduced as printed (₹ crore, consolidated); no
value is invented, and a value the source does not expose is simply omitted
(the engine then reports it NOT_AVAILABLE, never zero).

Row-mapping from screener's layout to the engine's canonical keys (verified
against Reliance's own numbers: PBT = OperatingProfit + OtherIncome − Interest −
Depreciation, which only holds if screener "Operating Profit" is EBITDA):

    revenue          <- Sales
    ebitda           <- screener "Operating Profit"      (EBITDA, pre-dep/int)
    depreciation     <- Depreciation
    operating_profit <- EBIT = ebitda − depreciation     (identity, not an estimate)
    interest         <- Interest
    pbt              <- Profit before tax
    net_profit       <- Net Profit
    eps              <- EPS in Rs
    total_equity     <- Equity Capital + Reserves         (net worth; identity)
    total_debt       <- Borrowings
    total_assets     <- Total Assets
    cf_operating     <- Cash from Operating Activity

NOT exposed by the source, therefore deliberately omitted (→ NOT_AVAILABLE):
    cash_and_equivalents, current_assets, current_liabilities, capex,
    and every bank line item (advances, NII, GNPA, deposits, CASA, CAR).
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intel.finstore import normalize as N                                    # noqa: E402
from intel.finstore.model import (Basis, Company, DataQuality, PeriodType,   # noqa: E402
                                   StatementType, Unit)
from intel.finengine import CompanyFinancials, MarketData, analyse_company   # noqa: E402

TODAY = dt.date(2026, 12, 8)
RETRIEVED = "2026-12-08"
Q = DataQuality.SUPPLEMENTARY          # screener.in = secondary aggregator


def _prov(cid, url):
    return N.make_provenance("screener.in (consolidated)", "consolidated-financials",
                             retrieval_date=RETRIEVED + "T00:00:00Z",
                             source_url=url)


def inc(cid, url, end, *, revenue, ebitda, depreciation, interest, pbt,
        net_profit, eps):
    ebit = round(ebitda - depreciation, 4)   # operating_profit = EBIT (identity)
    items = {"revenue": revenue, "ebitda": ebitda, "operating_profit": ebit,
             "depreciation": depreciation, "interest": interest, "pbt": pbt,
             "net_profit": net_profit, "eps": eps}
    r = N.normalise_statement(cid, StatementType.INCOME, end, PeriodType.ANNUAL,
                              Basis.CONSOLIDATED, items, Unit.CRORE, _prov(cid, url))
    r.quality = Q
    return r


def bal(cid, url, end, *, equity_capital, reserves, borrowings, total_assets):
    equity = round(equity_capital + reserves, 4)   # net worth (identity)
    items = {"total_equity": equity, "total_debt": borrowings,
             "total_assets": total_assets}
    r = N.normalise_statement(cid, StatementType.BALANCE, end, PeriodType.ANNUAL,
                              Basis.CONSOLIDATED, items, Unit.CRORE, _prov(cid, url))
    r.quality = Q
    return r


def cfs(cid, url, end, *, cf_operating):
    items = {"cf_operating": cf_operating}       # capex NOT exposed by source
    r = N.normalise_statement(cid, StatementType.CASHFLOW, end, PeriodType.ANNUAL,
                              Basis.CONSOLIDATED, items, Unit.CRORE, _prov(cid, url))
    r.quality = Q
    return r


# ─────────────────────────── the five pilot companies ───────────────────────────
RIL_URL = "https://www.screener.in/company/RELIANCE/consolidated/"
TCS_URL = "https://www.screener.in/company/TCS/consolidated/"
SUN_URL = "https://www.screener.in/company/SUNPHARMA/consolidated/"
LT_URL = "https://www.screener.in/company/LT/consolidated/"
HDFC_URL = "https://www.screener.in/company/HDFCBANK/consolidated/"

RELIANCE = {
    "company": Company(internal_id="RIL", name="Reliance Industries",
                       sector="Energy", industry="Refining & diversified"),
    "stmts": [
        inc("RIL", RIL_URL, "2023-03-31", revenue=876396, ebitda=142318,
            depreciation=40303, interest=19571, pbt=94464, net_profit=74088, eps=49.29),
        inc("RIL", RIL_URL, "2024-03-31", revenue=899041, ebitda=162498,
            depreciation=50832, interest=23118, pbt=104340, net_profit=79020, eps=51.45),
        inc("RIL", RIL_URL, "2025-03-31", revenue=962820, ebitda=165598,
            depreciation=53136, interest=24269, pbt=106017, net_profit=81309, eps=51.47),
        inc("RIL", RIL_URL, "2026-03-31", revenue=1055780, ebitda=179065,
            depreciation=57688, interest=27061, pbt=123162, net_profit=95754, eps=59.69),
        bal("RIL", RIL_URL, "2025-03-31", equity_capital=13532, reserves=829668,
            borrowings=374313, total_assets=1949713),
        bal("RIL", RIL_URL, "2026-03-31", equity_capital=13532, reserves=890498,
            borrowings=402962, total_assets=2177546),
        cfs("RIL", RIL_URL, "2026-03-31", cf_operating=192113),
    ],
    "market": MarketData(price=1327.0, shares_outstanding=1353.2, as_of=RETRIEVED,
                         source="screener.in (price 08 Dec 2026 close)"),
    "fcf_reported": 70023,    # screener's own FCF row (cross-check only; capex not given)
}

TCS = {
    "company": Company(internal_id="TCS", name="Tata Consultancy Services",
                       sector="Information Technology", industry="IT services"),
    "stmts": [
        inc("TCS", TCS_URL, "2023-03-31", revenue=225458, ebitda=59259,
            depreciation=5022, interest=779, pbt=56907, net_profit=42303, eps=115.19),
        inc("TCS", TCS_URL, "2024-03-31", revenue=240893, ebitda=64296,
            depreciation=4985, interest=778, pbt=61997, net_profit=46099, eps=126.88),
        inc("TCS", TCS_URL, "2025-03-31", revenue=255324, ebitda=67407,
            depreciation=5242, interest=796, pbt=65331, net_profit=48797, eps=134.20),
        inc("TCS", TCS_URL, "2026-03-31", revenue=267021, ebitda=72398,
            depreciation=5560, interest=1227, pbt=65487, net_profit=49454, eps=136.01),
        bal("TCS", TCS_URL, "2025-03-31", equity_capital=362, reserves=94394,
            borrowings=9392, total_assets=158649),
        bal("TCS", TCS_URL, "2026-03-31", equity_capital=362, reserves=106878,
            borrowings=11283, total_assets=181167),
        cfs("TCS", TCS_URL, "2026-03-31", cf_operating=52094),
    ],
    "market": MarketData(price=2667.0, shares_outstanding=362.0, as_of=RETRIEVED,
                         source="screener.in (price 08 Dec 2026 close)"),
    "fcf_reported": 48013,
}

SUNPHARMA = {
    "company": Company(internal_id="SUN", name="Sun Pharmaceutical Industries",
                       sector="Pharmaceuticals", industry="Pharma"),
    "stmts": [
        inc("SUN", SUN_URL, "2023-03-31", revenue=43886, ebitda=11650,
            depreciation=2529, interest=172, pbt=9408, net_profit=8513, eps=35.32),
        inc("SUN", SUN_URL, "2024-03-31", revenue=48497, ebitda=13018,
            depreciation=2557, interest=238, pbt=11088, net_profit=9610, eps=39.91),
        inc("SUN", SUN_URL, "2025-03-31", revenue=52578, ebitda=15114,
            depreciation=2575, interest=231, pbt=13752, net_profit=10965, eps=45.55),
        inc("SUN", SUN_URL, "2026-03-31", revenue=58462, ebitda=16501,
            depreciation=2938, interest=339, pbt=15119, net_profit=11509, eps=47.84),
        bal("SUN", SUN_URL, "2025-03-31", equity_capital=240, reserves=71978,
            borrowings=2362, total_assets=91908),
        bal("SUN", SUN_URL, "2026-03-31", equity_capital=240, reserves=83330,
            borrowings=4627, total_assets=108407),
        cfs("SUN", SUN_URL, "2026-03-31", cf_operating=12419),
    ],
    "market": MarketData(price=1920.0, shares_outstanding=240.0, as_of=RETRIEVED,
                         source="screener.in (price 08 Dec 2026 close)"),
    "fcf_reported": 8906,
}

LT = {
    "company": Company(internal_id="LT", name="Larsen & Toubro",
                       sector="Infrastructure", industry="Construction & engineering"),
    "stmts": [
        inc("LT", LT_URL, "2023-03-31", revenue=183341, ebitda=27166,
            depreciation=3502, interest=9445, pbt=17109, net_profit=12531, eps=74.50),
        inc("LT", LT_URL, "2024-03-31", revenue=221113, ebitda=28758,
            depreciation=3682, interest=9512, pbt=20517, net_profit=15547, eps=95.00),
        inc("LT", LT_URL, "2025-03-31", revenue=255734, ebitda=34551,
            depreciation=4121, interest=9925, pbt=23579, net_profit=17673, eps=109.35),
        inc("LT", LT_URL, "2026-03-31", revenue=285874, ebitda=36345,
            depreciation=4365, interest=10056, pbt=25976, net_profit=18954, eps=116.92),
        bal("LT", LT_URL, "2025-03-31", equity_capital=275, reserves=97381,
            borrowings=132409, total_assets=379114),
        bal("LT", LT_URL, "2026-03-31", equity_capital=275, reserves=109015,
            borrowings=125497, total_assets=452383),
        cfs("LT", LT_URL, "2026-03-31", cf_operating=16741),
    ],
    "market": MarketData(price=4160.0, shares_outstanding=137.5, as_of=RETRIEVED,
                         source="screener.in (price 08 Dec 2026 close)"),
    "fcf_reported": 12272,
}

# HDFC BANK — banking framework. FY2024 is the FIRST post-(HDFC Ltd)-merger year
# (merger effective 1 Jul 2023), so FY2023 is PRE-merger and NOT comparable; it is
# deliberately EXCLUDED (brief §6 — never combine incompatible structures). Only
# FY2024–FY2026 are fed, and even FY2024 is flagged (9 months merged). No cash-flow
# statement is fed: a bank's CFO is dominated by deposit/lending flows and is not an
# industrial cash-conversion signal. Bank line items (advances/NII/GNPA/deposits/
# CASA/CAR) are NOT exposed by the source, so NIM/GNPA/NNPA/CAR/credit-cost come
# back NOT_AVAILABLE — never approximated.
HDFCBANK = {
    "company": Company(internal_id="HDFCB", name="HDFC Bank",
                       sector="Banks", industry="Private sector bank"),
    "stmts": [
        inc("HDFCB", HDFC_URL, "2024-03-31", revenue=283649, ebitda=0,  # see note
            depreciation=3092, interest=154139, pbt=76569, net_profit=65446, eps=42.16),
        inc("HDFCB", HDFC_URL, "2025-03-31", revenue=336367, ebitda=0,
            depreciation=3805, interest=183894, pbt=96242, net_profit=73440, eps=46.26),
        inc("HDFCB", HDFC_URL, "2026-03-31", revenue=348615, ebitda=0,
            depreciation=4195, interest=185491, pbt=102141, net_profit=79219, eps=49.39),
        bal("HDFCB", HDFC_URL, "2025-03-31", equity_capital=765, reserves=521024,
            borrowings=634606, total_assets=4392110),
        bal("HDFCB", HDFC_URL, "2026-03-31", equity_capital=1539, reserves=584520,
            borrowings=588485, total_assets=4907701),
    ],
    "market": MarketData(price=871.0, shares_outstanding=1543.0, as_of=RETRIEVED,
                         source="screener.in (price 08 Dec 2026 close)"),
    # screener P&L "Operating Profit"/EBITDA is not meaningful for a bank, so it is
    # fed as 0-less (we set ebitda=0 above only so the identity ebit=ebitda-dep does
    # not fabricate an EBIT; the bank framework does not use ebitda/EBIT anyway).
    "bank_note": True,
}
# Correct the HDFC income records: a bank has no meaningful EBITDA/EBIT. Remove the
# fabricated 0 so those keys are truly absent (NOT_AVAILABLE), honouring §6.
for _r in HDFCBANK["stmts"]:
    if _r.statement_type == StatementType.INCOME:
        _r.line_items.pop("ebitda", None)
        _r.line_items.pop("operating_profit", None)

ALL = [RELIANCE, TCS, SUNPHARMA, LT, HDFCBANK]


def _fmt(m):
    if m is None:
        return "—"
    v = m.value
    vs = "NA" if v is None else ("%.4f" % v if isinstance(v, float) else str(v))
    return "%s %s [%s]" % (vs, m.unit, m.status.value)


def run_one(spec):
    cf = CompanyFinancials(spec["company"].internal_id, spec["stmts"])
    rep = analyse_company(cf, company=spec["company"], market=spec["market"],
                          today=TODAY)
    print("=" * 78)
    print("%s (%s)" % (spec["company"].name, spec["company"].internal_id))
    print("  sector framework : %s  |  analysed basis: %s"
          % (rep["sector_framework"]["key"], rep["basis_annual"]))
    print("  excludes         : %s" % ", ".join(rep["sector_framework"]["excludes"]) or "—")
    g = rep["growth"]
    print("  -- growth (YoY FY25->FY26, and 3Y CAGR FY23->FY26) --")
    for k in ("revenue", "operating_profit", "ebitda", "net_profit", "eps"):
        print("    %-18s YoY=%s | CAGR=%s"
              % (k, _fmt(g["annual_yoy"].get(k)), _fmt(g["cagr"].get(k))))
    p = rep["profitability"]
    print("  -- profitability (latest FY) --")
    for k in ("gross_margin", "operating_margin", "ebitda_margin", "net_margin",
              "roe", "roce", "roa"):
        print("    %-18s %s" % (k, _fmt(p.get(k))))
    h = rep["health"]
    print("  -- financial health --")
    for k in ("debt_to_equity", "interest_coverage", "current_ratio", "net_debt"):
        print("    %-18s %s" % (k, _fmt(h.get(k))))
    c = rep["cashflow"]
    print("  -- cash flow / earnings quality --")
    for k in ("cfo", "capex", "fcf", "cfo_to_pat"):
        print("    %-18s %s" % (k, _fmt(c.get(k))))
    v = rep["valuation"]
    print("  -- valuation (market-dependent; price %s) --" % spec["market"].as_of)
    for k in ("pe", "pb", "ev_ebitda", "earnings_yield", "price_to_sales"):
        print("    %-18s %s" % (k, _fmt(v.get(k))))
    sm = rep["sector_metrics"]
    if sm:
        print("  -- sector-specific --")
        for k in sorted(sm):
            print("    %-18s %s" % (k, _fmt(sm[k])))
    print("  FCF reported by source (cross-check only): %s"
          % spec.get("fcf_reported", "—"))
    print("  -- findings --")
    for f in rep["findings"]:
        print("    [%s] %s" % (f["category"], f["text"]))
    print("  -- data limitations --")
    for lim in rep["data_limitations"]:
        print("    * %s" % lim)
    return rep


if __name__ == "__main__":
    for spec in ALL:
        run_one(spec)
