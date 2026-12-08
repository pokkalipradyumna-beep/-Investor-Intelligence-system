# Phase 2 — Real Fundamental Data Infrastructure

**Status: proposal for approval. No application code was changed to produce this.**
Prepared 2026-12-08. Every external claim below was verified against the provider's
own documentation or a live request on 2026-12-08; where a provider's own page did
not state something, it is marked **"not stated / unverified"** rather than assumed.

---

## Part A — Answers to the ten questions (with repository evidence)

### Q1. What exact financial data fields currently exist in `fundamentals.json`?

Evidence: `fundamentals.json` (repo root), programmatically enumerated.
`as_of: 2026-11-19`, **24 companies**, top-level keys `_note, as_of, source`.
Every company is a flat set of **point-in-time scalars** — there are no statements
and no time series. Field coverage across the 24:

| Field | Meaning | Present in |
|---|---|---|
| `name`, `type` | name, sector model | 24/24 |
| `roe`, `promoter`, `pe`, `pb` | ratios/holding | 24/24 |
| `roce`, `rev_cagr`, `profit_cagr`, `de`, `fcf_positive` | ratios | 21/24 |
| `ebitda_cr`, `net_debt_cr`, `shares_cr`, `fcf_cr` | ₹-crore line items (for valuation.py) | 7/24 |
| `nim`, `gnpa`, `nnpa`, `deposit_growth` | bank metrics | 3/24 |
| `flag` | governance note | 5/24 |

A second file, `data/manual/fundamentals_extra.json`, holds **12** reliable-intake rows
(`roe, pe, pb, promoter, pledge, type` + a `_source` block with `source_name`,
`source_url`, `period`, `retrieved_on`, `reliability`). Example source: *"BSE official —
Sep-2026 shareholding + BSE-computed TTM ratios."*

**There are no raw income-statement, balance-sheet or cash-flow line items, and no
historical periods, anywhere in the repository.**

### Q2. How many companies have complete historical financial statements?

**Zero.** A filesystem scan for any statement/history store
(`*histor*`, `*statement*`, `*balance*`, `*cashflow*`, `*annual*`, `*quarter*`,
`*income*`) returns nothing. The engine holds one curated snapshot per company
(24 primary + 12 intake = 36 of a 201 universe), each a single `as_of` date. No
multi-year, multi-statement data exists to audit.

### Q3. Does the app independently calculate ratios, or only validate pre-calculated ratios?

**It does not recompute the core quality ratios; it validates and threshold-tests
pre-calculated ones.** Precisely (code-verified):

- `intel/fundamentals.py` — reads `roe/roce/rev_cagr/profit_cagr/de/…` as given, runs
  a validation ladder and a pass/fail gate per metric. **No ratio is derived from
  statements** (there are none to derive from).
- `intel/fundamentals_fetch.py` (Yahoo) — does only **unit normalization**, not ratio
  derivation: D/E percent→ratio, rupees→₹crore. It **explicitly refuses** to pass
  Yahoo's trailing-1yr growth off as 3-year CAGR.
- `valuation.py` — **does compute**, from supplied inputs: intrinsic value via five
  models (P/E, DCF, Graham, ROE/residual, EV/EBITDA). This is valuation math on
  `eps/bvps/ebitda_cr/net_debt_cr/shares_cr`, **not** ratio-from-statement computation.

So the owner's read is correct: today's engine is a *rating system over curated
ratios*, with a separate valuation calculator. It cannot, today, compute ROE/ROCE/
margins/growth from primary statements — that capability is exactly what Phase 2 adds.

### Q4. Which existing APIs/providers are already wired in?

Two, both code-verified:
- **Upstox API V3** (`upstox.py`, 674 lines) — official, OAuth-token-gated. Provides
  **prices/candles/quotes/instruments only — no fundamentals.**
- **Yahoo Finance** (`intel/fundamentals_fetch.py` quoteSummary; `intel/datasource.py`
  chart) — unofficial, used for supplementary metrics and delayed prices, already
  labelled UNVERIFIED in the UI.

No provider currently supplies financial **statements**.

