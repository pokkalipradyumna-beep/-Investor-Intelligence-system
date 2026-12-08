"""Phase 4 — the canonical line-item vocabulary the engine computes from.

These keys are the contract between Phase 3 normalisation (which maps each
provider's own labels onto them) and the Phase 4 calculations (which read them).
The engine NEVER reads a provider's raw label — only these canonical keys — so the
same normalised statement produces the same result regardless of its origin.

A key being absent from a statement means the value is MISSING (None), never 0.
Only a subset is needed for any given company/sector; the engine computes whatever
the present keys allow and flags the rest NOT_AVAILABLE.
"""

# ── income statement ──────────────────────────────────────────────────────
INCOME_KEYS = {
    "revenue":           "Revenue / net sales / total income",
    "cogs":              "Cost of goods sold / cost of materials",
    "gross_profit":      "Gross profit (revenue − COGS); may be reported directly",
    "operating_profit":  "Operating profit / EBIT",
    "ebitda":            "EBITDA (may be reported, or built from op. profit + dep.)",
    "depreciation":      "Depreciation & amortisation",
    "other_income":      "Other income",
    "interest":          "Finance cost / interest expense",
    "pbt":               "Profit before tax",
    "tax":               "Tax expense",
    "net_profit":        "Profit after tax (PAT) attributable to owners",
    "eps":               "Diluted EPS (₹ per share), as reported",
    "shares":            "Weighted diluted share count (crore)",
}

# ── balance sheet ─────────────────────────────────────────────────────────
BALANCE_KEYS = {
    "total_assets":       "Total assets",
    "total_liabilities":  "Total liabilities (ex-equity)",
    "total_equity":       "Total shareholders' equity / net worth",
    "total_debt":         "Total borrowings (short + long term)",
    "cash_and_equivalents": "Cash & cash equivalents + liquid investments",
    "current_assets":     "Total current assets",
    "current_liabilities": "Total current liabilities",
    "inventory":          "Inventory",
    "receivables":        "Trade receivables",
}

# ── cash-flow statement ─────────────────────────────────────────────────────
CASHFLOW_KEYS = {
    "cf_operating":   "Cash flow from operations (CFO)",
    "cf_investing":   "Cash flow from investing",
    "cf_financing":   "Cash flow from financing",
    "capex":          "Capital expenditure (purchase of PP&E), reported positive",
    "cash_opening":   "Opening cash balance",
    "cash_closing":   "Closing cash balance",
}

# ── insurance sector (reported line items where present) ────────────────────
# Insurers do not fit industrial OR banking templates: their liabilities are
# policy reserves and their economics are underwriting + float. The canonical
# values here are the ones Indian insurers actually disclose; each is REPORTED
# verbatim where present and NOT_AVAILABLE otherwise — never approximated.
INSURANCE_KEYS = {
    "net_premium_income":  "Net premium earned (net of reinsurance)",
    "claims_incurred":     "Net claims / benefits incurred",
    "underwriting_expenses": "Operating + commission expenses (underwriting)",
    "solvency_ratio":      "Solvency ratio (x of required capital), as reported",
    "combined_ratio":      "Combined ratio (%), as reported — general insurers",
    "vnb_margin":          "Value of new business margin (%), as reported — life",
    "persistency_61m":     "61-month persistency (%), as reported — life",
}

# ── banking / lending sector (reported line items where present) ────────────
BANK_KEYS = {
    "interest_earned":     "Interest earned",
    "interest_expended":   "Interest expended",
    "net_interest_income": "Net interest income (NII)",
    "advances":            "Advances / loans",
    "deposits":            "Total deposits",
    "casa_deposits":       "CASA (current + savings) deposits",
    "gross_npa":           "Gross NPA (₹ crore)",
    "net_npa":             "Net NPA (₹ crore)",
    "gross_npa_pct":       "Gross NPA ratio (%), as reported",
    "net_npa_pct":         "Net NPA ratio (%), as reported",
    "provisions":          "Provisions & contingencies",
    "capital_adequacy":    "Capital adequacy ratio / CRAR (%), as reported",
    "average_assets":      "Average total assets (for ROA)",
    "average_earning_assets": "Average interest-earning assets (for NIM)",
}

ALL_KEYS = {}
for _d in (INCOME_KEYS, BALANCE_KEYS, CASHFLOW_KEYS, INSURANCE_KEYS, BANK_KEYS):
    ALL_KEYS.update(_d)
