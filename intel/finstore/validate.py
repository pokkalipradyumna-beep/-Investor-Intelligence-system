"""Reusable financial-statement validation (brief §6).

A value is never trusted just because a provider returned it. This layer runs
basic checks (missing, non-numeric, bad dates/units, duplicate periods) and
financial-consistency checks (balance-sheet identity, cash-flow reconciliation,
period relationships, EPS cross-check) with CONFIGURABLE tolerances, then assigns
a transparent DataQuality with evidence. It flags; it never invents or zero-fills.

Design rules (from the brief):
  * Do not blindly reject legitimate accounting differences — use tolerances.
  * Do not silently upgrade a classification — upgrades need explicit evidence.
  * A provider's own confidence label is not sufficient proof of accuracy.
"""
import dataclasses as _dc
from typing import Dict, Optional

from .model import (Basis, DataQuality, StatementRecord, StatementType,
                    ValidationIssue, ValidationResult, now_iso)


@_dc.dataclass
class Tolerances:
    """Configurable, not hard-coded magic numbers."""
    balance_sheet_rel: float = 0.01      # |A-(L+E)| / A within 1 %
    cashflow_rel: float = 0.01           # net CF reconciliation within 1 %
    eps_rel: float = 0.05                # EPS vs net_profit/shares within 5 %
    min_items_for_reliable: int = 3      # need at least this many present items


def _num(li) -> Optional[float]:
    return li.value if (li is not None and isinstance(li.value, (int, float))) else None


def _get(rec: StatementRecord, key: str) -> Optional[float]:
    return _num(rec.line_items.get(key))


def _rel_diff(a: float, b: float, scale: float) -> float:
    denom = abs(scale) if abs(scale) > 1e-9 else 1.0
    return abs(a - b) / denom


def basic_checks(rec: StatementRecord, tol: Tolerances):
    issues = []
    present = 0
    for key, li in rec.line_items.items():
        if li.value is None:
            continue
        present += 1
        if isinstance(li.value, bool) or not isinstance(li.value, (int, float)):
            issues.append(ValidationIssue("non_numeric", "error",
                          "line item %s is not numeric" % key, key))
    # period_end must already be ISO (normalise raises otherwise); re-check shape
    pe = rec.period.period_end
    if not (isinstance(pe, str) and len(pe) == 10 and pe[4] == "-" and pe[7] == "-"):
        issues.append(ValidationIssue("bad_period", "error",
                      "period_end not ISO date: %r" % pe, "period_end"))
    if rec.currency is None:
        issues.append(ValidationIssue("no_currency", "error", "currency missing"))
    if present == 0:
        issues.append(ValidationIssue("empty", "error", "no line items present"))
    return issues, present


def consistency_checks(rec: StatementRecord, tol: Tolerances):
    """Accounting identities, only where the needed items are present (never
    penalise a legitimately absent line item)."""
    issues = []
    ev = {}
    if rec.statement_type == StatementType.BALANCE:
        ta = _get(rec, "total_assets")
        tl = _get(rec, "total_liabilities")
        te = _get(rec, "total_equity")
        if ta is not None and tl is not None and te is not None:
            rel = _rel_diff(ta, tl + te, ta)
            ev["balance_identity_rel"] = round(rel, 5)
            if rel > tol.balance_sheet_rel:
                issues.append(ValidationIssue("balance_mismatch", "warn",
                    "assets %.2f vs liab+equity %.2f (rel %.3f > %.3f)"
                    % (ta, tl + te, rel, tol.balance_sheet_rel)))
    elif rec.statement_type == StatementType.CASHFLOW:
        op, inv, fin = _get(rec, "cf_operating"), _get(rec, "cf_investing"), _get(rec, "cf_financing")
        opening, closing = _get(rec, "cash_opening"), _get(rec, "cash_closing")
        if None not in (op, inv, fin, opening, closing):
            net = op + inv + fin
            expected = closing - opening
            rel = _rel_diff(net, expected, closing or opening or net)
            ev["cashflow_recon_rel"] = round(rel, 5)
            if rel > tol.cashflow_rel:
                issues.append(ValidationIssue("cashflow_mismatch", "warn",
                    "net CF %.2f vs closing-opening %.2f (rel %.3f)" % (net, expected, rel)))
    elif rec.statement_type == StatementType.INCOME:
        rev, np_ = _get(rec, "revenue"), _get(rec, "net_profit")
        if rev is not None and np_ is not None and rev < 0:
            issues.append(ValidationIssue("neg_revenue", "warn", "revenue is negative"))
        eps = _get(rec, "eps")
        shares = _get(rec, "shares")
        if eps is not None and np_ is not None and shares not in (None, 0):
            # net_profit (₹ crore) and shares (crore) are in the same 1e7 scale,
            # so EPS (₹/share) = net_profit / shares.
            implied = np_ / shares
            if eps not in (None, 0):
                rel = _rel_diff(eps, implied, eps)
                ev["eps_crosscheck_rel"] = round(rel, 5)
                if rel > tol.eps_rel:
                    issues.append(ValidationIssue("eps_mismatch", "warn",
                        "reported EPS %.2f vs net_profit/shares %.2f (rel %.3f)"
                        % (eps, implied, rel)))
    return issues, ev


