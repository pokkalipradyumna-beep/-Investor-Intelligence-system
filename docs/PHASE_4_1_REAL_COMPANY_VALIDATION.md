# Phase 4.1 — Real-Company Validation

**Status: validation run completed against REAL, sourced financial data for all five
pilot companies. Engine arithmetic independently hand-verified. NOT production-ready
(see §9).** Engine unchanged this phase — only a new, clearly-separated real-data
harness was added: [`validation/phase4_1_real_companies.py`](../validation/phase4_1_real_companies.py).

This document reports what actually happened when the Phase 4 fundamental engine
(`intel/finengine/`) was run on real reported statements — not synthetic fixtures.

---

## 0. Real data vs synthetic fixtures (explicit)

- **Synthetic fixtures** live only in `tests/test_finengine.py` (49 unit tests) — made-up
  numbers used to check the engine's arithmetic and honesty rules. They prove the code
  is correct; they are **not** real companies.
- **Real data** used here lives in `validation/phase4_1_real_companies.py`, sourced from
  public pages with provenance embedded on every record. It is kept **outside `tests/`**
  so the two can never be confused.

No figure in this report was recalled from memory or invented. Every statement number
was read from the cited source on the cited date; any value the source does not expose
is **omitted**, and the engine then reports it `NOT_AVAILABLE` — never zero.

---

## 1. Engine interfaces (brief §1 — repository check)

| Question | Finding |
|---|---|
| How statements enter the engine | As Phase-3 `StatementRecord`s, built by `normalize.normalise_statement(company_id, StatementType, period_end, PeriodType, Basis, {canonical_key: value}, Unit, Provenance)`, grouped into a `CompanyFinancials` view, analysed by `engine.analyse_company(cf, company=, market=, …)`. |
| Mandatory inputs | Per statement, the canonical line-item keys (`revenue`, `operating_profit`/EBIT, `ebitda`, `net_profit`, `total_equity`, `total_debt`, `total_assets`, `cf_operating`, …). `Company.sector/industry` drives sector classification. Valuation needs a `MarketData(price, shares, as_of)`. Nothing is required to be present — absent keys ⇒ `NOT_AVAILABLE`. |
| Metrics supported | Growth (YoY annual/quarterly + CAGR for revenue/gross/operating/EBITDA/PAT/EPS), profitability (gross/operating/EBITDA/net margin, ROE, ROCE, ROA), health (D/E, interest coverage, current ratio, net debt), cash flow (CFO, capex, FCF, CFO/PAT, earnings-quality trend), valuation (P/E, P/B, EV/EBITDA, earnings yield, P/S). |
| Sector-specific calcs | 11 frameworks. Banks/NBFC (NIM, GNPA, NNPA, CASA, CAR, credit cost); insurance (solvency, combined ratio, VNB, claims ratio); manufacturing/infra/energy (asset turnover, working capital, capex intensity); etc. Each declares `applies`/`excludes`/`specific`. |
| Output format | One structured dict per company: identity, sector framework, growth, profitability, health, cashflow, valuation, sector_metrics, assessments, findings, data_limitations — each metric carrying value, status, methodology, inputs, periods, basis, provenance and a worst-input data-quality class. |
| Data sources already available | **None supply real statements.** `data/stock/*.json` = Yahoo chart **prices only** ("not licensed for redistribution"). `data/manual/*.csv` = curated **scalar ratios** feeding `intel/fundamentals.py`, not statement line items. No provider adapter is wired (Upstox only *described* in `providers/base.py`, and forbidden for multi-user display without written permission). |

---

## 2. Data source used (brief §3)

