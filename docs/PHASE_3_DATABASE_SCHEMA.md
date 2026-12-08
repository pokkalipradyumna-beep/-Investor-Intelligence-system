# Phase 3 — Database Schema

**Status: authored, NOT applied.** File: `supabase/migrations/0001_phase3_financial_data.sql`.
It is idempotent and additive — it does not touch the existing per-user tables in
`supabase/schema.sql`. The owner reviews and runs it in the Supabase SQL editor; no
credential was handled and nothing was applied in this phase.

## Tables (reference data — shared, read-only to users)

| # | Table | Purpose / key points |
|---|---|---|
| 1 | `fin_companies` | one row per company; `internal_id` PK; **`isin` UNIQUE** (dedupe key); nse_symbol/bse_code; sector/industry; active flag |
| 2 | `fin_providers` | provider registry + reliability tier |
| 3 | `fin_identifier_map` | per-provider symbol/ISIN → `internal_id` (different symbols never create a duplicate company) |
| 4 | `fin_ingestion_jobs` | job status + counts + failures (jsonb) |
| 5 | `fin_raw_responses` | **verbatim** provider payloads (jsonb) + retrieval metadata (service-role-only) |
| 6 | `fin_periods` | reporting period; UNIQUE (period_end, period_type, basis) |
| 7 | `fin_statements` | one statement per (company, type, period, **provider**); `restated_of` self-FK; the 5 distinct dates as columns |
| 8 | `fin_line_items` | normalised `value` (crore, NULL = missing) **and** preserved `reported_label`/`reported_value` |
| 9 | `fin_shareholding` | promoter/FII/DII/public/govt/pledge by period + provider |
| 10 | `fin_corporate_actions` | dividends/splits/bonus/rights/buyback/merger |
| 11 | `fin_provider_ratios` | provider-computed ratios — **cross-check only**, kept apart from our computed ratios |
| 12 | `fin_validation_results` | validation ok/quality/issues/evidence per record |

## The five distinct dates (never interchangeable)

On `fin_statements` as separate columns, matching `model.Provenance`:
`fin_periods.period_end` = **financial reporting date** · `filing_date` = **publication** ·
`retrieval_date` = **provider retrieval** · `ingestion_date` = **internal ingestion** ·
`validation_date` = **last validation**.

## Keys, duplicates, restatements, multi-provider

- **Dedupe company:** `isin` UNIQUE; the in-memory store also falls back to `nse_symbol`.
- **Multi-provider same period:** `fin_statements` uniqueness includes `provider`, so the same
  (company, period) from two providers coexists.
- **Restatements:** a materially different value for an existing (company, period, basis) is a
  **new row** with `restated_of` set — never an in-place overwrite. Uniqueness is enforced by a
  **unique expression index** (`fin_statements_identity_uidx`) over
  `coalesce(restated_of::text,'')` so an original and its restatement can both persist. (An
  expression cannot live in a table `UNIQUE`/`PRIMARY KEY` constraint in Postgres — it must be an
  index; corrected 2026-12-08.)
- **Units & currency:** stored on `fin_statements` (`unit`,`currency`) and per line item.
- **Annual vs quarterly / standalone vs consolidated:** first-class on `fin_periods`.

## RLS summary (see PHASE_3_SECURITY.md)

Every `fin_*` table has RLS enabled. `authenticated` gets **select only**; no
insert/update/delete policy is granted to users, so they cannot modify financial records. The
**service role** (ingestion job) bypasses RLS to write. `fin_raw_responses` has **no read
policy** (service-role only) because raw payloads may be licence-restricted.

## Status

🟡 **Partially implemented:** the schema + RLS are written and internally consistent with the
Python model, and the model's semantics (dedupe/restatement/multi-provider/period handling)
are **tested** via `InMemoryFinStore`. The SQL itself is **not applied** and therefore not yet
exercised against live Postgres — that happens when the owner runs it.
