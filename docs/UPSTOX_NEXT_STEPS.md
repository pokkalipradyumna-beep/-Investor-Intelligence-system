# Upstox — Next Steps (preparatory, no implementation)

**Status: preparation only. No code was changed, no migration run, no deployment made,
no credential handled.** Prepared 2026-12-08. Companion to
`docs/UPSTOX_INTEGRATION_ASSESSMENT.md` and `docs/PHASE2_DATA_INFRASTRUCTURE.md`.
Code facts are from a direct audit of the current tree; Upstox-policy facts are quoted
from Upstox's own documentation verified 2026-12-08. Legal statements are limited to what
the policy text supports — anything beyond that is marked as needing Upstox confirmation.

---

## 1. Current architecture

- **Frontend:** vanilla-JS SPA in `public/` (served static by `backend.py` and by Vercel),
  `showPage()` dispatcher; Supabase Auth + per-user RLS for holdings/watchlist/settings only.
- **Backend:** `backend.py`, Python **stdlib only**, a **read-only, unauthenticated** JSON API.
  **No Authorization/token/owner check exists on any data route** (confirmed by audit). Supabase
  auth is enforced only in the browser for per-user data; the data endpoints below are public.
- **Price/signal engine:** `engine.py` → routes OHLC/quotes through a provider router
  (Upstox-primary, Yahoo fallback). Signal math is source-independent.
- **Fundamental engine:** `intel/fundamentals.py` (gate-counts curated ratios; does not recompute),
  `valuation.py` (intrinsic value). Data = `fundamentals.json` (24 cos) + `data/manual/…extra.json`
  (12). No statements, no history. Documented in `docs/FUNDAMENTAL_METHODOLOGY.md`.
- **Automation:** `.github/workflows/tis-pipeline.yml` — scheduled, concurrency-locked,
  failure-preserving; commits refreshed JSON back; Vercel redeploys.
- **Deploy:** Vercel (investor20.vercel.app), a **multi-user public** deployment.

## 2. Existing Upstox usage (full audit)

Upstox is referenced in exactly **three** files: `upstox.py` (adapter), `engine.py` (2 call
sites), `backend.py` (1 call site). All current usage is **market data only** — no Fundamentals
endpoint is called anywhere yet.

### 2a. Production path (served to users)
| Caller | Upstox fn → endpoint | Fields consumed | Reaches whom |
|---|---|---|---|
| `engine.py:36` → `upstox.router_quote` | `full_quote` → `GET /v3/market-quote/quotes` | `instrument_token, last_price, prev_close_price, last_trade_time, timestamp` | **all users** |
| `engine.py:26` → `upstox.router_candles` | `historical` → `GET /v3/historical-candle/{key}/{unit}/{iv}/{to}/{from}`; `intraday` → `GET /v3/historical-candle/intraday/…` | per bar: `epoch`/`t, open, high, low, close, volume` | **all users** |
| (both) `resolve_key` | `_load_instruments` → `assets.upstox.com/.../NSE.json.gz` | instrument master (key, trading_symbol, instrument_token) | internal |

Output shape returned to the app (then served by the public routes): `router_quote` →
`{price, prev_close, as_of, source:"upstox"}`; `router_candles` →
`{currency:"INR", price, as_of, bars:[OHLCV], interval, intraday, source:"upstox"}`.

**Public routes that carry this Upstox-sourced data** (no auth): `/api/quote`, `/api/scan`,
`/api/scanner`, `/api/stock`, `/api/candles`. Gate: `INVESTOR_UPSTOX_PRIMARY` (default `"1"`);
set to `"0"` to disable Upstox as the price source and fall back to Yahoo.

### 2b. Diagnostic path
| Caller | Endpoint | Note |
|---|---|---|
| `backend.py:1130` `/api/upstox/test` → `upstox.connection_test` | `ltp` (`/v3/market-quote/ltp`), `full_quote` (`/quotes`), `historical` (daily) on 5 fixed instruments | **Only *optionally* gated**: public unless `INVESTOR_ADMIN_KEY` is set. Response includes provider name + endpoint strings. |

### 2c. Is Upstox data shown to authenticated users other than the owner?
**Yes — and more broadly, to anyone.** The data routes are unauthenticated, so Upstox-sourced
**live/delayed quotes and historical OHLCV are served to every visitor** (authenticated or not)
of the multi-user deployment, not only the account owner. This is a factual finding from the
route audit, independent of any policy interpretation.

### 2d. Provider-identity leakage (relevant to the "silent provider" goal)
Not a UI brand, but the provider is **named in machine-readable output**: the `source:"upstox"`
field in `/api/quote` and `/api/candles` JSON, and the route path `/api/upstox/test` plus its
`provider: "Upstox API V3 (REST)"` body. The UI never renders these as a brand, but they are
visible to anyone inspecting network traffic. (Flag only; no change made.)