Because no statement-level source is integrated, real statements were web-sourced (with
the user's instruction) from **screener.in consolidated pages**, retrieved **2026-12-08**,
unit **₹ crore, consolidated**. URLs per company in §6.

- screener.in is a **secondary aggregator**, not the primary filing ⇒ every record is
  tagged `DataQuality.SUPPLEMENTARY`, so every derived metric inherits SUPPLEMENTARY
  quality. The engine never presents these as filing-verified.
- No Upstox data used. No credentials used or exposed. No provider silently substituted.
- Source name, URL, retrieval date, reporting period and unit are preserved on every
  record (see the harness file).
- **Row mapping** (verified against Reliance's own identity
  `PBT = OperatingProfit + OtherIncome − Interest − Depreciation`, which only holds if
  screener "Operating Profit" is EBITDA):
  `revenue←Sales`, `ebitda←screener "Operating Profit"`, `operating_profit←EBIT = EBITDA−Dep`,
  `net_profit←Net Profit`, `total_equity←Equity Capital+Reserves`, `total_debt←Borrowings`,
  `total_assets←Total Assets`, `cf_operating←Cash from Operating Activity`.
- **Not exposed by the source → deliberately omitted → `NOT_AVAILABLE`:** `cash`,
  `current_assets/liabilities`, discrete `capex`, and all bank line items
  (advances, NII, GNPA, deposits, CASA, CAR).

---

## 3. Reporting periods analysed

- **Non-banks (RIL, TCS, SUN, LT):** annual income FY2023, FY2024, FY2025, **FY2026**
  (FY2026 = year ended Mar-2026, the latest completed reported year as of Dec-2026);
  balance sheets FY2025 + FY2026 (two periods → average-balance ROE/ROA); cash flow FY2026.
  → YoY = FY2025→FY2026; CAGR = FY2023→FY2026 (3.00 yrs).
- **HDFC Bank:** annual income FY2024, FY2025, FY2026 + balance sheets FY2025, FY2026.
  **FY2023 excluded on purpose** — the HDFC Ltd merger (effective 1-Jul-2023) makes
  pre-merger FY2023 incomparable (brief §6: never combine incompatible structures).
  Even FY2024 is a partial-merger year (9 months) and is flagged. No cash-flow statement
  fed: a bank's CFO is dominated by deposit/lending flows and is not an industrial
  cash-conversion signal.

---

## 4. Results — all five companies

Figures below are the engine's output (hand-verified in §5). ₹ crore where monetary.

| Metric (latest FY, FY2026) | Reliance | TCS | Sun Pharma | L&T | HDFC Bank |
|---|---|---|---|---|---|
| Sector framework | energy | it | pharma | infrastructure | **banks** |
| Revenue YoY (FY25→26) | +9.66% | +4.58% | +11.19% | +11.79% | +3.64% |
| PAT YoY (FY25→26) | +17.77% | +1.35% | +4.96% | +7.25% | +7.87% |
| Revenue CAGR (FY23→26) | +6.40% | +5.80% | +10.03% | +15.96% | n/a¹ |
| PAT CAGR | +8.93% | +5.34% | +10.57% | +14.79% | +10.03%¹ |
| Operating (EBIT) margin | 11.50% | 25.03% | 23.20% | 11.19% | n/a² |
| EBITDA margin | 16.96% | 27.11% | 28.23% | 12.71% | n/a² |
| Net margin | 9.07% | 18.52% | 19.69% | 6.63% | 22.72%² |
| ROE | 10.96%³ | 48.97% | 14.78% | 18.32% | 14.30%³ |
| ROCE | 9.29% | 56.39% | 15.38% | 13.62% | *excluded²* |
| ROA | 4.64% | 29.11% | 11.49% | 4.56% | 1.70% |
| Debt/Equity | 0.45 | 0.11 | 0.06 | 1.15⁴ | *excluded²* |
| Interest coverage | 4.49x | 54.47x | 40.01x | 3.18x | *excluded²* |
| CFO (FY26) | 192,113 | 52,094 | 12,419 | 16,741 | n/a (not fed) |
| CFO/PAT | 2.01x | 1.05x | 1.08x | 0.88x | n/a |
| P/E (FY26 earnings) | 18.75x | 19.52x | 40.04x | 30.18x | 16.97x |
| P/B | 1.99x | 9.00x | 5.51x | 5.23x | 2.29x |
| Earnings yield | 5.33% | 5.12% | 2.50% | 3.31% | 5.89% |
| Sector-specific | asset turnover 0.48x | — | — | asset turnover 0.63x | NIM/GNPA/NNPA/CASA/CAR/credit-cost **all NA**⁵ |

¹ HDFC CAGR crosses the merger — see §6 and §7. ² Banks framework **excludes** D/E, ROCE,
EV/EBITDA, current ratio and does not surface margins (the raw modules still compute some
of them; the sector framework is what correctly suppresses them). ³ ROE on a **total-PAT**
basis — overstated vs attributable (§7). ⁴ Consolidated L&T includes its financial-services
arm, inflating D/E (§6). ⁵ Bank line items not exposed by the source (§6).

**Consistently `NOT_AVAILABLE` for every company (honest, not zero):** gross margin (no COGS
on the source), current ratio & net debt (no cash / current split), capex & FCF (no discrete
capex line), EV/EBITDA (needs net debt). This is the engine correctly declining rather than
fabricating.

---

## 5. Independent verification (brief §5 — the most important part)

Representative calculations recomputed **by hand** from the sourced statements and matched
to the engine (not the engine's own arithmetic re-run):

| Check | Hand calculation | Engine | Match |
|---|---|---|---|
| RIL revenue YoY | (1,055,780−962,820)/962,820 = 9.655% | 9.6550% | ✅ |
| RIL revenue CAGR 3y | (1,055,780/876,396)^(1/3.0007)−1 = 6.40% | 6.4024% | ✅ |
| RIL net margin | 95,754/1,055,780 = 9.070% | 9.0695% | ✅ |
| RIL ROE (avg equity) | 95,754 / ((843,200+904,030)/2) = 10.96% | 10.9607% | ✅ |
| RIL ROCE | (179,065−57,688)/(904,030+402,962) = 9.287% | 9.2867% | ✅ |
| RIL D/E | 402,962/904,030 = 0.4457 | 0.4457 | ✅ |
| RIL interest coverage | (179,065−57,688)/27,061 = 4.485x | 4.4853x | ✅ |
| RIL P/E | (1,327×1,353.2)/95,754 = 18.75x | 18.7532x | ✅ |
| TCS net profit YoY | (49,454−48,797)/48,797 = 1.346% | 1.3464% | ✅ |
| TCS ROCE | (72,398−5,560)/(107,240+11,283) = 56.39% | 56.3924% | ✅ |
| SUN ROE | 10,965… →11,509 / ((72,218+83,570)/2) = 14.78% | 14.7752% | ✅ |
| LT revenue CAGR | (285,874/183,341)^(1/3.0007)−1 = 15.96% | 15.9552% | ✅ |
| LT interest coverage | (36,345−4,365)/10,056 = 3.18x | 3.1802x | ✅ |
| HDFC ROE | 79,219 / ((521,789+586,059)/2) = 14.30% | 14.3014% | ✅ |
| HDFC P/E | (871×1,543)/79,219 = 16.97x | 16.9650x | ✅ |

**Formula correctness, period alignment, units, consolidated basis, average-balance
denominators, zero/negative-denominator handling, and NOT_AVAILABLE propagation all
verified.** No calculation error was found in the engine. (The issues below are **input /
definition** issues in the source data, not engine bugs.)

---

## 6. Per-company notes

- **Reliance Industries** — [source](https://www.screener.in/company/RELIANCE/consolidated/).
  Statements: income FY23–26, balance FY25–26, cash flow FY26. Computed: growth, margins,
  ROE/ROCE/ROA, D/E, interest cover, CFO, valuation (P/E 18.8x, P/B 2.0x), sector asset
  turnover. **NA:** gross margin, current ratio, net debt, capex, FCF, EV/EBITDA, capex
  intensity. Screener FCF cross-check (not fed): 70,023.
- **TCS** — [source](https://www.screener.in/company/TCS/consolidated/). Asset-light, net-cash
  (D/E 0.11 is lease liabilities), ROE 49% / ROCE 56%, CFO/PAT 1.05x. Same NA set.
- **Sun Pharma** — [source](https://www.screener.in/company/SUNPHARMA/consolidated/). ROE 14.8%,
  ROCE 15.4%, near-debt-free (D/E 0.06), P/E 40x. Same NA set.
- **Larsen & Toubro** — [source](https://www.screener.in/company/LT/consolidated/). **Interpretation
  caveat:** consolidated L&T includes its financial-services/lending subsidiary, so the
  D/E of 1.15x and interest coverage of 3.18x reflect the *group* (industrial + lender),
  not the standalone engineering business — the engine computed them correctly from the
  consolidated inputs, but they should be read with that structure in mind. ROCE (13.6%)
  trailing ROE (18.3%) is consistent with that leverage, and the engine flagged it.
- **HDFC Bank** — [source](https://www.screener.in/company/HDFCBANK/consolidated/). Banks framework
  correctly **excluded** D/E, ROCE, EV/EBITDA, current ratio. Surfaced: PAT growth, ROE
  14.3%, ROA 1.70%, P/E 17.0x, P/B 2.29x. **All bank-specific ratios (NIM, GNPA, NNPA,
  CASA, CAR, credit cost) returned NA** — screener's standardised view does not expose the
  underlying bank line items; these need a banking-specific source (the bank's results /
  Basel III disclosures). Snapshot cross-checks seen on the source's peer table (different
  as-of dates, **not** folded into the FY-record): GNPA 1.11% (Sep-26), NNPA 0.40% (Mar-26),
  CASA 32% (Sep-26), credit cost 0.44% (Sep-26). **Merger break:** FY2023 excluded; FY2024
  is 9-months-merged, so the FY24→FY26 PAT "CAGR" is not a clean organic rate — the
  comparable figure is the FY25→FY26 YoY (+7.87% PAT, +3.64% revenue).

---

## 7. Data-quality issues found (cross-checked against company releases)

Independent cross-check of the load-bearing FY2025 figures against each company's own
release surfaced real definitional issues in the **source inputs** (engine unaffected):

1. **"Net Profit" basis — total vs attributable (most important).** screener's Net Profit
   row is **total consolidated PAT including non-controlling (minority) interest**; the
   companies' attributable-to-owners PAT is lower:
   - Reliance FY25: screener **81,309** vs attributable **69,648** (−14.3%);
   - HDFC Bank FY25: screener **73,440** vs attributable **70,792** (−3.7%);
   - TCS FY25: screener **48,797** vs attributable **48,553** (−0.5%).
   Because ROE/net-margin here divide **total PAT** by **owners' equity**, they are on a
   total-PAT basis and are **overstated vs an attributable basis — materially for
   Reliance** (ROE ≈ 11.0% on total PAT vs ≈ 7.7% on attributable PAT). The engine
   computes correctly either way; this is an **input-definition** caveat, recorded not
   silently "fixed" (brief §5), and it is the single biggest limitation of this run.
2. **Revenue definition.** Reliance screener "Sales" (962,820, revenue from operations) vs
   the company's ₹10,71,174 cr headline (gross "value of sales & services") — a definitional
   gap; the engine used the net revenue-from-operations figure.
3. **EBITDA definition.** screener "Operating Profit" excludes other income; Reliance's own
   EBITDA (183,422) = screener OP (165,598) + other income (17,824). The engine's EBITDA is
   therefore the stricter operating-only measure, documented in the mapping.
4. **Secondary-source quality.** All records are `SUPPLEMENTARY`; none is filing-verified.
   The headline ROE/ROCE screener prints differ from the engine's (different denominators —
   e.g. latest vs average equity, capital-employed definition), which is expected and
   documented, not an error.

---

## 8. Pass / fail (brief §8)

| Company | Engine ran | Arithmetic hand-verified | Honesty rules upheld | Sector framework correct | Verdict |
|---|---|---|---|---|---|
| Reliance | ✅ | ✅ | ✅ (NA not zero) | ✅ energy | **PASS** (ROE/margin on total-PAT basis — read with §7.1) |
| TCS | ✅ | ✅ | ✅ | ✅ it | **PASS** |
| Sun Pharma | ✅ | ✅ | ✅ | ✅ pharma | **PASS** |
| L&T | ✅ | ✅ | ✅ | ✅ infrastructure | **PASS** (group D/E caveat, §6) |
| HDFC Bank | ✅ | ✅ | ✅ | ✅ banks (exclusions applied) | **PASS for computable metrics; bank-specific ratios NOT validated** (source lacks the inputs) |

**Interpretation of "PASS":** the engine computed every metric the source supports,
hand-verified correct, and honestly reported `NOT_AVAILABLE` for the rest. It does **not**
mean all five were *fully* analysed — large parts (FCF, current ratio, net debt, EV/EBITDA
for all; NIM/GNPA/CAR for HDFC Bank; attributable-basis ROE) could **not** be validated
from this source.

---

## 9. Known limitations / not production-ready

- **Single secondary source** (screener.in), `SUPPLEMENTARY` quality, not reconciled to
  primary filings line-by-line. A production system needs the primary filing (or a licensed
  provider) and the attributable-PAT line.
- **Missing inputs** blocked FCF, current ratio, net debt, EV/EBITDA (all companies) and
  every bank-specific ratio (HDFC Bank).
- **Minority-interest basis** materially affects Reliance's ROE/margin (§7.1).
- **HDFC Bank merger** limits multi-year comparability; only FY25→FY26 is clean.
- **Market data** is a single close price (08-Dec-2026, "not licensed for redistribution");
  used here only for an internal validation P/E-style check.
- No provider adapter wired; no Supabase migration applied; no RLS/auth/frontend change;
  no buy/sell call; no price prediction; no estimates.

**Unit tests passing (49 finengine + 196 regression) proved the code. This run proves the
engine computes correctly on real inputs and declines honestly where data is absent — but
it is NOT production-ready:** it rests on one secondary source, several core metrics could
not be sourced, and the attributable-PAT issue must be resolved before any figure here is
used for a real decision.
