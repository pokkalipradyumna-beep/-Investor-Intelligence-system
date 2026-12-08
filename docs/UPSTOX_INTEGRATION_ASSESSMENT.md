# Upstox Fundamentals — Integration Assessment

**Status: assessment for approval. No application code was changed, nothing was
deployed, no data was imported.** Prepared 2026-12-08. Every Upstox claim below was
verified against Upstox's own developer documentation on 2026-12-08; where a page did
not state something it is marked **"not documented"** rather than assumed. The brief's
rule — *"Verify actual API responses before implementing parsers"* — is why this stops
at an assessment + a test plan: I have the documented response shapes but **no live
responses yet**, because that requires a token the owner must generate (see §7).

> **This updates the Phase 2 proposal.** That document stated "Upstox is prices-only."
> That is now **wrong**: Upstox launched a **Company Fundamentals API on 2026-05-11**.
> The correction and what it means for provider choice are in §11.

---

## 1. Existing application — what's already there (inspected)

- **Upstox code:** `upstox.py` (674 lines) wires **only market-data** endpoints today —
  `/v3/market-quote/ltp`, `/quotes`, `/v3/historical-candle/…`, intraday, instruments.
  No fundamentals calls exist yet.
- **Token handling (already correct, per step 7):** the token is read **server-side** from
  env var `UPSTOX_ANALYTICS_TOKEN`; `_scrub()` redacts it from any error string; it is
  never placed in a URL, never in frontend JS, never in localStorage. **Git history scan
  found no committed token** (`git log --all -S eyJ` and `-S UPSTOX_ANALYTICS_TOKEN`
  returned no credential). Nothing to purge from the repo.
- **Fundamental engine:** `intel/fundamentals.py` — gate-counts curated ratios (validates,
  does not recompute). `valuation.py` — computes intrinsic value. Documented in
  `docs/FUNDAMENTAL_METHODOLOGY.md`.
- **Data store:** `fundamentals.json` (24 cos, scalar ratios) + `data/manual/…extra.json`
  (12 intake). **No statements, no history.**
- **Supabase:** `supabase/schema.sql` — per-user RLS tables. Phase 2 reference-table design
  (shared, service-role-write, anon-read) is ready to reuse.
- **CI:** `.github/workflows/tis-pipeline.yml` — scheduled, concurrency-locked, failure-
  preserving. Reusable as the ingestion scheduler.

**Integration fit:** clean. A new `intel/upstox_fundamentals.py` (provider adapter) feeds a
provider-independent ingestion layer → Supabase → the engine. The engine and UI do not need
to know the provider — satisfying the "silent provider" requirement (§9) by construction.

## 2. Upstox Fundamentals API — verified endpoints

Launched **2026-05-11**. Base path **`https://api.upstox.com/v2/fundamentals/{isin}/…`**,
every endpoint **keyed by ISIN** (resolve via the instruments file `upstox.py` already loads).
Monetary units **₹ crore** (`units_in: crore`).

| Endpoint | Params | Returns |
|---|---|---|
| `/profile` | ISIN | business description, `sector`, sector market cap (INR/USD) |
| `/income-statement` | `type`=consolidated\|standalone; `time_period`=yearly\|quarterly; `fs`=bool | revenue, operating profit, net profit (+ change %); `full_statement` line items when `fs=true` |
| `/balance-sheet` | `type`; `fs` | total_asset, total_liability by period; full line items when `fs=true` (**full statement always annual**) |
| `/cash-flow` | `type`; `fs` | operating / investing / financing (+ change %); full line items when `fs=true` |
| `/share-holdings` | ISIN | promoters, fii, other_dii, mutual_funds, retail_and_other (% by quarter) |
| `/key-ratios` | ISIN | P/E, P/B, ROA, ROE, ROCE, EV/EBITDA — each with `company_value` **and `sector_value`** |
| `/corporate-actions` | ISIN | dividends, bonus, splits, rights (name, date, amount, ratio) |

Also a `/competitors` endpoint (not reviewed).

**Supported-field verdict vs the brief's wish list:**
- Company profiles ✓ · Annual statements ✓ · Quarterly statements ✓ (income statement; BS/CF
  full statement is annual) · Balance sheet ✓ · P&L ✓ · Cash flow ✓ · Shareholding ✓ · Ratios
  ✓ · Corporate actions ✓ · Historical prices ✓ (already wired) · Live/delayed prices ✓.
- **Standalone AND consolidated:** ✓ for income statement, balance sheet, cash flow. Profile,
  shareholding, key ratios, corporate actions have **no** standalone/consolidated parameter.

