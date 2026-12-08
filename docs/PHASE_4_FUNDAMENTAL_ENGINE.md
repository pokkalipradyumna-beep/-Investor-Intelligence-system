# Phase 4 — Fundamental Analysis Engine

**Status: implemented & tested (43 new tests), not wired to any UI, no migration
applied, no deployment.** Package: `intel/finengine/`. `METHODOLOGY_VERSION =
finengine-v0.1`. Pure standard library.

This engine turns **validated, normalised** Phase 3 financial data into traceable
fundamental analysis for Indian listed companies. It is the analytical layer the
Phase 3 docs marked `⛔ unchanged this phase (will read validated records later)` —
that layer is now built, as a **separate, provider- and frontend-independent**
package. It does **not** replace `intel/fundamentals.py` (the curated-scalar gate
scorer); the two are different concerns and both remain.

---

## 1. Phase 3 readiness check (brief §1) — findings

| Check | Finding |
|---|---|
| Two expression-based uniqueness errors corrected? | **Now fixed (2026-12-08, with owner approval).** Both were expressions inside table-level constraints, which Postgres rejects. `fin_statements` now enforces its identity via a unique **expression index** `fin_statements_identity_uidx` over `coalesce(restated_of::text,'')`; `fin_provider_ratios` gained a surrogate `id … generated always as identity primary key` plus a unique **expression index** `fin_provider_ratios_identity_uidx` over `coalesce(period_end,'1900-01-01')`. The migration is still **not applied** — it is DDL only and has not been run against live Postgres (no `psql`/credential here), so it remains unexercised until the owner runs it. |
| Data models support the required calculations? | **Yes.** `model.StatementRecord` + `LineItem` carry per-item normalised value (crore), reported label/value, provenance and quality — enough for every Phase 4 metric. |
| Statements / periods / line items / provenance correct? | **Yes.** `ReportingPeriod` (type + basis + fiscal fields), per-line `reported_label`/`reported_value`, five distinct dates on `Provenance`, restatement via `restated_of`. |
| Clean provider-independent access? | **Yes.** `store.FinStore` is an ABC; `get_statements(company_id)` returns canonical records with no provider leakage. Phase 4 reads through `finengine/access.py` only. |
| Existing calculation/analysis modules? | The only existing fundamental module is `intel/fundamentals.py` — a **gate counter over curated scalars** (it does *not* recompute ratios from statements, per `docs/FUNDAMENTAL_METHODOLOGY.md §1`). Phase 4 fills exactly that gap and leaves it untouched. |

**Remaining Phase 3 blockers** (reported, not worked around): the two SQL
expression-constraint errors are now **corrected** (above) but the migration is
still **not applied** and therefore unexercised against live Postgres; no provider
adapter is wired, so there is **no real data** to analyse yet (the engine is
validated on synthetic fixtures). None of
these block building the engine, which is pure logic over the model.

---

## 2. Architecture (brief §2) — one-directional dependency

```
finstore.model / validate (Phase 3)
        ↓
finengine.access      CompanyFinancials — selects one record per (type, period,
        ↓             basis), follows restatements, orders series, pairs YoY,
        ↓             reads canonical line items WITH provenance. Never mixes bases.
        ↓
finengine.metrics     MetricResult + safe_ratio / safe_growth / safe_cagr —
        ↓             never zero-fill; flag missing / invalid-denominator / stale.
        ↓
  growth · profitability · health · cashflow · valuation   (calculation modules)
  sectors (frameworks + sector-specific metrics) · scoring (per-metric) · findings
        ↓
finengine.engine      analyse_company() → one structured report
```

Nothing in `finengine` imports a concrete provider or `intel/fundamentals.py`. The
same normalised statements produce the same report regardless of provider origin
(enforced by the `access` boundary and tested via `InMemoryFinStore`).

---

## 3. Metrics implemented

- **Growth (§3A):** revenue, operating-profit, EBITDA, PAT, EPS — YoY (annual &
  quarterly) + CAGR over the annual series. Only comparable periods are paired
  (same type/basis, ≈365 days); CAGR only from positive endpoints.
- **Profitability (§3B):** gross / operating / EBITDA / net margins (gross profit
  falls back to **revenue − COGS** — an identity, not an estimate — when no direct
  gross-profit line is present); ROE, ROA (avg
  balance where two exist, else period-end flagged), ROCE = EBIT / (equity + debt)
  — **India convention (ROCE, not ROIC)**.
- **Financial health (§3C):** D/E, interest coverage, current ratio, net debt, and a
  transparent balance-sheet-strength read built only from the ratios that computed.
- **Cash flow & earnings quality (§3D):** CFO, capex, FCF (= CFO − capex), CFO/PAT
  conversion, and a persistent-divergence flag across the annual series.