### Q5. Actual restrictions on Yahoo Finance, NSE and BSE

- **Yahoo Finance:** no official public API. Yahoo's general ToS forbid collecting data
  "by any automated means" without express permission; the Yahoo developer API terms bar
  selling/redistributing/deriving income without written permission. `yfinance` itself
  states it is for **personal use only**. → **Not licensable for a commercial product;
  acceptable only as clearly-labelled supplementary data, which is how it is used today.**
- **BSE:** `bseindia.com` corporate-results and XBRL pages returned **HTTP 403** to an
  automated fetch on 2026-12-08 — i.e. BSE actively blocks programmatic access. Results
  *are* published for humans (XBRL + PDF) but there is **no verified official public REST
  API**, and bulk/automated access is blocked. (Matches the repo's existing note.)
- **NSE:** `nseindia.com` corporate-filings endpoint **timed out twice** (no response).
  NSE's data is gated behind cookie/JS and licensed vendors; **no verified official public
  REST fundamentals API.** Real-time NSE data requires a licensed vendor (e.g. TrueData,
  Global Datafeeds, NSE Data & Analytics).

**Conclusion for Q5:** the "official-source, free, automated" route does not exist in a
compliant, reliable form. Primary filings are public, but the exchanges block bulk
automated collection, so a product must either parse filings it is legally allowed to
display, or buy from a vendor that has done so.

### Q6. Can we use the existing Supabase DB to store normalized financial statements?

**Yes.** `supabase/schema.sql` already defines a clean per-user RLS model (profiles,
holdings, watchlist, alerts, journal, reports, strategy_profiles, user_settings — all
keyed on `auth.uid()`). Phase 2 adds **shared, read-only reference tables** that are
*not* user-scoped and coexist with the existing model:

```
companies(symbol pk, name, isin, sector, exchange, …)
financial_statements(id, symbol fk, statement_type, period_type, period_end,
                     standalone_consolidated, currency, source, as_of,
                     retrieved_at, validation_status, line_items jsonb)
ratios(symbol fk, period_end, metric, value, unit, derived_from, source)
shareholding(symbol fk, period_end, promoter, fii, dii, mf, public, pledge, source)
disclosures(symbol fk, filed_at, category, title, url, source)
data_runs(id, started_at, finished_at, provider, companies_ok, companies_failed,
          status)   -- scan history / provenance
```

RLS: `select` granted to `anon`/`authenticated`; **`insert`/`update` only via the
service-role key**, which the GitHub Action holds and the browser never sees. This keeps
user data isolation intact while making reference data world-readable.

### Q7. Can GitHub Actions run scheduled collection and update Supabase?

**Yes — and it is already proven in this repo.** `.github/workflows/tis-pipeline.yml`
already runs on `schedule` (cron `30 12 * * 1-5` = 18:00 IST after NSE close, plus a
weekly Sunday run), with `concurrency` job-locking, `timeout-minutes: 120`, failure
handling that **preserves the last good data on failure**, and `workflow_dispatch` for
manual/targeted runs. Today it commits JSON back to the repo. Phase 2 reuses this exact
workflow but adds a step that **writes to Supabase via the service-role key** (stored as
a GitHub Actions secret, never in the repo) instead of (or alongside) committing JSON.
Everything the brief's PART 6 asks for — scheduling, concurrency control, retry, failure
recovery, scan history — maps onto this existing pattern.

### Q8. What additional infrastructure is genuinely required for reliable background scanning?

Modest, because most of it exists:
1. **A licensed data source** for statements (see Part B) — the only item that costs money.
2. **A Supabase service-role secret** in GitHub Actions (free).
3. **The new reference tables + RLS** from Q6 (one SQL migration).
4. **A fetch+normalize+upsert job** in `intel/` (new Python, stdlib + the provider's REST
   — no heavy deps), with per-provider rate-limiting, retry/back-off, and incremental
   "only fetch what's stale" logic keyed on `data_runs`/`as_of`.
5. **Read endpoints** in `backend.py` that read Supabase (or a nightly-exported JSON
   cache) instead of the flat file.
6. **Supabase "keep-warm"** so the Free project doesn't pause after 7 days idle (a cron
   ping, or move to Pro).

