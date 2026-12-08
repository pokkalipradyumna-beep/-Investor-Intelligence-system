"""Provider-independent ingestion framework (brief §8).

Orchestrates: provider.fetch_* → preserve raw → normalise → validate → store,
with trackable job status, per-company failure capture, retry, duplicate
prevention and partial-batch completion. It depends only on the FinancialDataProvider
interface and a FinStore — never on a concrete provider or database.

Provider-specific parsing stays OUT of this core: a `Normaliser` is a callable
(RawResponse) -> list[record] registered per (provider, capability). This is how a
new provider is added without touching the ingestion engine, the DB or the engine.

The engine NEVER silently skips a company: a company it cannot process is recorded
in the job's `failures` with a reason, and the job ends PARTIALLY_COMPLETED.
"""
import uuid
from typing import Callable, Dict, List, Optional

from .model import (Company, IngestionJob, JobStatus, RawResponse,
                    ShareholdingRecord, StatementRecord, now_iso)
from .providers.base import (Capability, FinancialDataProvider, ProviderError)
from .store import FinStore
from .validate import Tolerances, validate_statement

Normaliser = Callable[[RawResponse], List[object]]

# which fetch method backs each capability
_FETCH = {
    Capability.PROFILE: lambda p, ref: p.fetch_profile(ref),
    Capability.INCOME_STATEMENT: lambda p, ref: p.fetch_income_statement(ref, "yearly", "consolidated"),
    Capability.BALANCE_SHEET: lambda p, ref: p.fetch_balance_sheet(ref, "consolidated"),
    Capability.CASH_FLOW: lambda p, ref: p.fetch_cash_flow(ref, "consolidated"),
    Capability.SHAREHOLDING: lambda p, ref: p.fetch_shareholding(ref),
    Capability.CORPORATE_ACTIONS: lambda p, ref: p.fetch_corporate_actions(ref),
    Capability.PROVIDER_RATIOS: lambda p, ref: p.fetch_provider_ratios(ref),
}


class IngestionEngine:
    def __init__(self, store: FinStore, tolerances: Optional[Tolerances] = None,
                 max_retries: int = 2):
        self.store = store
        self.tol = tolerances or Tolerances()
        self.max_retries = max_retries
        self._normalisers: Dict[str, Normaliser] = {}

    def register_normaliser(self, provider: str, cap: Capability, fn: Normaliser) -> None:
        self._normalisers[self._key(provider, cap)] = fn

    @staticmethod
    def _key(provider: str, cap: Capability) -> str:
        return "%s::%s" % (provider, cap.value)

    # ── one capability for one company ──
    def _ingest_capability(self, provider: FinancialDataProvider, company_ref: str,
                           cap: Capability, job: IngestionJob,
                           provider_tier: Optional[str]) -> None:
        raw = self._fetch_with_retry(provider, company_ref, cap)   # may raise
        self.store.put_raw(raw)                                     # preserve raw first
        norm = self._normalisers.get(self._key(provider.name, cap))
        if norm is None:
            # no parser registered → explicit, not a silent skip
            job.note_failure(company_ref, "no normaliser for %s/%s" % (provider.name, cap.value))
            return
        records = norm(raw) or []
        for rec in records:
            job.records_received += 1
            self._store_record(rec, job, provider_tier)

    def _store_record(self, rec, job: IngestionJob, provider_tier: Optional[str]) -> None:
        if isinstance(rec, StatementRecord):
            vr = validate_statement(rec, self.tol, provider_tier=provider_tier)
            rec.quality = vr.quality
            rec.validation_status = ("REJECTED" if not vr.ok else vr.quality.value)
            if not vr.ok:
                job.records_rejected += 1
                job.note_failure(rec.company_id,
                                 "rejected %s %s: %s" % (rec.statement_type.value,
                                 rec.period.period_end,
                                 "; ".join(i.message for i in vr.issues if i.severity == "error")))
                return
            outcome = self.store.put_statement(rec)
            if outcome in ("inserted", "restated"):
                job.records_accepted += 1
            # 'duplicate' is neither accepted-again nor a failure
        elif isinstance(rec, ShareholdingRecord):
            outcome = self.store.put_shareholding(rec)
            if outcome == "inserted":
                job.records_accepted += 1
        else:
            # corporate actions / provider ratios: stored as-is, counted accepted
            try:
                self.store.put_corporate_action(rec)  # type: ignore[arg-type]
            except Exception:  # noqa: BLE001
                try:
                    self.store.put_provider_ratio(rec)  # type: ignore[arg-type]
                except Exception:  # noqa: BLE001
                    job.note_failure("?", "unknown record type %s" % type(rec).__name__)
                    return
            job.records_accepted += 1

    def _fetch_with_retry(self, provider, company_ref, cap) -> RawResponse:
        last = None
        for attempt in range(self.max_retries + 1):
            try:
                return _FETCH[cap](provider, company_ref)
            except ProviderError as e:
                last = e
                if e.code == "unsupported":
                    raise                       # do not retry an unsupported category
        raise last if last else ProviderError("unknown", "fetch failed")

    # ── public: one company, many categories ──
    def run_company(self, provider: FinancialDataProvider, company: Company,
                    categories: Optional[List[Capability]] = None,
                    job: Optional[IngestionJob] = None,
                    provider_tier: Optional[str] = None) -> IngestionJob:
        owns_job = job is None
        if owns_job:
            job = IngestionJob(job_id=str(uuid.uuid4()), kind="single",
                               status=JobStatus.RUNNING, started_at=now_iso(),
                               provider=provider.name)
        cats = [c for c in (categories or provider.capabilities())
                if provider.supports(c)]
        self.store.upsert_company(company)
        ref = company.isin or company.nse_symbol or company.internal_id
        processed_ok = True
        for cap in cats:
            try:
                self._ingest_capability(provider, ref, cap, job, provider_tier)
            except ProviderError as e:
                processed_ok = False
                job.note_failure(ref, "%s %s: %s" % (cap.value, e.code, e.message))
            except Exception as e:  # noqa: BLE001
                processed_ok = False
                job.note_failure(ref, "%s unexpected: %s" % (cap.value, e))
        job.companies_processed += 1
        if owns_job:
            job.status = (JobStatus.COMPLETED if processed_ok and not job.failures
                          else JobStatus.PARTIALLY_COMPLETED)
            job.finished_at = now_iso()
            self.store.record_job(job)
        return job

    # ── public: batch ──
    def run_batch(self, provider: FinancialDataProvider, companies: List[Company],
                  categories: Optional[List[Capability]] = None, kind: str = "batch",
                  provider_tier: Optional[str] = None) -> IngestionJob:
        job = IngestionJob(job_id=str(uuid.uuid4()), kind=kind,
                           status=JobStatus.RUNNING, started_at=now_iso(),
                           provider=provider.name)
        any_ok = False
        for company in companies:
            before = len(job.failures)
            self.run_company(provider, company, categories, job=job,
                             provider_tier=provider_tier)
            if len(job.failures) == before:
                any_ok = True
        if not any_ok and job.failures:
            job.status = JobStatus.FAILED
        elif job.failures:
            job.status = JobStatus.PARTIALLY_COMPLETED
        else:
            job.status = JobStatus.COMPLETED
        job.finished_at = now_iso()
        self.store.record_job(job)
        return job