**Historical coverage — the key limitation:** **not documented.** No page states how many
years or quarters are returned. Sample responses show only **~4 annual periods (Mar-2022 →
Mar-2025) and ~4 quarters**. If that is the real depth, it is **enough for a 3-year CAGR but
thin for a reliable 5-year CAGR**, and it must be confirmed against live responses in the
test (§10) before the engine relies on it.

## 3. Provider-independent data architecture (proposed)

```
Upstox Fundamentals API (adapter: intel/upstox_fundamentals.py)
        │  raw JSON per ISIN, per endpoint
        ▼
Ingestion (intel/ingest.py)  ── normalize units/periods, tag provenance
        ▼
Validation (reuse intel/fundamentals.py honesty rules + new period/duplicate/restatement checks)
        ▼
Supabase (shared reference tables; service-role write, anon read)
        ▼
Calculation engine (NEW intel/ratios.py) ── computes ratios FROM statements
        ▼
Gate engine (intel/fundamentals.py, unchanged logic) → TradeResearch UI (provider never named)
```

The adapter is the **only** Upstox-aware module. Swapping or adding a provider (DalalOS,
EODHD) means writing another adapter to the same normalized shape — the engine never changes.
This is exactly the brief's §3 requirement.

## 4. Fundamental calculation (compute from statements; cross-check Upstox ratios)

Once `full_statement` line items are stored, `intel/ratios.py` computes each metric and tags
it with formula + source fields. **Upstox's `/key-ratios` values are stored separately as an
independent cross-check, never as the source of truth** (§4 of brief).

| Metric | Formula | Source line items (statement) |
|---|---|---|
| Revenue growth / CAGR | `(revₜ/revₜ₋ₙ)^(1/n) − 1` | revenue (income stmt) |
| Profit growth / CAGR | same on net profit | net_profit (income stmt) |
| EPS growth | on `net_profit / shares` | net_profit, shares outstanding |
| Operating margin | `operating_profit / revenue` | income stmt |
| Net margin | `net_profit / revenue` | income stmt |
| ROE | `net_profit / avg shareholders' equity` | income stmt + balance sheet |
| ROCE | `EBIT / (total_assets − current_liabilities)` | income stmt + balance sheet |
| Debt / Equity | `total_debt / shareholders' equity` | balance sheet |
| Interest coverage | `EBIT / interest expense` | income stmt |
| Operating cash flow | direct | cash flow stmt |
| Free cash flow | `OCF − capex` | cash flow stmt |
| Valuation (P/E, P/B, EV/EBITDA) | existing `valuation.py` on computed inputs | + cross-check vs `/key-ratios` |

Each computed value carries the **cross-check delta** vs Upstox's reported ratio; a large
divergence flags the row for review rather than silently trusting either number. Formulas go
into `docs/FUNDAMENTAL_METHODOLOGY.md` alongside the existing audit.

## 5. Data validation & provenance (per imported figure)

Store, for every value: company id (ISIN+symbol), metric, value, **currency+unit (₹ crore)**,
reporting period (period_end + yearly/quarterly), statement type, **standalone/consolidated**,
source id (`upstox-fundamentals`, internal only), retrieval timestamp, validation status.
Checks: reject incomplete/invalid imports; detect inconsistent periods, duplicates, and
**restatements** (same period_end, different values → keep both, flag); **never invent or
zero-fill missing**; **preserve previously validated data if a fetch fails** (the CI already
does this). This reuses the engine's existing honesty guarantees.

## 6. Automatic updates

Reuse `tis-pipeline.yml`: a scheduled job runs `intel/ingest.py`, which **only re-fetches a
company whose latest `period_end` is older than the newest available** (incremental; no
needless recompute), validates, upserts the new period, recalculates only affected metrics,
and records the run in `data_runs`. Separate cadences: prices (already daily) vs statements
(quarterly results season) vs shareholding (quarterly) vs corporate actions (event-driven).

## 7. Security (verified + required owner actions)

Already compliant in code (§1). Required before any live call:
- **Owner generates a NEW Analytics Token** in the Upstox Developer Apps → Analytics tab
  (free, 1-year, read-only, one per account). **Revoke any previously exposed token first.**
- Store it as a **Vercel environment variable** `UPSTOX_ANALYTICS_TOKEN` (server-side) and as
  a **GitHub Actions secret** for the ingestion job. Never in the repo, frontend, or logs.
- The access token obtained via login expires **daily at 03:30 IST** → unsuitable for
  automation; the **Analytics Token (1-year)** is the correct credential and is what the code
  already expects.

## 8. Commercial / licensing — THE GATING ISSUE (verified, step 8)