No new servers, queues, or worker hosts are required: GitHub Actions is the scheduler/
worker, Supabase is the store, Vercel serves. A dedicated job queue (Celery/Redis/etc.)
is **not** needed at 500 companies — a sequential/batched Action run covers it comfortably.

### Q9. Licensing / commercial-use restrictions of each proposed provider

This is the decisive constraint and is covered in full in Part B. In short, **verified**
on 2026-12-08:
- **Displaying exchange-derived data in a public product is a redistribution/display act
  that most providers restrict.** Buying API access ≠ the right to show the data publicly.
- **EODHD:** published plans are *personal use only*; commercial use needs a separate
  (unpriced, quote-based) licence, and EODHD "reports all commercial users of exchange
  data to the relevant exchanges."
- **DalalOS:** every plan is *internal use only* for exchange-derived data; **public
  display is allowed only on the Business+ plan, for filings data only, with the credit
  "Source: company filings, via DalalOS"**; it states it "holds no licence from NSE, BSE
  or any index provider."
- **IndianAPI.in:** its terms say the API "can be used for any purpose, commercial or
  non-commercial," **but it does not name its data source** → provenance/reliability and
  the legality of its own redistribution are unverifiable.
- **Fincrux:** commercial/redistribution terms **not stated** (only a citation request).

### Q10. Cost to support 500 Indian listed companies

**Infrastructure (verified pricing):**
| Component | Plan | Cost | Note |
|---|---|---|---|
| GitHub Actions | public repo | **₹0** | unlimited minutes on public repos; nightly job well within limits |
| Supabase | Free | **₹0** | 500 MB DB / 5 GB egress; **pauses after 7 days idle** |
| Supabase | Pro | **$25/mo (~₹2,100)** | 8 GB DB, no pausing, daily backups — recommended once live |
| Vercel | Hobby | **₹0** | status quo; already hosting the app |

**Data volume sanity check:** 500 companies × 5 yrs × (3 annual + 20 quarterly statements)
× ~40 line items + shareholding + disclosures ≈ **well under 200 MB** normalized — it fits
the Supabase **Free** tier on size; the reason to go **Pro ($25/mo)** is *no-pause* +
backups, not capacity.

**Data licence (the real cost, verified ranges):**
| Source | Monthly | Commercial/public-display status |
|---|---|---|
| DalalOS Business+ | **₹4,999/mo** | only tier that permits public display (filings data, with credit) |
| EODHD Fundamentals | $59.99/mo personal | **personal only — commercial = separate quote (unpriced)** |
| IndianAPI.in | INR, tier not read | claims "any purpose" but source unverified |
| Fincrux Pro | **₹1,000/mo** | redistribution terms not stated |

**Bottom line:** the *infrastructure* for 500 companies is ≈ **$0–25/month**. The *data
licence that legally lets you display fundamentals in a public product* is the real cost,
and only **DalalOS Business+ (~₹4,999/mo ≈ $60/mo)** is, on its own published terms, clearly
cleared for public display today — and even then for *filings data with attribution*, not
index/derived data. Budget realistically **≈ $60–85/month** all-in (DalalOS Business+ +
Supabase Pro) for a compliant, public, 500-company engine.

---

## Part B — Provider comparison (verified 2026-12-08)

Four providers with documented statement coverage for India, plus the official and broker
routes for completeness. **✓ = stated by the provider; ✗ = stated absent; "?" = not stated
/ unverified.** Nothing is marked ✓ unless the provider's own page or API said so.

