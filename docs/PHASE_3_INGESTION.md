# Phase 3 — Ingestion Framework

Module: `intel/finstore/ingest.py` (+ `providers/base.py`, `store.py`). Status: ✅ implemented
& tested (`tests/test_finstore.py :: TestIngestion`). Provider-independent: depends only on
the `FinancialDataProvider` interface and a `FinStore`.

## Flow (per capability, per company)
`provider.fetch_*` → **preserve raw** (`store.put_raw`) → **normalise** (registered
`Normaliser`) → **validate** (`validate_statement`) → **store** (dedupe / restatement). The
engine never silently skips: a company it cannot process is recorded in `job.failures` with a
reason.

## Job model (`IngestionJob`)
Status machine: `PENDING → RUNNING → COMPLETED | PARTIALLY_COMPLETED | FAILED`.
Tracks: `started_at`, `finished_at`, `companies_processed`, `records_received`,
`records_accepted`, `records_rejected`, `failures[]` (company + reason), `provider`.

- **single company** all-ok → `COMPLETED`; any failure → `PARTIALLY_COMPLETED`.
- **batch**: all ok → `COMPLETED`; some ok, some failed → `PARTIALLY_COMPLETED`; none ok →
  `FAILED` (tested).

## Behaviours (all tested)
- **Retry:** `max_retries` (default 2) on `ProviderError`, except `unsupported` (never retried).
  `test_retry_then_success`: 2 failures + 1 success → `COMPLETED`.
- **Duplicate prevention:** re-ingesting identical data → `records_accepted` unchanged, one row
  (`test_duplicate_not_double_counted`).
- **Partial batch:** `test_batch_partial_completion`.
- **No silent skip:** `test_failure_recorded_not_silently_skipped`.
- **Capability-aware:** a provider is asked only for the categories it declares in
  `capabilities()` — not assumed to supply everything.

## Refresh kinds (framework supports; schedulers to be wired)
`full | annual | quarterly | shareholding | corp_action | backfill | single | batch` — the
`kind` field + category selection already cover these; the per-kind cadence is a scheduling
concern (below). Incremental "only fetch what changed" is driven by comparing a company's
latest stored `period_end` against what a provider offers — the completeness model
(`coverage.py`) exposes `latest_annual_end` / `latest_quarterly_end` for this.

## Scheduling — execution method (brief §8)
Inspected: GitHub Actions, Vercel, Supabase already in use.
- ✅ **Use GitHub Actions** (the existing `.github/workflows/tis-pipeline.yml` pattern): a
  persistent, scheduled, concurrency-locked worker that already runs Python jobs and preserves
  last-good data on failure. A Phase-4 job would run `python -m intel.finstore.<runner>` and
  write via the service-role key.
- ⛔ **Not Vercel serverless functions** for ingestion: they are short-lived and the FS is
  read-only — unsuitable for long-running, stateful ingestion (brief's explicit caution).
- **No new paid service** is required for ingestion itself (GitHub Actions is free on this
  public repo). The only paid item is the eventual **data licence** (documented in Phase 2).

## Status / not done
- ✅ Framework, job tracking, retry, dedup, partial completion, capability gating.
- ◻ The scheduled **runner** (a thin script wiring a real provider + Supabase store into a
  GitHub Actions job) is **planned** — not built, because no provider is cleared/credentialed.
- 🟡 Incremental scheduling logic has the inputs (`coverage.py`) but no runner yet.
