# Phase 3 — Data Validation

Module: `intel/finstore/validate.py`. Status: ✅ implemented & tested
(`tests/test_finstore.py :: TestValidation`, + store/ingestion tests). Philosophy
(inherited from `intel/validate.py` and `docs/FUNDAMENTAL_METHODOLOGY.md`): **flag, never
invent; a missing value is `None`, never zero; nothing is trusted just because an API
returned it; classifications are never silently upgraded.**

## Basic checks (`basic_checks`)
- Missing values → counted, not failed (unless the whole statement is empty).
- Non-numeric / wrong-type line item → **error** (hard reject).
- `period_end` not an ISO date → **error** (normalisation also raises on parse).
- Missing currency → **error**. Empty statement (no items present) → **error**.
- Duplicate reporting periods → handled at the store layer (dedupe key), not invented here.

## Financial-consistency checks (`consistency_checks`) — tolerance-based
Run only when the needed items are present (a legitimately absent line item is never a
failure). Tolerances are **configurable** via `Tolerances`, not magic numbers:

| Check | Rule | Default tolerance | Severity |
|---|---|---|---|
| Balance-sheet identity | `|assets − (liab+equity)| / assets` | 1 % | warn |
| Cash-flow reconciliation | `(op+inv+fin)` vs `(closing−opening)` | 1 % | warn |
| Revenue sanity | revenue < 0 | — | warn |
| EPS cross-check | reported EPS vs `net_profit/shares` | 5 % | warn |

A **warn** does not reject the record; it lowers its classification and is retained as
evidence. Only hard **errors** reject.

## Data-quality classification (`classify`) — brief §6
Transparent, evidence-backed, never silently upgraded:

| Class | When |
|---|---|
| `REJECTED` | any hard error |
| `VERIFIED_FILING` | **only** with explicit `filing_reconciled=True` **and** zero warnings |
| `RELIABLE` | enough items present, no warnings, reliable/official provider tier (or no tier) |
| `SUPPLEMENTARY` | warnings present, or a supplementary provider tier |
| `UNVERIFIED` | accepted but too few items / no evidence yet |

**A provider's own confidence label cannot by itself produce `VERIFIED_FILING`** — that
requires our own reconciliation evidence (tested:
`test_provider_tier_cannot_force_verified_filing`).

## Restatement detection (`detect_restatement`)
Same (company, statement, period_end, period_type, basis) with a shared line item differing
beyond tolerance → treated as a restatement by the store (new row, `restated_of` set), never
an overwrite (tested: `test_restatement_kept_not_overwritten`).

## What is NOT yet done (honest status)
- Only the listed checks exist. **Validation is not "complete"** — e.g. inter-statement
  cross-checks (net profit ↔ retained-earnings movement), period-over-period growth sanity
  bands, and sector-specific reconciliations (bank provisioning, NBFC stage-3) are **planned**,
  not implemented. This is stated so no one reads "basic + a few consistency checks" as "full".
- Reconciliation against the original filing (`filing_reconciled`) needs a filings source and
  is **blocked** on provider/licensing (see Phase 2 / Upstox docs).