## 3. Licensing blockers

Quoted from Upstox's **API Usage Policy** (verified 2026-12-08). Stated as policy text, not as
a legal conclusion:
- ❌ **"Show market data to other users of your website, app or platform"** — "Not allowed,
  whether the platform is free or paid."
- ❌ **"Redistribute raw market data to third parties"** — "Not allowed under any arrangement."
- ❌ **Serve your own end users without order execution** — "Connect with an exchange-authorised
  data vendor."
- ❌ **"Educational and paper-trading platforms cannot show Upstox market data to their users."**
- **Business API** (serve-end-users path) is **paused**: "Upstox has paused new Business API
  onboarding while regulators clarify the rules."
- ✅ Private use (local storage, backtesting, no exchange licence needed) is allowed.

**Two distinct blockers, kept separate per your instruction:**

1. **Market data (exists today):** §2c shows the app serves Upstox **market data** to platform
   users. That usage **matches the pattern the policy describes as not allowed.** Whether a
   mitigating factor applies (prices are labelled delayed; Yahoo is the fallback; the exact
   definition of "market data" vs an end-of-day derived figure) is **not resolved by the policy
   text** and is a question only Upstox can answer. Mitigation lever available now, if desired:
   set `INVESTOR_UPSTOX_PRIMARY="0"` to stop using Upstox as the served price source.