- **Valuation (§3E):** P/E, P/B, EV/EBITDA, earnings yield, P/S — the **only**
  market-dependent module; a stale price is still computed but marked
  `STALE_MARKET_DATA` with its age, never silently presented as current.

## 4. Sector frameworks (§4)

`sectors.classify()` maps free-text sector/industry → one framework: **banks, nbfc,
insurance, it, fmcg, manufacturing, infrastructure, pharma, energy, real_estate,
other**. Each declares which standard metrics `apply`, which it `excludes` (with the
reason), and which sector-specific metrics it adds:

- **Banks:** NIM, GNPA%, NNPA%, CASA ratio, capital adequacy, credit cost. **Excludes
  D/E, ROCE, EV/EBITDA, current ratio** (documented reasons).
- **NBFCs:** NIM, asset quality, capital adequacy, credit cost; no D/E gate.
- **Insurance:** excludes D/E / EV/EBITDA / operating-margin; **solvency ratio,
  combined ratio and VNB margin are taken verbatim (REPORTED) where disclosed**, and
  **claims ratio** (net claims / net premium) is CALCULATED when both are present.
  Any absent input stays **NOT_AVAILABLE** — never approximated. No sector weight
  profile exists for insurance, so an opt-in composite is declined, not fabricated.
- **Manufacturing / infra / energy:** add asset turnover, working capital, capex
  intensity. **IT / FMCG / pharma / real estate:** core + sector notes.
- **other:** only universally-meaningful metrics; nothing excluded silently.

## 5. Data quality & honesty (§§5,6)

- A missing value is `NOT_AVAILABLE` (value `None`), **never 0**. A zero/missing
  denominator is `INVALID_DENOMINATOR`. A wrong-type input is `INVALID_INPUT`.
- Every `MetricResult` carries: value, unit, status, **kind (CALCULATED vs
  REPORTED; nothing ESTIMATED this phase)**, methodology (the formula in words),
  the exact `inputs`, `periods`, `basis`, `provenance` (per input) and a
  `data_quality` = the **worst** quality across its inputs.
- Findings are generated only where the supporting metrics exist; each carries its
  evidence. No unsupported conclusions.

## 6. Scoring (§7) — deliberately NOT a universal 0–100

`scoring.py` defines documented benchmark bands and an explainable per-metric
`Assessment` (GOOD / ADEQUATE / WEAK / **UNSCORED**). `composite()` returns a number
**only** when explicit weights are supplied *and* enough metrics are scored;
otherwise it returns `None` with the reason. A missing metric is UNSCORED — never a
zero and never a penalty. Raw measurements stay available independent of any score.

Per brief §8, defensible **sector weight profiles** are now *established* (not auto-
applied): `SECTOR_WEIGHTS` holds documented industrial vs lender profiles referencing
only benchmarked metrics, exposed via `default_weights(fw)`. They are **opt-in** —
`analyse_company(..., use_sector_weights=True)` uses the profile for the classified
sector; the default still emits no score. Insurance has no profile, so even opting in
declines a composite rather than fabricating one.

## 7. Tests (§8) — `tests/test_finengine.py` (49 tests)

Independently hand-calculated expected values (not the implementation's own
arithmetic). Covers: safe arithmetic (zero denom, missing input, negative base,
non-positive CAGR endpoints); growth (CAGR, annual & quarterly YoY, insufficient
periods); profitability (margins, average-vs-period-end ROE, India-ROCE, negative
earnings); health; cash flow + persistent divergence; valuation incl. stale-price
flagging and no-market-data; sector classification + bank/manufacturing specifics +
reported-ratio preference; consolidated-preferred and
**no cross-basis mixing**; restatement uses the corrected figure; worst-quality
propagation; no-score-without-weights. New in this pass: gross-margin COGS fallback
(and its NA case), gross-profit growth via the fallback, insurance verbatim/NA +
computed claims ratio, and opt-in sector weighting (including insurance's declined
composite). **finengine suite: 49 tests, OK** (was 43). Full standard unittest
regression: **196 tests, OK** (was 190). The separate `intel/outlook` audit scripts
(`regime`/`recommend`/`outlook`) fail independently of this work and are out of scope.

## 8. Boundaries honoured (brief §9)

No Phase 3 rewrite; no migration/RLS/auth change; no UI change; no market-data
provider change; no automated trading; no buy/sell recommendations; no fabricated
data; no unsupported metrics; no accuracy claim. **Not production-ready:** unit
tests pass on synthetic data, but no provider is wired, so the engine has not been
run against a single real company — that waits on a licensed provider + the Phase 3
migration being corrected and applied.