| Dimension | **DalalOS** | **EODHD** | **IndianAPI.in** | **Fincrux** |
|---|---|---|---|---|
| Annual statements | ✓ (XBRL) | ✓ (generic; **India unconfirmed**) | ✓ (`balancesheet`,`cashflow`,`yoy_results`) | ✓ P&L/BS/CF |
| Quarterly results | ✓ | ✓ (date+filing_date) | ✓ (`quarter_results`) | ✓ |
| Balance sheets | ✓ | ✓ | ✓ | ✓ |
| Cash flow | ✓ | ✓ | ✓ | ✓ |
| Historical depth | annual to FY18-19 (~2,250 cos)/FY21-22 (~3,900) | non-US from 2000 (21-25y); minors 6y/20q | up to 10yr/max (not a stated policy) | **not stated** |
| Shareholding | ✓ promoter/FII/DII/MF/pledge/insider (BSE filings) | ? (US-centric: insiders US-only) | ✓ quarterly+yearly | ✓ |
| Corporate disclosures | ✓ BSE announcements + PDFs | ? | corporate actions + news | included per plan |
| API | ✓ REST + MCP + OpenAPI | ✓ REST | ✓ REST (GET) | ✓ REST + Python/Node SDK |
| Rate limits | 10–120 req/min; 50–400k credits/mo by tier | 1,000 req/min; **fundamentals = 10 calls/req**; 100k calls/day paid | 429 on over-limit; numeric limit **not stated**; 500 free credits | 5/day free; 10/min Plus; 60/min Pro |
| Pricing | Free; Plus ₹199; Pro ₹699; Business ₹2,499; **Business+ ₹4,999** | Fund. $59.99/mo ($49.99 annual); All-in $99.99 | INR tiers (page not read); 500 free credits | Free 5/day; Plus ₹200; Pro ₹1,000 |
| Commercial / display rights | **internal-use default; public display Business+ only, filings data, with credit; "no licence from NSE/BSE"** | **personal only; commercial = separate quote; reports commercial users to exchanges** | terms say "any purpose, commercial or non-commercial" (but source unnamed) | **not stated** |
| Reliability / provenance | **exchange XBRL + BSE filings; per-row source/as_of/stale flag; PDF facts in beta w/ citation** | established vendor; India depth **unconfirmed (India page 404s)** | **data source NOT named** (mentions livemint/RIC); "as is", no accuracy warranty | "public NSE/BSE disclosures"; no SLA stated |

**Official exchange route (BSE/NSE XBRL):** the authoritative, public-domain source, but
BSE returns **403** and NSE **times out** to automated access — not usable for reliable
bulk collection without a licensed vendor or a resilient, ToS-compliant filings parser.
**Broker APIs:** Dhan (verified) exposes **trading + market data only, no fundamentals**;
Upstox (already wired) is prices-only; Angel One SmartAPI could not be verified (JS-only
page). **None is a fundamentals source.**

### Reading of the evidence
- **DalalOS** is the strongest match for *this* product: real exchange-XBRL provenance,
  the exact datasets needed (statements + shareholding + disclosures + corporate actions),
  per-row `source/as_of/stale` that maps 1:1 onto the engine's honesty model, an OpenAPI
  spec, **and the only clearly-published public-display right (Business+)**. Caveats: EOD
  prices only (fine — Upstox already covers live prices), early-launch pricing may rise,
  PDF-extracted facts are beta.
- **EODHD** is a credible global vendor, but **its own site never names India/NSE/BSE and
  the India page 404s**, so India statement depth is *unverified* — and public display
  needs a separate commercial licence we cannot price without contacting them.
- **IndianAPI.in** is cheap and permissive on paper but **won't name its data source**,
  which fails the brief's reliability bar ("do not claim data is available until verified";
  "not another source chosen because it's free/permissive").
- **Fincrux** is inexpensive and filings-based but silent on history depth and on
  redistribution rights — unverified on two dimensions that matter.

---

## Part C — Proposed architecture (GitHub + Vercel + Supabase)