2. **Fundamentals (proposed):** the policy is written for "market data" and **does not state
   whether Fundamentals data is covered.** Therefore the permission to display Upstox
   **Fundamentals** data to multiple users is **undetermined** — it is neither granted nor
   clearly denied by the text. Per your rule ("do not assume Fundamentals and market data share
   terms"), this stays an **open question requiring written confirmation**, and the integration
   stays in **testing mode** until then.

**No legal conclusion is drawn here beyond: the market-data usage matches a prohibited pattern
in the policy, and the fundamentals position is undocumented.** Confirm both with Upstox.

## 4. Technical dependencies

**Verified facts (from Upstox docs / code audit):**
- Fundamentals API exists (launched 2026-05-11), ISIN-keyed, base `…/v2/fundamentals/{isin}/…`;
  endpoints: profile, income-statement, balance-sheet, cash-flow, share-holdings, key-ratios,
  corporate-actions. Units ₹ crore. Income statement supports `time_period`=yearly/quarterly;
  IS/BS/CF support `type`=standalone/consolidated and `fs=true` for full line items.
- **Analytics Token** = free, 1-year, read-only, GET-only, covers Fundamentals, no static IP —
  the correct automation credential (and already what `upstox.py` expects).
- Rate limits (standard group): 50/s, 500/min, 2,000/30-min; 429 → possible temporary suspension.
- Code already reads the token server-side, scrubs it from errors, keeps it out of the frontend;
  no token in git history.

**Decisions that depend on ACTUAL API responses (cannot finalise from docs):**
- **Historical depth** — docs do **not** state how many years/quarters are returned (samples show
  ~4 annual / ~4 quarters). This drives whether reliable 3-yr vs 5-yr CAGR is possible and how
  many periods the schema must hold. **Must measure in the 5-company test before schema is fixed.**
- **Exact `full_statement` line-item keys** per statement and per sector (banks differ) — the
  normalisation mapping cannot be frozen until real responses are seen.
- Whether `/share-holdings`, `/key-ratios`, `/corporate-actions` return standalone or consolidated
  (no parameter; undocumented).
- Field presence/nullability per company (missing-field handling rules).

**Needs WRITTEN confirmation from Upstox:**
- Whether multi-user **display** of Fundamentals data is permitted for our platform.
- Whether current **market-data** serving to platform users is permitted or must stop.
- Any plan/entitlement requirement for Fundamentals beyond the free Analytics Token.
- Historical depth guarantee (if any).

## 5. Proposed database design (design only — not to be migrated now)

Shared, read-only reference tables in the existing Supabase project (coexist with per-user RLS;
**service-role writes only, anon/authenticated read**). No change to existing user tables.

```
companies(isin pk, symbol, name, sector, exchange, updated_at)
raw_responses(id, isin, endpoint, params jsonb, http_status, body jsonb,
              retrieved_at, provider)                      -- raw preservation (audit/replay)
financial_statements(id, isin fk, statement_type[income|balance|cashflow],
              period_type[yearly|quarterly], period_end, basis[standalone|consolidated],
              currency, units[crore], line_items jsonb, source, retrieved_at,
              validation_status, restated_of nullable)     -- restatements kept, not overwritten
shareholding(isin fk, period_end, promoters, fii, other_dii, mutual_funds,
              retail_and_other, source, retrieved_at)
key_ratios_provider(isin fk, metric, company_value, sector_value, source, retrieved_at)
                                                            -- provider ratios = CROSS-CHECK only
ratios_computed(isin fk, period_end, metric, value, unit, formula, source_fields,
              crosscheck_delta, validation_status)         -- OUR computed ratios
corporate_actions(isin fk, event, ex_date, amount, ratio, details, source, retrieved_at)
data_runs(id, started_at, finished_at, provider, isins_ok, isins_failed, status)
```

Key properties: **raw responses preserved** (`raw_responses`) so parsing can be re-run without
re-fetching; **provenance on every row** (source, retrieved_at, validation_status); **periods +
standalone/consolidated are first-class**; **provider ratios stored separately** from our
computed ratios (never the source of truth); **restatements kept** (`restated_of`), never
overwritten; failures recorded in `data_runs` and leave prior validated rows untouched.

## 6. Five-company validation plan (testing mode; needs a token; not yet run)

RELIANCE (`INE002A01018`, verified from Upstox's own doc example), HDFC Bank (**bank** —
different statement structure), TCS, Sun Pharma, L&T — spanning conglomerate / bank / IT /
pharma / infra. For each, call all 7 fundamentals endpoints (both `type`s, `fs=true`), into
`raw_responses` only, then:
- record **actual historical depth** and the full line-item key set per statement/sector;
- recompute §4-assessment ratios from line items and compare to `/key-ratios` (`crosscheck_delta`)
  and to an independent source statement (screener.in / the filing);
- exercise **missing fields, API failure, 429, expired token, inconsistent periods**;
- produce a field-by-field **supported-vs-unavailable** table with evidence.
**No production parser, no engine change, no user-facing data** during this.

## 7. Exact implementation sequence

0. **(Owner, gating)** Revoke any exposed token; generate a fresh **Analytics Token**; set it as
   a Vercel env var + GitHub Actions secret. Seek Upstox's written answer on §3 blockers.
1. Create the §5 tables in Supabase via a **reviewed migration** (service-role write / anon read).
2. Write `intel/upstox_fundamentals.py` (adapter) + `intel/ingest.py` that fetch the 5 test ISINs
   into `raw_responses` only. **Read-only; no engine touch.**
3. Run the §6 validation; publish the supported/unavailable + cross-check report. **Decision gate.**
4. Only if §6 passes AND Upstox confirms fundamentals display: build `intel/ratios.py` (compute
   from statements, documented formulas), normalise into `financial_statements`/`ratios_computed`.
5. Add read endpoints in `backend.py` that read Supabase; keep the existing engine as the scorer.
   Run the new path **behind a flag, shadow mode**, compared against current output.
6. Wire the `tis-pipeline.yml` incremental refresh (only stale ISINs; record `data_runs`).
7. Production rollout **only** after licensing is cleared and shadow output is verified; never
   overwrite existing verified data; prices provider unchanged unless its impact is documented.

## 8. Review of the assessment — verified / assumption / unresolved

- **Verified:** endpoint set, ISIN keying, ₹-crore units, standalone/consolidated on IS/BS/CF,
  Analytics-Token properties, rate limits, no committed token, current market-data call sites.
- **Assumptions (to confirm):** ~4yr/4q history (inferred from samples); that Fundamentals is
  free beyond the Analytics Token; that `full_statement` keys are stable across sectors.
- **Unresolved (blockers):** multi-user display rights for Fundamentals; status of current
  market-data serving; true historical depth; exact per-sector field schema.

## 9. Risks & unresolved questions

1. **Licensing (highest):** fundamentals display rights undocumented; current market-data serving
   matches a prohibited pattern. Both need Upstox in writing. Until then: testing mode only.
2. **Historical depth** may be too shallow for 5-yr CAGR → engine must degrade honestly, not guess.
3. **Single-provider dependency / suspension risk** (429 → suspension) → keep the adapter swappable
   (DalalOS/EODHD) and preserve prior data on failure.
4. **Provider-identity leakage** in API payloads/route name (§2d) vs the silent-provider goal.
5. **Scope discipline:** existing fundamental engine, verified data, user accounts, and the current
   price provider stay untouched until each change is separately verified and its impact documented.

## 10. What was explicitly NOT done (per your constraints)
No parsers written · fundamental engine unchanged · no deployment · no migration run · no mock data
· no credential handled · no current provider changed · nothing new exposed to users.

---

*Deliverable per your step 5. Awaiting direction before any implementation.*
