# Fundamental Engine — Methodology & Audit

**Scope:** this documents, field by field, how TradeResearch turns reported Indian
company fundamentals into the quality judgments shown in the app. It is an audit of
the code that exists (`intel/fundamentals.py` + `intel/research.py`), not a wish list.
`METHODOLOGY_VERSION = fundamentals-v1.0`.

> **Audit date:** 2026-12-08. Re-run the tests (`python -m unittest discover -s tests`)
> and re-read this file whenever a threshold, sector model, or source field changes.

---

## 1. The single most important architectural fact

**The engine does NOT recompute financial ratios from raw statements. It is a
gate-counting engine over pre-computed, curated values.**

- **Source of record:** `fundamentals.json` at the repo root — a curated snapshot
  (screener.in, consolidated where available, manually entered), carrying one
  `as_of` date (currently `2026-11-19`, 24 companies). A second, lower-priority
  file `data/manual/fundamentals_extra.json` supplies *reliable/official intake*
  rows for symbols absent from the primary file (currently ~12), each with its own
  source, period, retrieval date, and reliability tier.
- **What the code does:** for each metric it (a) **validates** the supplied value,
  (b) checks it against a **documented threshold**, (c) counts passes vs. evaluated
  gates, and (d) maps the pass-ratio to a category. ROE, ROCE, CAGR, D/E, margins,
  P/E etc. are **read**, not derived.
- **Implication for correctness:** the arithmetic *inside* the app (validation,
  gate tests, pass-ratio, category thresholds, sector applicability, freshness) is
  fully auditable and tested here. The upstream *ratio computation* (e.g. how ROCE
  was derived from EBIT and capital employed) lives in the curated source, not in
  this repository, and is **not** re-derived by the app. The app never fabricates a
  missing value and never claims 100% accuracy — see §6.

This is deliberate and honest: with official auto-fetch blocked (BSE 403, NSE
env-denied) and a stdlib-only serverless backend, computing ratios live from filings
is not currently possible. The app is explicit everywhere that data is curated,
dated, and delayed — it does not present curated input as a live calculation.

---

## 2. Metric catalogue (`intel/fundamentals.py :: METRICS`)

Each metric = a field key in `fundamentals.json`. **Unit** is as stored. **Gate** is
the pass rule (`None` = reported but never scored — no calibrated threshold).
**Plausible range** is the validation band: a value outside it is `OUT_OF_RANGE`
and is **excluded from scoring** (never counted as a pass or a fail).

