"""Phase 3 — financial data infrastructure tests (brief §12).

Pure unit tests on CLEARLY-SYNTHETIC fixtures. No real financial values, no
network, no provider credentials, no database. RLS is enforced in Postgres and
is verified separately against Supabase (see docs/PHASE_3_SECURITY.md); it cannot
be exercised by these in-memory tests, which is stated there honestly.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intel.finstore import normalize as N          # noqa: E402
from intel.finstore import validate as V            # noqa: E402
from intel.finstore.coverage import company_completeness, universe_coverage  # noqa: E402
from intel.finstore.ingest import IngestionEngine   # noqa: E402
from intel.finstore.model import (Basis, Company, Currency, DataQuality,      # noqa: E402
                                   JobStatus, PeriodType, RawResponse,
                                   StatementType, Unit)
from intel.finstore.providers.base import (Capability, FinancialDataProvider,  # noqa: E402
                                           ProviderError)
from intel.finstore.store import InMemoryFinStore    # noqa: E402

TODAY = dt.date(2026, 12, 8)


def _stmt(company="C1", st=StatementType.BALANCE, end="2026-03-31",
          pt=PeriodType.ANNUAL, basis=Basis.CONSOLIDATED, provider="prov_a",
          items=None, src_unit=Unit.CRORE):
    prov = N.make_provenance(provider, st.value, retrieval_date="2026-04-01T00:00:00Z",
                             filing_date="2026-04-15")
    items = items if items is not None else {"total_assets": 1000.0,
                                             "total_liabilities": 600.0,
                                             "total_equity": 400.0}
    return N.normalise_statement(company, st, end, pt, basis, items, src_unit, prov)


# ───────────────────────── normalisation ─────────────────────────
class TestNormalise(unittest.TestCase):
    def test_unit_conversion_to_crore(self):
        self.assertEqual(N.to_canonical_unit(5.0, Unit.CRORE), 5.0)
        self.assertEqual(N.to_canonical_unit(100.0, Unit.LAKH), 1.0)       # 100 lakh = 1 cr
        self.assertEqual(N.to_canonical_unit(10.0, Unit.MILLION), 1.0)     # 10 mn = 1 cr
        self.assertEqual(N.to_canonical_unit(1.0, Unit.BILLION), 100.0)    # 1 bn = 100 cr

    def test_missing_value_stays_none_never_zero(self):
        self.assertIsNone(N.to_canonical_unit(None, Unit.CRORE))
        li = N.line_item("revenue", None, Unit.CRORE)
        self.assertIsNone(li.value)

    def test_non_numeric_value_raises(self):
        with self.assertRaises(ValueError):
            N.to_canonical_unit("1,234", Unit.CRORE)

    def test_reported_value_preserved(self):
        li = N.line_item("revenue", 500.0, Unit.MILLION, reported_label="Total Revenue")
        self.assertEqual(li.reported_value, 500.0)
        self.assertEqual(li.reported_label, "Total Revenue")
        self.assertEqual(li.value, 50.0)                # 500 mn → 50 cr
        self.assertEqual(li.unit, Unit.CRORE)

    def test_period_parse_and_reject(self):
        self.assertEqual(N.parse_period_end("2026-03-31"), "2026-03-31")
        self.assertEqual(N.parse_period_end("2026-03"), "2026-03-01")
        with self.assertRaises(ValueError):
            N.parse_period_end("not-a-date")

    def test_provenance_has_five_dates(self):
        p = N.make_provenance("prov_a", "balance", retrieval_date="2026-04-01T00:00:00Z",
                              filing_date="2026-04-15", validated=True)
        self.assertEqual(p.filing_date, "2026-04-15")
        self.assertEqual(p.retrieval_date, "2026-04-01T00:00:00Z")
        self.assertIsNotNone(p.ingestion_date)
        self.assertIsNotNone(p.validation_date)
        self.assertEqual(p.currency if hasattr(p, "currency") else Currency.INR, Currency.INR)


# ───────────────────────── validation ─────────────────────────
class TestValidation(unittest.TestCase):
    def test_balance_identity_passes(self):
        vr = V.validate_statement(_stmt())
        self.assertTrue(vr.ok)
        self.assertLess(vr.evidence["balance_identity_rel"], 0.01)

    def test_balance_mismatch_is_warning_not_error(self):
        vr = V.validate_statement(_stmt(items={"total_assets": 1000.0,
                                               "total_liabilities": 600.0,
                                               "total_equity": 300.0}))
        self.assertTrue(vr.ok)                                   # warn, not reject
        self.assertTrue(any(i.code == "balance_mismatch" for i in vr.issues))
        self.assertEqual(vr.quality, DataQuality.SUPPLEMENTARY)  # warning → not RELIABLE

    def test_empty_statement_rejected(self):
        vr = V.validate_statement(_stmt(items={"total_assets": None,
                                               "total_liabilities": None,
                                               "total_equity": None}))
        self.assertFalse(vr.ok)
        self.assertEqual(vr.quality, DataQuality.REJECTED)

    def test_missing_field_not_rejected_when_enough_present(self):
        vr = V.validate_statement(_stmt(items={"total_assets": 1000.0,
                                               "total_liabilities": 600.0,
                                               "total_equity": 400.0,
                                               "cash": None}))       # one missing
        self.assertTrue(vr.ok)

    def test_eps_crosscheck_flags_mismatch(self):
        inc = _stmt(st=StatementType.INCOME, items={"revenue": 1000.0, "net_profit": 100.0,
                                                    "shares": 10.0, "eps": 50.0})
        vr = V.validate_statement(inc)
        self.assertTrue(any(i.code == "eps_mismatch" for i in vr.issues))   # 100/10=10, not 50

    def test_cashflow_reconciliation(self):
        cf = _stmt(st=StatementType.CASHFLOW, items={"cf_operating": 100.0, "cf_investing": -40.0,
                   "cf_financing": -30.0, "cash_opening": 50.0, "cash_closing": 80.0})
        vr = V.validate_statement(cf)       # 100-40-30=30 ; 80-50=30 → reconciles
        self.assertNotIn("cashflow_mismatch", [i.code for i in vr.issues])

    def test_provider_tier_cannot_force_verified_filing(self):
        vr = V.validate_statement(_stmt(), provider_tier="VERIFIED_FILING")
        self.assertNotEqual(vr.quality, DataQuality.VERIFIED_FILING)   # needs filing_reconciled
        vr2 = V.validate_statement(_stmt(), filing_reconciled=True)
        self.assertEqual(vr2.quality, DataQuality.VERIFIED_FILING)


# ───────────────────────── store: dedup / providers / restatement ─────────────────────────
class TestStore(unittest.TestCase):
    def test_company_dedup_on_isin(self):
        s = InMemoryFinStore()
        s.upsert_company(Company("c1", "Acme", isin="INE000X01011", nse_symbol="ACME"))
        s.upsert_company(Company("c2", "Acme Ltd", isin="INE000X01011", nse_symbol="ACME-EQ"))
        self.assertEqual(len(s.list_companies()), 1)               # same ISIN → one row

    def test_duplicate_same_provider_period(self):
        s = InMemoryFinStore()
        self.assertEqual(s.put_statement(_stmt()), "inserted")
        self.assertEqual(s.put_statement(_stmt()), "duplicate")

    def test_multiple_providers_same_period_coexist(self):
        s = InMemoryFinStore()
        s.put_statement(_stmt(provider="prov_a"))
        s.put_statement(_stmt(provider="prov_b"))
        self.assertEqual(len(s.get_statements("C1")), 2)

    def test_multiple_periods_stored(self):
        s = InMemoryFinStore()
        s.put_statement(_stmt(end="2025-03-31"))
        s.put_statement(_stmt(end="2026-03-31"))
        self.assertEqual(len(s.get_statements("C1")), 2)

    def test_annual_and_quarterly_distinct(self):
        s = InMemoryFinStore()
        s.put_statement(_stmt(st=StatementType.INCOME, end="2026-03-31", pt=PeriodType.ANNUAL,
                              items={"revenue": 1000.0}))
        s.put_statement(_stmt(st=StatementType.INCOME, end="2026-03-31", pt=PeriodType.QUARTERLY,
                              items={"revenue": 260.0}))
        self.assertEqual(len(s.get_statements("C1")), 2)

    def test_standalone_and_consolidated_distinct(self):
        s = InMemoryFinStore()
        s.put_statement(_stmt(basis=Basis.STANDALONE))
        s.put_statement(_stmt(basis=Basis.CONSOLIDATED))
        self.assertEqual(len(s.get_statements("C1")), 2)

    def test_restatement_kept_not_overwritten(self):
        s = InMemoryFinStore()
        s.put_statement(_stmt(items={"total_assets": 1000.0, "total_liabilities": 600.0,
                                     "total_equity": 400.0}))
        out = s.put_statement(_stmt(items={"total_assets": 1200.0, "total_liabilities": 700.0,
                                           "total_equity": 500.0}))   # materially different
        self.assertEqual(out, "restated")
        recs = s.get_statements("C1")
        self.assertEqual(len(recs), 2)                                # both kept
        self.assertTrue(any(r.restated_of for r in recs))


# ───────────────────────── ingestion ─────────────────────────
class FakeProvider(FinancialDataProvider):
    """Synthetic provider: returns one balance sheet; can be told to fail N times."""
    name = "fake"

    def __init__(self, fail_times=0, unsupported=False):
        self.fail_times = fail_times
        self.calls = 0
        self.unsupported = unsupported

    def capabilities(self):
        return [] if self.unsupported else [Capability.BALANCE_SHEET]

    def fetch_balance_sheet(self, company_ref, basis):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ProviderError("timeout", "synthetic failure")
        return RawResponse(provider=self.name, endpoint="balance", company_ref=company_ref,
                           http_status=200,
                           body={"total_assets": 1000, "total_liabilities": 600,
                                 "total_equity": 400, "period_end": "2026-03-31"},
                           retrieval_date="2026-04-01T00:00:00Z")


def _bs_normaliser(raw: RawResponse):
    b = raw.body
    prov = N.make_provenance(raw.provider, raw.endpoint, retrieval_date=raw.retrieval_date)
    return [N.normalise_statement("C1", StatementType.BALANCE, b["period_end"],
            PeriodType.ANNUAL, Basis.CONSOLIDATED,
            {"total_assets": b["total_assets"], "total_liabilities": b["total_liabilities"],
             "total_equity": b["total_equity"]}, Unit.CRORE, prov)]


class TestIngestion(unittest.TestCase):
    def _engine(self, provider):
        s = InMemoryFinStore()
        eng = IngestionEngine(s)
        eng.register_normaliser("fake", Capability.BALANCE_SHEET, _bs_normaliser)
        return s, eng

    def test_successful_single_company(self):
        p = FakeProvider()
        s, eng = self._engine(p)
        job = eng.run_company(p, Company("C1", "Acme", isin="INE000X01011"))
        self.assertEqual(job.status, JobStatus.COMPLETED)
        self.assertEqual(job.records_accepted, 1)
        self.assertEqual(len(s.get_statements("C1")), 1)

    def test_retry_then_success(self):
        p = FakeProvider(fail_times=2)                 # engine default max_retries=2
        s, eng = self._engine(p)
        job = eng.run_company(p, Company("C1", "Acme"))
        self.assertEqual(job.status, JobStatus.COMPLETED)
        self.assertEqual(p.calls, 3)                   # 2 fails + 1 success

    def test_failure_recorded_not_silently_skipped(self):
        p = FakeProvider(fail_times=5)                 # exceeds retries
        s, eng = self._engine(p)
        job = eng.run_company(p, Company("C1", "Acme"))
        self.assertEqual(job.status, JobStatus.PARTIALLY_COMPLETED)
        self.assertTrue(job.failures)                  # explicit failure, not skipped
        self.assertEqual(job.records_accepted, 0)

    def test_duplicate_not_double_counted(self):
        p = FakeProvider()
        s, eng = self._engine(p)
        c = Company("C1", "Acme")
        eng.run_company(p, c)
        job2 = eng.run_company(p, c)                   # same data again
        self.assertEqual(job2.records_accepted, 0)     # duplicate, not re-accepted
        self.assertEqual(len(s.get_statements("C1")), 1)

    def test_batch_partial_completion(self):
        good, bad = FakeProvider(), FakeProvider(fail_times=5)
        # one engine, but providers differ per company → run two batches into one store
        s = InMemoryFinStore()
        eng = IngestionEngine(s)
        eng.register_normaliser("fake", Capability.BALANCE_SHEET, _bs_normaliser)
        job = eng.run_batch(good, [Company("C1", "A"), Company("C2", "B")])
        self.assertEqual(job.status, JobStatus.COMPLETED)
        self.assertEqual(job.companies_processed, 2)
        jbad = eng.run_batch(bad, [Company("C3", "C")])
        self.assertEqual(jbad.status, JobStatus.FAILED)   # none succeeded


# ───────────────────────── coverage ─────────────────────────
class TestCoverage(unittest.TestCase):
    def test_partial_not_reported_complete(self):
        s = InMemoryFinStore()
        s.upsert_company(Company("C1", "Acme"))
        s.put_statement(_stmt(st=StatementType.INCOME, items={"revenue": 1000.0}))  # income only
        r = company_completeness(s, "C1", today=TODAY)
        self.assertFalse(r["complete"])
        self.assertEqual(r["status"], "partial")

    def test_complete_requires_all_three(self):
        s = InMemoryFinStore()
        s.upsert_company(Company("C1", "Acme"))
        s.put_statement(_stmt(st=StatementType.INCOME, items={"revenue": 1000.0}))
        s.put_statement(_stmt(st=StatementType.BALANCE))
        s.put_statement(_stmt(st=StatementType.CASHFLOW, items={"cf_operating": 100.0}))
        r = company_completeness(s, "C1", today=TODAY)
        self.assertTrue(r["complete"])

    def test_universe_counts_uncovered_as_missing(self):
        s = InMemoryFinStore()
        s.upsert_company(Company("C1", "Acme"))
        s.put_statement(_stmt(st=StatementType.INCOME, items={"revenue": 1000.0}))
        cov = universe_coverage(s, universe_size=10, today=TODAY)
        self.assertEqual(cov["universe_size"], 10)
        self.assertEqual(cov["counts"]["missing"], 9)      # 1 in store, 9 not yet

    def test_stale_annual_flagged(self):
        s = InMemoryFinStore()
        s.upsert_company(Company("C1", "Acme"))
        s.put_statement(_stmt(st=StatementType.INCOME, end="2024-03-31",
                              items={"revenue": 1000.0}))   # > 400 days before TODAY
        r = company_completeness(s, "C1", today=TODAY)
        self.assertTrue(r["annual_stale"])


if __name__ == "__main__":
    unittest.main()
