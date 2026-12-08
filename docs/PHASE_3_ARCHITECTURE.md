# Phase 3 — Financial Data Infrastructure: Architecture

**Legend:** ✅ Implemented & tested · 🟡 Partially implemented · ◻ Planned · ⛔ Blocked by
external dependency. This document describes the **actual** code in `intel/finstore/`,
not aspirations.

## Before → After

**Before Phase 3:** the fundamental engine (`intel/fundamentals.py`) read curated **scalar
ratios** from `fundamentals.json` (24 companies) + `data/manual/…extra.json` (12) and
gate-scored them. There were no statements, no history, no provider abstraction, and the
price path imported `upstox`/Yahoo directly in `engine.py`.

**After Phase 3:** a provider-independent financial-data layer exists alongside (not replacing)
the current engine:

```
DATA PROVIDERS            (external; none wired in this phase)
   ↓   FinancialDataProvider interface  ✅  intel/finstore/providers/base.py
PROVIDER ADAPTERS         ◻ planned per provider (Upstox mapping documented, not built)
   ↓
DATA INGESTION LAYER      ✅  intel/finstore/ingest.py  (jobs, retry, dedup, partial)
   ↓
RAW DATA STORAGE          ✅  RawResponse + FinStore.put_raw  (preserved verbatim)
   ↓
DATA VALIDATION           ✅  intel/finstore/validate.py (checks + classification)
   ↓
NORMALISATION             ✅  intel/finstore/normalize.py (units/periods/provenance)
   ↓
FINANCIAL DATA STORAGE    ✅ in-memory  /  🟡 Supabase schema authored (not applied)
   ↓
FUNDAMENTAL CALC ENGINE   ⛔ unchanged this phase (brief §10) — will read validated records
   ↓
COMPANY RESEARCH/SCREENER/DASHBOARD   ⛔ unchanged this phase (brief §15 — no frontend change)
```

## Provider independence (the mandatory requirement)

- Nothing in `intel/finstore/` imports a concrete provider or the scoring engine; the
  dependency points **one way only**. A provider implements `FinancialDataProvider` and
  registers a `Normaliser`; adding/replacing one touches **neither** the database schema,
  the calculations, the sector models, the Company Research UI, nor the screener.
- The Upstox adapter is **documented** in `providers/base.py` (how it *would* map ISIN-keyed
  endpoints) but **not built** — per the Phase-3 boundary (no ingestion, no credentials).

## What exists, by stage

| Stage | Status | Where |
|---|---|---|
| 1 Repo/architecture audit | ✅ | this doc + the Phase-2/Upstox docs |
| 2 Data model | ✅ | `model.py` (dataclasses + enums) |
| 3 Database | 🟡 authored, **not applied** | `supabase/migrations/0001_phase3_financial_data.sql` |
| 4 Ingestion framework | ✅ | `ingest.py` + `providers/base.py` + `store.py` |
| 5 Raw + normalisation | ✅ | `RawResponse`, `normalize.py` |
| 6 Validation framework | ✅ | `validate.py` |
| 7 Tests + docs | ✅ | `tests/test_finstore.py` (29), these 5 docs |
| Coverage/freshness model | ✅ | `coverage.py` |

## Reused vs added (no duplication)

- **Reused patterns:** `intel/store.py`'s storage-interface idea; `intel/validate.py`'s
  "flag, never invent" philosophy; the existing sector models in `intel/fundamentals.py`
  (the new layer does **not** redefine them).
- **Added:** the canonical statement/period/provenance model, the provider interface, the
  ingestion engine, statement-level validation + data-quality classification, and the
  Supabase reference schema. `intel/validate.py` (price-series) and the new
  `finstore/validate.py` (statements) are different concerns — not duplicates.

## What this phase deliberately did NOT touch (brief §§9,10,15)

No Upstox ingestion, no parsers, no credentials, no change to Upstox price routing, no change
to the scoring engine/thresholds/sector methodology, no frontend change, no curated-data
replacement, no deployment, no applied migration. Existing suite stays green (167 tests).

## External dependencies / blockers

- ⛔ Any real data requires a licensed provider + (for Upstox) written display clearance —
  see `docs/UPSTOX_NEXT_STEPS.md` and `docs/PHASE2_DATA_INFRASTRUCTURE.md`.
- 🟡 The Supabase schema is authored but **must be reviewed and run by the owner**; it is not
  auto-applied and no credential was handled here.