Upstox's **API Usage Policy** (verified 2026-12-08):
- **"You do not need a separate NSE/BSE exchange market-data licence for private use."**
- **Showing market data to other users of your website/app/platform: ❌ "Not allowed,
  whether the platform is free or paid."**
- **Redistributing raw market data: ❌ "Not allowed under any arrangement."**
- **Serving your own end users without order execution: ❌** → "Connect with an
  exchange-authorised data vendor."
- **"Educational and paper-trading platforms cannot show Upstox market data to their users."**
- **Business API** (the fintech/serve-end-users path) is **paused**: "Upstox has paused new
  Business API onboarding while regulators clarify the rules."
- **Fundamentals data is NOT explicitly addressed by this policy** — "The page does not say
  whether Fundamentals data falls under them."

**Reading (per the brief's own rule):** TradeResearch is **multi-user**. The policy clearly
forbids showing Upstox **market data** (prices) to users — which means the app's *current*
use of Upstox live prices in a multi-user product is **already on shaky ground** and should
be treated as delayed/attributed or sourced from a licensed vendor. For **fundamentals**,
permission is **unclear/undocumented**. The brief says: *"If permissions are insufficient or
unclear, keep the integration in testing mode and report the limitation."* → **Recommendation:
build and validate the integration in TESTING MODE only; do NOT display Upstox-sourced
fundamentals to end users in production until Upstox gives written confirmation that
multi-user display of its Fundamentals data is permitted.**

## 9. Silent-provider UI (already satisfied by design)

The adapter tags rows `source: "upstox-fundamentals"` **in the audit layer only**. The UI
already renders generic "data freshness / completeness / source date" without naming a
provider (Yahoo is handled the same way today). No Upstox branding, logo, name, settings,
navigation or notification is added. No change to approved TradeResearch branding.

## 10. Five-company test plan (pending a token — not yet run)

Companies & ISINs (resolve/confirm via the instruments file):
RELIANCE `INE002A01018` (verified from Upstox's own doc example) · HDFC Bank · TCS ·
Sun Pharma · Larsen & Toubro — spanning conglomerate, **bank** (different statement
structure), IT, pharma, infra.

For each: pull all 7 endpoints (both `type`s, `fs=true`); confirm **actual historical depth**;
map every `full_statement` field; recompute the §4 ratios and compare to `/key-ratios` and to
an independently accessible source statement (screener.in / the company filing); and test
**missing fields, API failure, 429 rate-limit, expired token, and inconsistent periods**.
Deliverable: a field-by-field "supported vs unavailable" table with evidence. **No parser is
written for production until these live responses are seen** (brief §2).

## 11. Cost, and the corrected provider picture

- **Upstox Fundamentals cost: ₹0** (Analytics Token is free; no documented paid-plan
  requirement for Fundamentals). Rate limits (50/s, 500/min, 2,000/30-min) vastly exceed the
  ~3,500 calls a full 500-company refresh needs. Infra unchanged (Supabase Free/Pro, GitHub
  Actions free). **So the only cost is engineering time.**
- **Correction to Phase 2:** Upstox *does* provide fundamentals, **free**, with excellent
  auth — technically the **best-value source found**. **But** the licensing gate (§8) is the
  catch: Upstox forbids showing its *market data* to users and is *silent* on fundamentals,
  whereas **DalalOS Business+** is the only provider that *publishes* a public-display right.
  So the honest ranking is:
  - **If** Upstox confirms in writing that multi-user fundamentals display is allowed → Upstox
    becomes the primary fundamentals source (free, rich, well-authed), DalalOS/EODHD as backup.
  - **Until** then → use Upstox fundamentals in **testing/validation mode only** (to build and
    prove the engine), and keep a licensed, display-cleared source (DalalOS Business+) as the
    production display path. Compute ratios ourselves from whichever source is cleared.

## 12. Decision needed before implementation

Two gates, both owner actions, block the 5-company live test and any build-out:
1. **Token:** generate a fresh Upstox **Analytics Token** (after revoking any old one) and set
   it in the server environment, so the live test can run.
2. **Licensing:** get Upstox's **written** position on whether a multi-user research platform
   may display its **Fundamentals** data. If yes → proceed to production rollout. If no/unclear
   → integration stays in testing mode; production display uses a display-cleared vendor.

On a token, the next step is the §10 five-company test (testing mode) — **no production
deploy, no user-facing data, until §8 licensing is cleared.**

---

*Deliverable per step 12: integration assessment first. No app code changed, nothing
deployed, no data imported, no credential handled. Awaiting approval + the two gates above.*