```
                 ┌─────────────────────── GitHub Actions (existing scheduler) ───────────────────────┐
                 │  tis-pipeline.yml  +  new job:  python -m intel.fetch_statements                    │
                 │  cron 18:00 IST weekdays · concurrency-locked · retry/back-off · incremental        │
                 │  reads DATA_PROVIDER_KEY + SUPABASE_SERVICE_ROLE (Actions secrets)                  │
                 └───────────────┬───────────────────────────────────────────────┬───────────────────┘
       licensed REST (DalalOS)   │ normalize → validate → upsert                  │ write data_runs (scan history)
                 ┌───────────────▼───────────────┐                               │
                 │  Supabase Postgres (existing)  │◄──────────────────────────────┘
                 │  NEW read-only ref tables:     │   service-role writes · anon/authenticated read
                 │  companies · financial_        │
                 │  statements · ratios ·         │        ┌──────────────── Vercel (existing) ───────────────┐
                 │  shareholding · disclosures ·  │◄───────│ backend.py reads Supabase (or nightly JSON cache) │
                 │  data_runs                     │  reads │ engine recomputes ROE/ROCE/margins/growth FROM    │
                 │  (existing per-user RLS intact)│        │ statements → the gate engine scores the result    │
                 └────────────────────────────────┘        └───────────────────────────────────────────────────┘
```

**Data flow & the key upgrade:** once *statements* live in Supabase, the engine stops
being a pass-through for curated ratios. A new `intel/ratios.py` computes ROE, ROCE,
margins, 3-yr CAGR, D/E, interest coverage and FCF **from the stored line items**, tags
each with its formula, source statement, period and unit, and preserves the existing
honesty rules (missing ≠ zero; out-of-range excluded; per-value provenance). The gate
engine then scores *computed* ratios — turning the "threshold-based rating system" into a
real research engine, exactly as the brief asks.

**Mapping to the brief's PARTs 5–7 (now feasible):**
- *Separate schedules* (prices vs statements vs shareholding vs disclosures) → separate
  Actions jobs / crons.
- *Incremental + caching* → fetch only where `as_of` is stale; `data_runs` records each run.
- *Refresh controls + freshness/status* → read `data_runs` + per-row `as_of`/`stale`
  (the Settings "Data preferences" panel already renders exactly this shape).
- *Preserve good data on failure* → Action already skips the write on failure; Supabase
  keeps the last good rows; UI shows a staleness warning.
- *Background scanning with progress/counts/recovery* (PART 6) → the Action is the
  background worker; `data_runs.companies_ok/failed` gives accurate counts; concurrency
  lock prevents duplicate jobs; retry/back-off handles provider failures.

**What this deliberately does NOT do:** no real-time per-click live fetch from the browser
(serverless FS is read-only; providers rate-limit) — refreshes are scheduled + on-demand
via an Action dispatch, which is the honest, reliable model.

### Recommended path (for approval — nothing purchased yet)
1. **Pilot, ₹0:** stand up the Supabase reference tables + the fetch/normalize/upsert
   Action against **DalalOS Free** (10 req/min, 50 credits/mo) on ~20 companies to prove
   the pipeline end-to-end and validate field mapping and computed ratios against known
   statements. *Internal/testing use only — no public display at Free tier.*
2. **Decide the licence:** if the pilot is clean, **DalalOS Business+ (~₹4,999/mo)** is the
   recommended production source — it is the only option whose *published* terms permit
   public display (filings data, with attribution) and whose provenance (exchange XBRL)
   meets the reliability bar. In parallel, request EODHD's commercial India quote as a
   second-source comparison before committing.
3. **Scale to 500:** nightly incremental Action; Supabase **Pro ($25/mo)** for no-pause +
   backups; `backend.py` reads Supabase; engine computes ratios from statements.
4. **Total run-rate at 500 companies: ≈ $60–85/month** (DalalOS Business+ + Supabase Pro),
   infra otherwise free.

### Open items to confirm before building
- **DalalOS Business+** written confirmation that our specific public-display use (a
  web research app showing per-company financials with the required credit) is permitted,
  and the exact attribution string.
- **EODHD** commercial India quote + confirmation that NSE/BSE statement depth matches the
  generic claims (their India page currently 404s).
- Whether to also parse **public exchange filings directly** for disclosures (public-domain
  announcements) as a $0 complement, within each exchange's ToS.

---

*Deliverable per the Phase 2 brief: technical comparison + architecture, no app changes,
no purchases, nothing claimed available without verification. Awaiting approval before any
implementation.*