| Key | Label / Unit | Gate | Plausible range | Notes |
|---|---|---|---|---|
| `roe` | ROE (%) | ≥ 15 | −100..200 | Profitability |
| `roce` | ROCE (%) | ≥ 15 | −100..200 | India convention (ROCE, not ROIC) |
| `roa` | ROA (%) | — reported | −50..100 | Scored only inside bank context via model |
| `rev_cagr` | Revenue CAGR 3y (%) | ≥ 10 | −100..300 | Growth |
| `profit_cagr` | Net-profit CAGR 3y (%) | ≥ 10 | −100..500 | Growth |
| `eps_cagr` | EPS CAGR (%) | — reported | −100..500 | No threshold |
| `de` | Debt/Equity (x) | ≤ 1.0 | 0..10 | **Not applied to banks/NBFC/insurance/newage** |
| `interest_cov` | Interest coverage (x) | — reported | −100..1000 | |
| `fcf_positive` | FCF positive (bool) | == true | n/a | Non-boolean → `INVALID` |
| `ocf_cr` | Operating cash flow (₹ cr) | — reported | n/a | |
| `fcf_cr` | Free cash flow (₹ cr) | — reported | n/a | |
| `pe` | P/E (x) | ≤ 35 | 0..500 | **Valuation gate — see §5** |
| `pb` | P/B (x) | ≤ 6 | 0..50 | **Valuation gate — see §5** |
| `ps` | P/S (x) | — reported | 0..100 | |
| `ev_ebitda` | EV/EBITDA (x) | — reported | 0..200 | |
| `book_value` | Book value / share (₹) | — reported | 0..100000 | |
| `promoter` | Promoter holding (%) | ≥ 50 | 0..100 | Governance/skin-in-game |
| `pledge` | Promoter pledge (%) | — reported | 0..100 | Surfaced as a governance warning |
| `order_book_cr` | Order book (₹ cr) | — reported | 0..1e7 | Capital-goods/defence/infra |
| `gnpa` | Gross NPA (%) | ≤ 3 | 0..30 | **Bank/NBFC only** |
| `nnpa` | Net NPA (%) | ≤ 1 | 0..15 | **Bank/NBFC only** |
| `nim` | Net interest margin (%) | ≥ 3 | −5..15 | **Bank/NBFC only** |
| `deposit_growth` | Deposit growth 3y (%) | ≥ 10 | −100..300 | **Bank only** |
| `car` | Capital adequacy (%) | — reported | 0..60 | **Bank/NBFC** (reported, not gated) |
| `aum_cr` | AUM (₹ cr) | — reported | 0..1e8 | NBFC |
| `solvency_ratio` | Solvency ratio (x) | ≥ 1.5 | 0..20 | Insurance |
| `vnb_margin` | VNB margin (%) | — reported | −50..100 | Insurance |
| `combined_ratio` | Combined ratio (%) | — reported | 0..300 | Insurance (general) |
| `sssg` | Same-store sales growth (%) | — reported | −100..300 | Retail/QSR |
| `arpu` | ARPU (₹) | — reported | 0..100000 | Telecom |
| `order_book_to_sales` | Order book / sales (x) | ≥ 1.0 | 0..50 | Execution visibility |

**Reporting period / standalone-vs-consolidated:** carried per row where the intake
file supplies it (`_source.period`); the primary curated file is consolidated where
available and dated by its single `as_of`. The engine never mixes a value into a
period it was not reported for — it only tags what the source provides.

---

## 3. Validation ladder (`_validate`)

Every value resolves to exactly one status; only `PLAUSIBLE` values are scored:

- `NOT_AVAILABLE` — value is `None` (missing). **Never replaced with zero.**
- `NO_SOURCE` — no fundamentals record exists for the symbol at all.
- `INVALID` — wrong type (e.g. a non-boolean `fcf_positive`, a non-numeric number).
- `OUT_OF_RANGE` — numeric but outside the metric's plausible band → excluded.
- `PLAUSIBLE` — numeric, in range (or a valid boolean) → eligible for scoring.

## 4. Scoring → category (`analyse_stock`)

1. `applicable` = the sector model's metric list (§5). Metrics not in it are
   **NOT APPLICABLE** and are skipped — a reported-but-inapplicable value is kept,
   flagged with a note, and never scored.
2. For each applicable metric that is `PLAUSIBLE` **and** has a threshold: test it;
   record pass/fail. Metrics with no threshold are reported, not scored.
3. `MIN_EVALUATED = 5`. Below 5 evaluable gates → `INSUFFICIENT_DATA` (never a high
   grade by default). Unclassified sector or no record → `INSUFFICIENT_DATA`.
4. `ratio = passed / evaluated` → `EXCELLENT ≥0.9 · GOOD ≥0.7 · NEUTRAL ≥0.5 ·
   WEAK ≥0.3 · CRITICAL <0.3`.
5. **Freshness:** `FRESH_DAYS = 100`. A snapshot older than 100 days is `STALE`;
   a stale snapshot is capped at `GOOD` (cannot be `EXCELLENT`).

## 5. Industry-specific models (`SECTOR_MODELS`) — PART 4

Each sector is judged only on the metrics that make sense for it. Key exclusions,
all covered by tests in `tests/test_fundamentals.py :: SectorModelApplicability`:

- **Banks:** ROE, GNPA, NNPA, NIM, deposit growth, P/B, CAR, promoter. **No D/E, no
  ROCE** (non-bank gates do not apply).
