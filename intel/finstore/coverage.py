"""Data completeness & freshness model (brief §11).

Reports how much of the universe actually carries each kind of statement — and
never represents a partially-covered company as fully covered. Statement
freshness is judged on the latest reporting period on file; MARKET-PRICE freshness
is deliberately NOT handled here (prices and statements have separate rules, and
prices are market data governed by a separate licence).
"""
import datetime as _dt
from typing import Dict, List, Optional

from .model import (Basis, DataQuality, PeriodType, StatementRecord, StatementType)
from .store import FinStore

# A quarterly result is expected ~every 3 months; allow a reporting+filing lag.
ANNUAL_STALE_DAYS = 400       # no new annual filing in ~13 months → stale
QUARTERLY_STALE_DAYS = 160    # no new quarter in ~5 months → stale


def _today(today=None):
    return today or _dt.date.today()


def _has(stmts: List[StatementRecord], st: StatementType,
         pt: Optional[PeriodType] = None, basis: Optional[Basis] = None) -> bool:
    for s in stmts:
        if s.statement_type != st:
            continue
        if pt and s.period.period_type != pt:
            continue
        if basis and s.period.basis != basis:
            continue
        return True
    return False


def _latest_end(stmts, st, pt=None) -> Optional[str]:
    ends = [s.period.period_end for s in stmts
            if s.statement_type == st and (pt is None or s.period.period_type == pt)]
    return max(ends) if ends else None


def company_completeness(store: FinStore, company_id: str, today=None) -> Dict:
    stmts = store.get_statements(company_id)
    today = _today(today)

    def stale(latest_iso, limit):
        if not latest_iso:
            return None
        age = (today - _dt.date.fromisoformat(latest_iso)).days
        return age > limit

    annual_end = _latest_end(stmts, StatementType.INCOME, PeriodType.ANNUAL)
    q_end = _latest_end(stmts, StatementType.INCOME, PeriodType.QUARTERLY)
    has_income = _has(stmts, StatementType.INCOME)
    has_balance = _has(stmts, StatementType.BALANCE)
    has_cashflow = _has(stmts, StatementType.CASHFLOW)
    # "complete" = all three statements present (for at least one period). A
    # company missing any statement is NEVER reported as complete.
    complete = has_income and has_balance and has_cashflow
    verified = any(s.quality in (DataQuality.VERIFIED_FILING, DataQuality.RELIABLE)
                   for s in stmts)
    return {
        "company_id": company_id,
        "has_income": has_income,
        "has_balance": has_balance,
        "has_cashflow": has_cashflow,
        "has_annual": _has(stmts, StatementType.INCOME, PeriodType.ANNUAL),
        "has_quarterly": _has(stmts, StatementType.INCOME, PeriodType.QUARTERLY),
        "has_consolidated": any(s.period.basis == Basis.CONSOLIDATED for s in stmts),
        "has_standalone": any(s.period.basis == Basis.STANDALONE for s in stmts),
        "statement_count": len(stmts),
        "latest_annual_end": annual_end,
        "latest_quarterly_end": q_end,
        "annual_stale": stale(annual_end, ANNUAL_STALE_DAYS),
        "quarterly_stale": stale(q_end, QUARTERLY_STALE_DAYS),
        "verified": verified,
        "complete": complete,
        "status": ("complete" if complete else ("partial" if stmts else "missing")),
    }


def universe_coverage(store: FinStore, universe_size: Optional[int] = None,
                      today=None) -> Dict:
    companies = store.list_companies()
    n = universe_size if universe_size is not None else len(companies)
    agg = {k: 0 for k in ("with_income", "with_balance", "with_cashflow",
                          "with_annual", "with_quarterly", "with_consolidated",
                          "with_standalone", "verified", "complete", "partial",
                          "missing", "annual_stale", "quarterly_stale")}
    rows = []
    for c in companies:
        r = company_completeness(store, c.internal_id, today=today)
        rows.append(r)
        agg["with_income"] += r["has_income"]
        agg["with_balance"] += r["has_balance"]
        agg["with_cashflow"] += r["has_cashflow"]
        agg["with_annual"] += r["has_annual"]
        agg["with_quarterly"] += r["has_quarterly"]
        agg["with_consolidated"] += r["has_consolidated"]
        agg["with_standalone"] += r["has_standalone"]
        agg["verified"] += bool(r["verified"])
        agg[r["status"]] += 1
        agg["annual_stale"] += bool(r["annual_stale"])
        agg["quarterly_stale"] += bool(r["quarterly_stale"])
    # companies in the universe but not yet in the store are missing, not covered.
    agg["missing"] += max(0, n - len(companies))
    return {"universe_size": n, "companies_in_store": len(companies),
            "counts": agg, "rows": rows}
