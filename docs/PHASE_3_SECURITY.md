# Phase 3 — Security Model

Covers the financial-data layer only; the existing per-user auth/RLS in
`supabase/schema.sql` is **unchanged** (brief §15 — no weakening, no unnecessary auth change).

## Access model (brief §4)
| Role | Reference financial data (`fin_*`) | Per-user data (existing) |
|---|---|---|
| anon (public) | no policy granted (no read) | no access |
| authenticated | **SELECT only** (read-only) | own rows only (existing RLS) |
| service role | full write (bypasses RLS) | n/a |

- **Only trusted server-side processes write canonical data.** Writes come from the ingestion
  job using the **service-role key**, held as a GitHub Actions secret / server env var —
  **never** in frontend JS and never returned in an API response.
- **Users cannot modify verified financial records:** no insert/update/delete policy is granted
  to `authenticated` on any `fin_*` table.
- **Raw responses** (`fin_raw_responses`) have **no read policy** at all (service-role only),
  because raw provider payloads may be licence-restricted.
- **Private account info stays isolated:** the existing per-user tables and their owner-only
  policies are untouched; the new tables are a separate, shared, read-only namespace.

## Credential handling (reaffirmed)
- No secret is in the repo (verified: `git log --all -S` found no committed token).
- Service-role and any provider token live in server env / Actions secrets only.
- Existing `upstox.py` already reads its token server-side and scrubs it from errors.

## What is tested vs not — honest status
- ✅ **Model-level isolation semantics** are tested in-memory: users-vs-reference separation is
  structural (different tables), and the write path is gated to the service role by design.
- ⛔ **True Postgres RLS cannot be exercised by the Python unit tests** (no live Supabase, no
  credential in this phase). RLS correctness must be verified **after** the owner applies
  `0001_phase3_financial_data.sql`, by: (1) confirming an `authenticated` JWT can `select` but
  not `insert/update/delete` on `fin_*`; (2) confirming `anon` cannot read `fin_raw_responses`;
  (3) confirming the existing per-user policies still isolate holdings/watchlist. This is listed
  as a **required post-apply test**, not claimed as done.

## Explicitly not done (boundaries respected)
No auth change, no RLS weakening, no service-role key in frontend, no secret committed, no
migration applied, no deployment.
