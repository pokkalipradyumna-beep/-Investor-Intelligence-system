"""Persistence boundary for financial data (brief §4).

`FinStore` is the interface the ingestion layer and coverage reports depend on —
never a concrete database. `InMemoryFinStore` is a complete, dependency-free
implementation used by the tests and for local development. `SupabaseRestFinStore`
is the production target (documented below); it is intentionally a thin, unwired
boundary in Phase 3 because no credentials or deployment are in scope.

Guarantees of any FinStore implementation:
  * Companies are de-duplicated on ISIN (then symbol) — different provider symbols
    never create a second company row.
  * Statements are keyed on (company, statement_type, period_end, period_type,
    basis, provider); the SAME period from MULTIPLE providers is allowed to
    coexist (brief: "support multiple providers for the same company and period").
  * A materially different value for an existing (company, period, basis) across a
    later retrieval is stored as a RESTATEMENT (restated_of set) — never an
    in-place overwrite.
  * Raw responses are preserved verbatim.
  * Ingestion jobs are recorded with their status and counts.
"""
import abc
from typing import Dict, List, Optional

from .model import (Company, CorporateAction, IngestionJob, ProviderIdentifier,
                    ProviderRatio, RawResponse, ShareholdingRecord,
                    StatementRecord)
from .validate import detect_restatement


class FinStore(abc.ABC):
    # companies / identity
    @abc.abstractmethod
    def upsert_company(self, company: Company) -> Company: ...
    @abc.abstractmethod
    def get_company(self, internal_id: str) -> Optional[Company]: ...
    @abc.abstractmethod
    def find_company(self, isin: Optional[str] = None,
                     nse_symbol: Optional[str] = None) -> Optional[Company]: ...
    @abc.abstractmethod
    def list_companies(self) -> List[Company]: ...
    @abc.abstractmethod
    def map_identifier(self, mapping: ProviderIdentifier) -> None: ...

    # raw + records
    @abc.abstractmethod
    def put_raw(self, raw: RawResponse) -> None: ...
    @abc.abstractmethod
    def list_raw(self, company_id: Optional[str] = None) -> List[RawResponse]: ...
    @abc.abstractmethod
    def put_statement(self, rec: StatementRecord) -> str:
        """Return 'inserted' | 'duplicate' | 'restated'."""
    @abc.abstractmethod
    def get_statements(self, company_id: str) -> List[StatementRecord]: ...
    @abc.abstractmethod
    def put_shareholding(self, rec: ShareholdingRecord) -> str: ...
    @abc.abstractmethod
    def put_corporate_action(self, rec: CorporateAction) -> None: ...
    @abc.abstractmethod
    def put_provider_ratio(self, rec: ProviderRatio) -> None: ...

    # jobs
    @abc.abstractmethod
    def record_job(self, job: IngestionJob) -> None: ...
    @abc.abstractmethod
    def list_jobs(self) -> List[IngestionJob]: ...


class InMemoryFinStore(FinStore):
    def __init__(self):
        self._companies: Dict[str, Company] = {}
        self._by_isin: Dict[str, str] = {}
        self._by_symbol: Dict[str, str] = {}
        self._identifiers: List[ProviderIdentifier] = []
        self._raw: List[RawResponse] = []
        self._statements: List[StatementRecord] = []
        self._shareholding: List[ShareholdingRecord] = []
        self._corp: List[CorporateAction] = []
        self._ratios: List[ProviderRatio] = []
        self._jobs: Dict[str, IngestionJob] = {}
        self._seq = 0

    # ── companies ──
    def upsert_company(self, company: Company) -> Company:
        existing = self.find_company(isin=company.isin, nse_symbol=company.nse_symbol)
        if existing:
            # merge new identifiers without creating a duplicate row
            if company.isin and not existing.isin:
                existing.isin = company.isin
                self._by_isin[company.isin] = existing.internal_id
            if company.nse_symbol and not existing.nse_symbol:
                existing.nse_symbol = company.nse_symbol
                self._by_symbol[company.nse_symbol] = existing.internal_id
            if company.bse_code and not existing.bse_code:
                existing.bse_code = company.bse_code
            return existing
        self._companies[company.internal_id] = company
        if company.isin:
            self._by_isin[company.isin] = company.internal_id
        if company.nse_symbol:
            self._by_symbol[company.nse_symbol] = company.internal_id
        return company

    def get_company(self, internal_id):
        return self._companies.get(internal_id)

    def find_company(self, isin=None, nse_symbol=None):
        if isin and isin in self._by_isin:
            return self._companies[self._by_isin[isin]]
        if nse_symbol and nse_symbol in self._by_symbol:
            return self._companies[self._by_symbol[nse_symbol]]
        return None

    def list_companies(self):
        return list(self._companies.values())

    def map_identifier(self, mapping):
        self._identifiers.append(mapping)

    # ── raw ──
    def put_raw(self, raw):
        self._raw.append(raw)

    def list_raw(self, company_id=None):
        if company_id is None:
            return list(self._raw)
        return [r for r in self._raw if r.company_ref == company_id]

    # ── statements ──
    def _next_id(self, prefix):
        self._seq += 1
        return "%s_%d" % (prefix, self._seq)

    def put_statement(self, rec):
        # same provider + same identity → duplicate; different numbers on a later
        # pull for the same identity (any provider) → restatement.
        same_identity = [
            s for s in self._statements
            if (s.company_id, s.statement_type, s.period.period_end,
                s.period.period_type, s.period.basis)
            == (rec.company_id, rec.statement_type, rec.period.period_end,
                rec.period.period_type, rec.period.basis)
        ]
        for s in same_identity:
            same_provider = (s.provenance and rec.provenance
                             and s.provenance.provider == rec.provenance.provider)
            if same_provider and not detect_restatement(s, rec):
                return "duplicate"
            if detect_restatement(s, rec):
                rec.restated_of = s.record_id
                rec.record_id = self._next_id("stmt")
                self._statements.append(rec)
                return "restated"
        rec.record_id = self._next_id("stmt")
        self._statements.append(rec)
        return "inserted"

    def get_statements(self, company_id):
        return [s for s in self._statements if s.company_id == company_id]

    def put_shareholding(self, rec):
        for s in self._shareholding:
            if (s.company_id, s.period_end) == (rec.company_id, rec.period_end) \
               and (s.provenance and rec.provenance
                    and s.provenance.provider == rec.provenance.provider):
                return "duplicate"
        self._shareholding.append(rec)
        return "inserted"

    def put_corporate_action(self, rec):
        self._corp.append(rec)

    def put_provider_ratio(self, rec):
        self._ratios.append(rec)

    # ── jobs ──
    def record_job(self, job):
        self._jobs[job.job_id] = job

    def list_jobs(self):
        return list(self._jobs.values())


# ────────────────────────────────────────────────────────────────────────────
# PRODUCTION TARGET (documentation only — unwired in Phase 3).
#
# class SupabaseRestFinStore(FinStore):
#   Talks to Supabase via its PostgREST endpoint using urllib (stdlib), with the
#   SERVICE-ROLE key read from the server environment (SUPABASE_URL +
#   SUPABASE_SERVICE_ROLE). It is used ONLY by trusted server-side processes
#   (the GitHub Actions ingestion job) — never the browser. The anon/authenticated
#   read path uses the public key + RLS (see the migration). Each method maps to a
#   table in supabase/migrations/0001_phase3_financial_data.sql with the same
#   dedupe/restatement semantics as InMemoryFinStore. It is intentionally not
#   implemented here because Phase 3 applies no migration and handles no credential.
# ────────────────────────────────────────────────────────────────────────────