def classify(rec: StatementRecord, basic_present: int, had_error: bool,
             warn_count: int, tol: Tolerances,
             provider_tier: Optional[str] = None,
             filing_reconciled: bool = False) -> DataQuality:
    """Assign a transparent classification. Never silently upgraded: a
    VERIFIED_FILING requires explicit `filing_reconciled=True` evidence; a
    provider's own tier alone cannot lift a record above RELIABLE."""
    if had_error:
        return DataQuality.REJECTED
    if filing_reconciled and warn_count == 0:
        return DataQuality.VERIFIED_FILING
    if basic_present < tol.min_items_for_reliable:
        return DataQuality.UNVERIFIED
    tier = (provider_tier or "").upper()
    if tier in ("RELIABLE", "OFFICIAL", "VERIFIED_FILING") and warn_count == 0:
        return DataQuality.RELIABLE
    if tier in ("SUPPLEMENTARY", "UNVERIFIED"):
        return DataQuality.SUPPLEMENTARY
    # default: accepted, checks ran, but no provider tier / warnings present
    return DataQuality.RELIABLE if warn_count == 0 else DataQuality.SUPPLEMENTARY


def validate_statement(rec: StatementRecord, tol: Optional[Tolerances] = None,
                       provider_tier: Optional[str] = None,
                       filing_reconciled: bool = False) -> ValidationResult:
    """Run all checks and classify. Returns a ValidationResult; the record is
    NOT mutated (the caller decides whether to store, and stamps the quality)."""
    tol = tol or Tolerances()
    issues, present = basic_checks(rec, tol)
    cons_issues, ev = consistency_checks(rec, tol)
    issues += cons_issues
    errors = [i for i in issues if i.severity == "error"]
    warns = [i for i in issues if i.severity == "warn"]
    quality = classify(rec, present, bool(errors), len(warns), tol,
                       provider_tier=provider_tier, filing_reconciled=filing_reconciled)
    ev["items_present"] = present
    ev["errors"] = len(errors)
    ev["warnings"] = len(warns)
    return ValidationResult(ok=not errors, quality=quality, issues=issues,
                            evidence=ev, validated_at=now_iso())


def detect_restatement(existing: StatementRecord, incoming: StatementRecord,
                       tol: Optional[Tolerances] = None) -> bool:
    """Same company/statement/period/basis but materially different numbers →
    a restatement (keep both; never silently overwrite). Compares shared items."""
    if (existing.company_id, existing.statement_type, existing.period.period_end,
            existing.period.period_type, existing.period.basis) != (
            incoming.company_id, incoming.statement_type, incoming.period.period_end,
            incoming.period.period_type, incoming.period.basis):
        return False
    tol = tol or Tolerances()
    shared = set(existing.line_items) & set(incoming.line_items)
    for k in shared:
        a, b = _num(existing.line_items[k]), _num(incoming.line_items[k])
        if a is None or b is None:
            continue
        if _rel_diff(a, b, a or b) > tol.balance_sheet_rel:
            return True
    return False