- **NBFCs:** ROE, asset quality, NIM, CAR, AUM, P/E, P/B, promoter. **No D/E gate** —
  leverage is the business.
- **Insurance:** ROE, solvency, VNB margin, combined ratio, P/E, P/B, promoter.
  **No D/E, no EV/EBITDA.**
- **New-age / pre-profit:** revenue & profit CAGR, P/E, P/B, promoter. **No ROE,
  ROCE or D/E** — not yet meaningful.
- **Capital goods / defence / infra / electricals:** core + order-book metrics.
- **Non-bank core** (pharma, auto, IT, FMCG, metals, cement, chemicals, …):
  ROE, ROCE, revenue & profit CAGR, D/E, FCF-positive, P/E, P/B, promoter (+ sector
  add-ons such as EV/EBITDA, SSSG, ARPU).

**Valuation vs. quality (brief: "keep quality separate from valuation"):** the
gate-counting `category` in `fundamentals.py` includes the P/E and P/B gates inside
the non-bank core, so a company's category blends quality and valuation. The
**research layer that the app actually surfaces** (`intel/research.py`,
`/api/system/research/stock`) keeps the three judgments explicitly separate:
*technical signal*, *fundamental quality* (the 8-point checklist), and *valuation*
(CHEAP / FAIR / EXPENSIVE), plus *research completeness* — see the report's own note:
"Technical signal, fundamental quality and research completeness are SEPARATE
judgments." The coverage tracker and company pages present valuation on its own axis.
*Open item:* if the raw `fundamentals.py` category is ever surfaced as "quality"
directly, split the P/E/P/B gates out of the core ratio first.

## 6. Honesty guarantees (enforced by tests)

- Missing data is `NOT_AVAILABLE`, never zero, never a pass. (`test_research`,
  `test_fundamentals`)
- Supplementary (Yahoo) data is labelled UNVERIFIED and never counts toward the
  8-point score.
- Coverage counts partition the universe exactly: `complete + partial + missing ==
  universe_size`. (`test_missing_matches_uncovered`, `test_counts_add_up`)
- No "100% accurate" claim anywhere; prices are labelled delayed ~15 min.

## 7. Test map

| Guarantee | Test |
|---|---|
| Missing ≠ zero, unscored | `test_fundamentals.test_missing_value_is_not_zero_and_not_scored` |
| Out-of-range excluded | `test_out_of_range_value_not_scored` |
| Stale cannot be EXCELLENT | `test_stale_snapshot_cannot_be_excellent` |
| < MIN_EVALUATED ⇒ INSUFFICIENT | `test_too_few_evaluable_gates_is_insufficient` |
| Bank excludes non-bank gates | `test_bank_does_not_get_nonbank_gates` |
| NBFC has no D/E gate | `test_nbfc_has_no_debt_equity_gate` |
| Insurance on insurer metrics | `test_insurance_scored_on_insurer_metrics_not_de_or_evebitda` |
| New-age not penalised on ROE/ROCE | `test_newage_not_penalised_for_roe_roce` |
| Reported-but-inapplicable flagged | `test_reported_but_inapplicable_metric_is_flagged_and_unscored` |
| Sector models reference known metrics | `test_every_sector_model_only_references_known_metrics` |
| Coverage counts partition universe | `test_research.test_missing_matches_uncovered` |
| 3 judgments separate | `test_research.test_three_judgments_are_separate` |

## 8. Known limitations (stated, not hidden)

1. **No live recomputation from statements** — values are curated, single-dated.
2. **Official auto-fetch blocked** (BSE 403, NSE env-denied); serverless FS is
   read-only. Real-time per-company refresh and persistent background scanning (brief
   PARTs 5–6, as literally specified) are **not** achievable on the current
   architecture; the app exposes manual refresh + freshness/status instead and says
   so. See the scope note in the session report / memory.
3. **Coverage is narrow** — 24 curated + ~12 intake of a 201 universe; the rest are
   honestly `missing` / `INSUFFICIENT_DATA`, not guessed.
