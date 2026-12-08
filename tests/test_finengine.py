"""Phase 4 — fundamental analysis engine tests (brief §8).

Independently hand-calculated expected values on clearly-synthetic fixtures — the
tests do NOT reproduce the implementation's own arithmetic; each expected number is
worked out by hand in the comment. Covers financial calculations, annual +
quarterly comparisons, sector-specific metrics, missing values, zero denominators,
negative earnings, restatements, standalone vs consolidated, inconsistent periods
and data-quality propagation. Pure stdlib unittest; no network, no provider.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intel.finstore import normalize as N                                    # noqa: E402
from intel.finstore.model import (Basis, Company, DataQuality, PeriodType,   # noqa: E402
                                   StatementType, Unit)
from intel.finengine import (CompanyFinancials, MarketData, analyse_company, # noqa: E402
                             classify)
from intel.finengine import growth as G                                      # noqa: E402
from intel.finengine import profitability as P                               # noqa: E402
from intel.finengine import health as H                                      # noqa: E402
from intel.finengine import cashflow as CF                                   # noqa: E402
from intel.finengine import valuation as VAL                                 # noqa: E402
from intel.finengine import sectors as SEC                                   # noqa: E402
from intel.finengine import scoring as SC                                    # noqa: E402
from intel.finengine.metrics import MetricStatus, safe_cagr, safe_growth, safe_ratio  # noqa: E402

TODAY = dt.date(2026, 12, 8)


# ───────────────────────── fixture builders ─────────────────────────
def income(end, revenue=None, operating_profit=None, depreciation=None,
           net_profit=None, interest=None, pbt=None, eps=None, shares=None,
           pt=PeriodType.ANNUAL, basis=Basis.CONSOLIDATED, provider="prov_a",
           quality=DataQuality.RELIABLE, extra=None, rid=None):
    items = {"revenue": revenue, "operating_profit": operating_profit,
             "depreciation": depreciation, "net_profit": net_profit,
             "interest": interest, "pbt": pbt, "eps": eps, "shares": shares}
    if extra:
        items.update(extra)
    prov = N.make_provenance(provider, "income", retrieval_date="2026-04-01T00:00:00Z",
                             filing_date="2026-04-15")
    r = N.normalise_statement("C1", StatementType.INCOME, end, pt, basis, items,
                              Unit.CRORE, prov)
    r.quality = quality
    r.record_id = rid or ("inc_%s_%s" % (end, provider))
    return r


def balance(end, total_assets=None, total_liabilities=None, total_equity=None,
            total_debt=None, cash=None, current_assets=None, current_liabilities=None,
            pt=PeriodType.ANNUAL, basis=Basis.CONSOLIDATED, provider="prov_a",
            quality=DataQuality.RELIABLE, extra=None, rid=None):
    items = {"total_assets": total_assets, "total_liabilities": total_liabilities,
             "total_equity": total_equity, "total_debt": total_debt,
             "cash_and_equivalents": cash, "current_assets": current_assets,
             "current_liabilities": current_liabilities}
    if extra:
        items.update(extra)
    prov = N.make_provenance(provider, "balance", retrieval_date="2026-04-01T00:00:00Z")
    r = N.normalise_statement("C1", StatementType.BALANCE, end, pt, basis, items,
                              Unit.CRORE, prov)
    r.quality = quality
    r.record_id = rid or ("bs_%s_%s" % (end, provider))
    return r


def cashflow(end, cf_operating=None, capex=None, pt=PeriodType.ANNUAL,
             basis=Basis.CONSOLIDATED, provider="prov_a",
             quality=DataQuality.RELIABLE, rid=None):
    items = {"cf_operating": cf_operating, "capex": capex, "cf_investing": None,
             "cf_financing": None, "cash_opening": None, "cash_closing": None}
    prov = N.make_provenance(provider, "cashflow", retrieval_date="2026-04-01T00:00:00Z")
    r = N.normalise_statement("C1", StatementType.CASHFLOW, end, pt, basis, items,
                              Unit.CRORE, prov)
    r.quality = quality
    r.record_id = rid or ("cf_%s_%s" % (end, provider))
    return r


def three_year_company():
    return [
        income("2024-03-31", revenue=800, operating_profit=120, depreciation=30,
               net_profit=70, interest=10, pbt=75),
        income("2025-03-31", revenue=900, operating_profit=130, depreciation=32,
               net_profit=80, interest=10, pbt=85),
        income("2026-03-31", revenue=1000, operating_profit=150, depreciation=35,
               net_profit=90, interest=12, pbt=95, eps=9.0, shares=10.0),
        balance("2025-03-31", total_assets=1800, total_liabilities=1100,
                total_equity=700, total_debt=280, cash=90,
                current_assets=560, current_liabilities=380),
        balance("2026-03-31", total_assets=2000, total_liabilities=1200,
                total_equity=800, total_debt=300, cash=100,
                current_assets=600, current_liabilities=400),
        cashflow("2026-03-31", cf_operating=120, capex=40),
    ]


# ───────────────────────── core arithmetic ─────────────────────────
class SafeArithmetic(unittest.TestCase):
    def test_ratio_ok(self):
        # 90 / 800 * 100 = 11.25
        r = safe_ratio("x", 90, 800, unit="%", pct=True, methodology="", inputs={})
        self.assertEqual(r.status, MetricStatus.CALCULATED)
        self.assertAlmostEqual(r.value, 11.25, places=4)

    def test_zero_denominator_is_flagged_not_zero(self):
        r = safe_ratio("x", 90, 0, unit="x", methodology="", inputs={})
        self.assertIsNone(r.value)
        self.assertEqual(r.status, MetricStatus.INVALID_DENOMINATOR)

    def test_missing_input_is_not_available_never_zero(self):
        r = safe_ratio("x", None, 800, unit="x", methodology="", inputs={})
        self.assertIsNone(r.value)
        self.assertEqual(r.status, MetricStatus.NOT_AVAILABLE)

    def test_growth_handles_negative_base_and_flags(self):
        # current 50, prior -20: (50 - (-20)) / 20 * 100 = 350, with a sign-change note
        r = safe_growth("g", 50, -20, methodology="", inputs={})
        self.assertAlmostEqual(r.value, 350.0, places=4)
        self.assertTrue(any("sign change" in n for n in r.notes))

    def test_cagr_rejects_nonpositive_endpoints(self):
        r = safe_cagr("c", 100, -50, 3.0, methodology="", inputs={})
        self.assertIsNone(r.value)
        self.assertEqual(r.status, MetricStatus.INVALID_INPUT)

    def test_cagr_value(self):
        # (1000/800)^(1/2) - 1 = 1.25^0.5 - 1 = 0.1180339... → 11.8034 %
        r = safe_cagr("c", 1000, 800, 2.0, methodology="", inputs={})
        self.assertAlmostEqual(r.value, 11.8034, places=3)


# ───────────────────────── growth ─────────────────────────
class Growth(unittest.TestCase):
    def setUp(self):
        self.cf = CompanyFinancials("C1", three_year_company())

    def test_revenue_cagr_over_three_years(self):
        # 800 → 1000 across 2024-03-31..2026-03-31 (730 days / 365.25 = 1.99863 y)
        # (1000/800)^(1/1.99863) - 1 = 11.812 %  (hand: ln1.25/1.99863=0.11165→e-1)
        m = G.cagr(self.cf)["revenue"]
        self.assertEqual(m.status, MetricStatus.CALCULATED)
        self.assertAlmostEqual(m.value, 11.812, places=2)

    def test_annual_yoy_pat(self):
        # 80 → 90 : (90-80)/80*100 = 12.5
        m = G.yoy_growth(self.cf, PeriodType.ANNUAL)["net_profit"]
        self.assertAlmostEqual(m.value, 12.5, places=4)
        self.assertEqual(m.periods, ["2025-03-31", "2026-03-31"])

    def test_quarterly_yoy_requires_comparable_quarter(self):
        stmts = [
            income("2025-09-30", revenue=200, net_profit=18, pt=PeriodType.QUARTERLY),
            income("2026-09-30", revenue=240, net_profit=24, pt=PeriodType.QUARTERLY),
        ]
        cf = CompanyFinancials("C1", stmts)
        # revenue 200 → 240 YoY = 20 %
        m = G.yoy_growth(cf, PeriodType.QUARTERLY)["revenue"]
        self.assertAlmostEqual(m.value, 20.0, places=4)

    def test_insufficient_periods_flagged_not_zero(self):
        cf = CompanyFinancials("C1", [income("2026-03-31", revenue=1000, net_profit=90)])
        m = G.cagr(cf)["revenue"]
        self.assertIsNone(m.value)
        self.assertEqual(m.status, MetricStatus.INSUFFICIENT_PERIODS)

    def test_gross_profit_growth_uses_cogs_fallback(self):
        # GP(2025) = 900-560 = 340 ; GP(2026) = 1000-600 = 400 → (400-340)/340 = 17.647%
        stmts = [income("2025-03-31", revenue=900, net_profit=80, extra={"cogs": 560}),
                 income("2026-03-31", revenue=1000, net_profit=90, extra={"cogs": 600})]
        m = G.yoy_growth(CompanyFinancials("C1", stmts), PeriodType.ANNUAL)["gross_profit"]
        self.assertAlmostEqual(m.value, 17.6471, places=3)


# ───────────────────────── profitability ─────────────────────────
class Profitability(unittest.TestCase):
    def setUp(self):
        self.cf = CompanyFinancials("C1", three_year_company())
        self.p = P.analyse(self.cf)

    def test_net_margin(self):
        # 90 / 1000 * 100 = 9.0
        self.assertAlmostEqual(self.p["net_margin"].value, 9.0, places=4)

    def test_roe_uses_average_equity_when_two_balance_sheets(self):
        # avg equity = (700 + 800)/2 = 750 ; ROE = 90/750*100 = 12.0
        m = self.p["roe"]
        self.assertAlmostEqual(m.value, 12.0, places=4)
        self.assertTrue(m.inputs["averaged"])

    def test_roce_india_convention_ebit_over_capital_employed(self):
        # EBIT = operating_profit 150 ; capital employed (period-end) = 800 + 300 = 1100
        # ROCE = 150 / 1100 * 100 = 13.6364
        self.assertAlmostEqual(self.p["roce"].value, 13.6364, places=3)

    def test_single_balance_sheet_falls_back_and_flags(self):
        stmts = [income("2026-03-31", revenue=1000, net_profit=90),
                 balance("2026-03-31", total_assets=2000, total_equity=800,
                         total_debt=300)]
        p = P.analyse(CompanyFinancials("C1", stmts))
        # one balance sheet → period-end equity 800 → ROE 90/800 = 11.25, flagged
        self.assertAlmostEqual(p["roe"].value, 11.25, places=4)
        self.assertFalse(p["roe"].inputs["averaged"])
        self.assertTrue(any("single balance sheet" in n for n in p["roe"].notes))

    def test_negative_earnings_margin_is_negative_not_hidden(self):
        stmts = [income("2026-03-31", revenue=1000, net_profit=-50)]
        p = P.analyse(CompanyFinancials("C1", stmts))
        # -50 / 1000 * 100 = -5.0  (a loss is reported, never suppressed)
        self.assertAlmostEqual(p["net_margin"].value, -5.0, places=4)

    def test_gross_margin_falls_back_to_revenue_minus_cogs(self):
        # no direct gross_profit, but revenue 1000 & COGS 620 → GP 380 → 38.0 %
        stmts = [income("2026-03-31", revenue=1000, net_profit=90,
                        extra={"cogs": 620})]
        p = P.analyse(CompanyFinancials("C1", stmts))
        self.assertAlmostEqual(p["gross_margin"].value, 38.0, places=4)

    def test_gross_margin_na_without_gross_profit_or_cogs(self):
        # revenue present but neither gross_profit nor COGS → NOT_AVAILABLE, not 0
        stmts = [income("2026-03-31", revenue=1000, net_profit=90)]
        p = P.analyse(CompanyFinancials("C1", stmts))
        self.assertIsNone(p["gross_margin"].value)
        self.assertEqual(p["gross_margin"].status, MetricStatus.NOT_AVAILABLE)


# ───────────────────────── health ─────────────────────────
class Health(unittest.TestCase):
    def setUp(self):
        self.h = H.analyse(CompanyFinancials("C1", three_year_company()))

    def test_debt_to_equity(self):
        # 300 / 800 = 0.375
        self.assertAlmostEqual(self.h["debt_to_equity"].value, 0.375, places=4)

    def test_current_ratio(self):
        # 600 / 400 = 1.5
        self.assertAlmostEqual(self.h["current_ratio"].value, 1.5, places=4)

    def test_net_debt_sign(self):
        # 300 - 100 = 200 (net debt positive)
        self.assertAlmostEqual(self.h["net_debt"].value, 200.0, places=4)

    def test_interest_coverage(self):
        # EBIT 150 / interest 12 = 12.5
        self.assertAlmostEqual(self.h["interest_coverage"].value, 12.5, places=4)

    def test_missing_balance_sheet_not_zero(self):
        h = H.analyse(CompanyFinancials("C1", [income("2026-03-31", revenue=1000)]))
        self.assertIsNone(h["debt_to_equity"].value)
        self.assertEqual(h["debt_to_equity"].status, MetricStatus.NOT_AVAILABLE)


# ───────────────────────── cash flow & earnings quality ─────────────────────────
class CashFlow(unittest.TestCase):
    def test_fcf_and_conversion(self):
        cf = CompanyFinancials("C1", three_year_company())
        c = CF.analyse(cf)
        self.assertAlmostEqual(c["fcf"].value, 80.0, places=4)          # 120 - 40
        self.assertAlmostEqual(c["cfo_to_pat"].value, 120 / 90, places=4)  # 1.3333

    def test_fcf_not_computed_without_capex(self):
        cf = CompanyFinancials("C1", [cashflow("2026-03-31", cf_operating=120)])
        c = CF.analyse(cf)
        self.assertIsNone(c["fcf"].value)   # never CFO - 0
        self.assertEqual(c["fcf"].status, MetricStatus.NOT_AVAILABLE)

    def test_persistent_divergence_flagged_over_series(self):
        # CFO far below PAT every year (0.5x), 3 years → persistent divergence note
        stmts = []
        for end, pat in (("2024-03-31", 70), ("2025-03-31", 80), ("2026-03-31", 90)):
            stmts.append(income(end, revenue=1000, net_profit=pat))
            stmts.append(cashflow(end, cf_operating=pat * 0.5, capex=10))
        c = CF.analyse(CompanyFinancials("C1", stmts))
        eq = c["earnings_quality"]
        self.assertTrue(any("persistent divergence" in n for n in eq.notes))
        self.assertEqual(eq.inputs["years"], 3)


# ───────────────────────── valuation (market-dependent) ─────────────────────────
class Valuation(unittest.TestCase):
    def setUp(self):
        self.cf = CompanyFinancials("C1", three_year_company())

    def test_pe_and_pb_and_yield(self):
        mkt = MarketData(price=180.0, shares_outstanding=10.0, as_of="2026-12-08",
                         source="test")
        v = VAL.analyse(self.cf, mkt, today=TODAY)
        # market cap = 180 * 10 = 1800 ; P/E = 1800/90 = 20 ; P/B = 1800/800 = 2.25
        self.assertAlmostEqual(v["pe"].value, 20.0, places=4)
        self.assertAlmostEqual(v["pb"].value, 2.25, places=4)
        # earnings yield = 90/1800*100 = 5.0
        self.assertAlmostEqual(v["earnings_yield"].value, 5.0, places=4)
        self.assertEqual(v["pe"].status, MetricStatus.CALCULATED)

    def test_ev_ebitda(self):
        mkt = MarketData(price=180.0, shares_outstanding=10.0, as_of="2026-12-08")
        v = VAL.analyse(self.cf, mkt, today=TODAY)
        # EBITDA = op 150 + dep 35 = 185 ; net debt = 300 - 100 = 200
        # EV = 1800 + 200 = 2000 ; EV/EBITDA = 2000/185 = 10.8108
        self.assertAlmostEqual(v["ev_ebitda"].value, 10.8108, places=3)

    def test_stale_price_is_flagged_not_silently_used(self):
        # price 30 days old vs 5-day tolerance → computed but STALE_MARKET_DATA
        mkt = MarketData(price=180.0, shares_outstanding=10.0, as_of="2026-11-08")
        v = VAL.analyse(self.cf, mkt, today=TODAY, max_staleness_days=5)
        self.assertEqual(v["pe"].status, MetricStatus.STALE_MARKET_DATA)
        self.assertIsNotNone(v["pe"].value)
        self.assertTrue(any("days old" in n for n in v["pe"].notes))

    def test_no_market_data_is_not_available(self):
        v = VAL.analyse(self.cf, None, today=TODAY)
        self.assertEqual(v["pe"].status, MetricStatus.NOT_AVAILABLE)
        self.assertIsNone(v["pe"].value)


# ───────────────────────── sector frameworks ─────────────────────────
class Sectors(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(classify("Banks").key, "banks")
        self.assertEqual(classify("NBFC", "Housing finance").key, "nbfc")
        self.assertEqual(classify("Information Technology").key, "it")
        self.assertEqual(classify("Pharmaceuticals").key, "pharma")
        self.assertEqual(classify("Something weird").key, "other")

    def test_bank_excludes_de_and_roce(self):
        fw = classify("Banks")
        self.assertIn("debt_to_equity", fw.excludes)
        self.assertIn("roce", fw.excludes)
        self.assertNotIn("debt_to_equity", fw.applies)
        self.assertNotIn("roce", fw.applies)

    def test_bank_specific_metrics_nim_gnpa_casa(self):
        # NII 100 / earning assets 2000 = 5% ; GNPA 60/advances 1500 = 4% ;
        # CASA 450/deposits 1000 = 45% ; credit cost provisions 30/1500 = 2%
        inc = income("2026-03-31", revenue=200, net_profit=40,
                     extra={"net_interest_income": 100, "provisions": 30})
        bs = balance("2026-03-31", total_assets=2000, total_equity=200,
                     extra={"average_earning_assets": 2000, "gross_npa": 60,
                            "net_npa": 15, "advances": 1500, "deposits": 1000,
                            "casa_deposits": 450, "capital_adequacy": 16.0})
        cf = CompanyFinancials("C1", [inc, bs])
        m = SEC.compute_specific(cf, classify("Banks"))
        self.assertAlmostEqual(m["nim"].value, 5.0, places=4)
        self.assertAlmostEqual(m["gnpa_pct"].value, 4.0, places=4)       # 60/1500
        self.assertAlmostEqual(m["nnpa_pct"].value, 1.0, places=4)       # 15/1500
        self.assertAlmostEqual(m["casa_ratio"].value, 45.0, places=4)
        self.assertAlmostEqual(m["credit_cost"].value, 2.0, places=4)
        self.assertAlmostEqual(m["capital_adequacy"].value, 16.0, places=4)

    def test_reported_npa_ratio_preferred_when_present(self):
        bs = balance("2026-03-31", total_assets=2000, total_equity=200,
                     extra={"gross_npa_pct": 3.2, "advances": 1500, "gross_npa": 999})
        m = SEC.compute_specific(CompanyFinancials("C1", [bs]), classify("Banks"))
        # reported 3.2 % is used, NOT 999/1500
        self.assertAlmostEqual(m["gnpa_pct"].value, 3.2, places=4)

    def test_manufacturing_specific_metrics(self):
        inc = income("2026-03-31", revenue=1000, operating_profit=150, net_profit=90)
        bs = balance("2026-03-31", total_assets=2000, total_equity=800,
                     current_assets=600, current_liabilities=400)
        cf = cashflow("2026-03-31", cf_operating=120, capex=80)
        m = SEC.compute_specific(CompanyFinancials("C1", [inc, bs, cf]),
                                 classify("Manufacturing"))
        self.assertAlmostEqual(m["asset_turnover"].value, 0.5, places=4)     # 1000/2000
        self.assertAlmostEqual(m["working_capital"].value, 200.0, places=4)  # 600-400
        self.assertAlmostEqual(m["capex_intensity"].value, 8.0, places=4)    # 80/1000

    def test_insurance_reports_verbatim_or_unavailable_never_approximated(self):
        fw = classify("Insurance")
        # the framework now has real sector metrics, but they are REPORTED/computed
        # from disclosed inputs — never approximated.
        self.assertEqual(fw.specific,
                         ["solvency_ratio", "combined_ratio", "vnb_margin", "claims_ratio"])
        self.assertIn("debt_to_equity", fw.excludes)
        # with none of the insurance keys present, every specific metric is NOT_AVAILABLE
        inc = income("2026-03-31", revenue=500, net_profit=60)
        m = SEC.compute_specific(CompanyFinancials("C1", [inc]), fw)
        for k in fw.specific:
            self.assertIsNone(m[k].value, "%s should be NA without inputs" % k)
            self.assertEqual(m[k].status, MetricStatus.NOT_AVAILABLE)

    def test_insurance_specific_metrics_when_disclosed(self):
        from intel.finengine.metrics import MetricKind
        # solvency 1.9x & VNB 26.5% reported; claims 300 / net premium 500 = 60%
        inc = income("2026-03-31", revenue=500, net_profit=60,
                     extra={"solvency_ratio": 1.9, "combined_ratio": 98.5,
                            "vnb_margin": 26.5, "claims_incurred": 300,
                            "net_premium_income": 500})
        m = SEC.compute_specific(CompanyFinancials("C1", [inc]), classify("Life insurance"))
        self.assertAlmostEqual(m["solvency_ratio"].value, 1.9, places=4)
        self.assertEqual(m["solvency_ratio"].kind, MetricKind.REPORTED)  # verbatim
        self.assertAlmostEqual(m["combined_ratio"].value, 98.5, places=4)
        self.assertAlmostEqual(m["vnb_margin"].value, 26.5, places=4)
        self.assertAlmostEqual(m["claims_ratio"].value, 60.0, places=4)  # 300/500 (calc)


# ───────────────────────── basis & restatements ─────────────────────────
class BasisAndRestatement(unittest.TestCase):
    def test_consolidated_preferred_over_standalone(self):
        stmts = [
            income("2026-03-31", revenue=1000, net_profit=90, basis=Basis.CONSOLIDATED),
            income("2026-03-31", revenue=700, net_profit=60, basis=Basis.STANDALONE,
                   provider="prov_b", rid="inc_standalone"),
        ]
        cf = CompanyFinancials("C1", stmts)
        self.assertEqual(cf.basis_in_use(PeriodType.ANNUAL), Basis.CONSOLIDATED)
        p = P.analyse(cf)
        self.assertAlmostEqual(p["net_margin"].value, 9.0, places=4)  # 90/1000 consolidated

    def test_analysis_never_mixes_two_bases(self):
        # a standalone balance sheet must not combine with a consolidated income stmt
        stmts = [
            income("2026-03-31", revenue=1000, net_profit=90, basis=Basis.CONSOLIDATED),
            balance("2026-03-31", total_equity=800, total_debt=300,
                    basis=Basis.STANDALONE),
        ]
        cf = CompanyFinancials("C1", stmts)
        # income is consolidated (preferred); no consolidated balance sheet exists,
        # so ROE cannot be computed on one basis → NOT_AVAILABLE, never cross-basis.
        p = P.analyse(cf)
        self.assertEqual(p["roe"].status, MetricStatus.NOT_AVAILABLE)

    def test_restatement_uses_latest_corrected_figure(self):
        from intel.finstore.store import InMemoryFinStore
        from intel.finengine import from_store
        store = InMemoryFinStore()
        store.upsert_company(Company(internal_id="C1", name="Test"))
        orig = income("2026-03-31", revenue=1000, net_profit=90)
        orig.record_id = None
        store.put_statement(orig)
        # a later pull materially changes net_profit (90 → 60): a restatement
        restated = income("2026-03-31", revenue=1000, net_profit=60)
        restated.record_id = None
        status = store.put_statement(restated)
        self.assertEqual(status, "restated")
        cf = from_store(store, "C1")
        p = P.analyse(cf)
        # engine analyses the corrected 60 → net margin 6.0, not 9.0
        self.assertAlmostEqual(p["net_margin"].value, 6.0, places=4)
        self.assertTrue(cf.has_restatements())


# ───────────────────────── data quality & scoring ─────────────────────────
class QualityAndScoring(unittest.TestCase):
    def test_metric_quality_is_worst_of_inputs(self):
        # income RELIABLE, balance SUPPLEMENTARY → ROE quality = SUPPLEMENTARY
        stmts = [income("2026-03-31", revenue=1000, net_profit=90),
                 balance("2026-03-31", total_equity=800,
                         quality=DataQuality.SUPPLEMENTARY)]
        p = P.analyse(CompanyFinancials("C1", stmts))
        self.assertEqual(p["roe"].data_quality, DataQuality.SUPPLEMENTARY)

    def test_missing_metric_is_unscored_not_a_penalty(self):
        a = SC.assess_one("roe", None)
        self.assertEqual(a.rating, "UNSCORED")

    def test_no_universal_score_without_weights(self):
        cf = CompanyFinancials("C1", three_year_company())
        rep = analyse_company(cf, sector="Information Technology", today=TODAY)
        self.assertIsNone(rep["composite_score"])
        self.assertIn("no composite", rep["composite_note"])

    def test_composite_only_with_explicit_weights_and_enough_metrics(self):
        cf = CompanyFinancials("C1", three_year_company())
        mkt = MarketData(price=180.0, shares_outstanding=10.0, as_of="2026-12-08")
        weights = {"roe": 1, "roce": 1, "net_margin": 1, "revenue_cagr": 1,
                   "net_profit_cagr": 1, "debt_to_equity": 1}
        rep = analyse_company(cf, sector="FMCG", market=mkt, today=TODAY,
                              weights=weights)
        self.assertIsNotNone(rep["composite_score"])
        self.assertTrue(0 <= rep["composite_score"] <= 100)

    def test_sector_weight_profile_is_opt_in_only(self):
        cf = CompanyFinancials("C1", three_year_company())
        # default: no score even with a classified sector
        base = analyse_company(cf, sector="FMCG", today=TODAY)
        self.assertIsNone(base["composite_score"])
        # opt-in to the documented FMCG (industrial) profile → a score appears
        opted = analyse_company(cf, sector="FMCG", today=TODAY, use_sector_weights=True)
        self.assertIsNotNone(opted["composite_score"])
        self.assertTrue(0 <= opted["composite_score"] <= 100)

    def test_insurance_has_no_sector_weight_profile(self):
        cf = CompanyFinancials("C1", three_year_company())
        # insurance has no defensible profile → opt-in still declines a score
        rep = analyse_company(cf, sector="Life insurance", today=TODAY,
                              use_sector_weights=True)
        self.assertIsNone(rep["composite_score"])
        self.assertIn("no composite", rep["composite_note"])


# ───────────────────────── full report & provenance ─────────────────────────
class FullReport(unittest.TestCase):
    def test_report_shape_and_findings_backed_by_data(self):
        cf = CompanyFinancials("C1", three_year_company())
        mkt = MarketData(price=180.0, shares_outstanding=10.0, as_of="2026-12-08")
        rep = analyse_company(cf, company=Company(internal_id="C1", name="Acme",
                              sector="Information Technology"), market=mkt, today=TODAY)
        for section in ("growth", "profitability", "health", "cashflow", "valuation",
                        "sector_metrics", "assessments", "findings", "data_limitations",
                        "sector_framework"):
            self.assertIn(section, rep)
        self.assertEqual(rep["sector_framework"]["key"], "it")
        # every finding carries evidence
        self.assertTrue(rep["findings"])
        for f in rep["findings"]:
            self.assertTrue(f["evidence"], "finding has no evidence: %s" % f["text"])

    def test_provenance_is_traceable_on_every_metric(self):
        cf = CompanyFinancials("C1", three_year_company())
        p = P.analyse(cf)
        self.assertTrue(p["roe"].provenance)
        self.assertEqual(p["roe"].provenance[0]["provider"], "prov_a")
        self.assertIn("period_end", p["roe"].provenance[0])

    def test_inconsistent_periods_not_compared(self):
        # two annual income statements 6 months apart are NOT a YoY pair
        stmts = [income("2025-09-30", revenue=800, net_profit=70),
                 income("2026-03-31", revenue=1000, net_profit=90)]
        cf = CompanyFinancials("C1", stmts)
        m = G.yoy_growth(cf, PeriodType.ANNUAL)["revenue"]
        self.assertEqual(m.status, MetricStatus.INSUFFICIENT_PERIODS)


if __name__ == "__main__":
    unittest.main()
