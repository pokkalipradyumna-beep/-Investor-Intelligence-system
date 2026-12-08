"""Phase 4 — provider-independent read layer over Phase 3 statements.

The calculation modules depend ONLY on this layer, never on a FinStore
implementation or a provider. Given a company's normalised `StatementRecord`s it:

  * selects, per (statement_type, period_end, period_type, basis), the single
    record the engine should use (deterministic, documented tie-breaks);
  * follows restatement chains to the latest corrected figure;
  * exposes ordered annual / quarterly period series on one basis;
  * pairs year-over-year periods that are genuinely comparable;
  * reads a canonical line-item value together with its provenance and quality,
    so every number downstream is traceable.

It reads; it never mutates the store and never fabricates a value.
"""
import datetime as _dt
from typing import Any, Dict, List, Optional, Tuple

from intel.finstore.model import (Basis, DataQuality, PeriodType, StatementRecord,
                                   StatementType)

# Preference order when the same (type, period, basis) exists from >1 source.
_QUALITY_RANK = {
    DataQuality.VERIFIED_FILING: 4, DataQuality.RELIABLE: 3,
    DataQuality.SUPPLEMENTARY: 2, DataQuality.UNVERIFIED: 1, DataQuality.REJECTED: 0,
}


def _iso(d: str) -> Optional[_dt.date]:
    try:
        return _dt.date.fromisoformat(d)
    except (TypeError, ValueError):
        return None


class CompanyFinancials:
    """A read-only, provider-independent view of one company's statements.

    `basis_preference` decides which basis the engine analyses when a company
    reports both: consolidated first (it reflects the whole group) is the Indian
    norm, but this is explicit and overridable — never silently mixed.
    """

    def __init__(self, company_id: str, statements: List[StatementRecord],
                 basis_preference: Tuple[Basis, ...] = (
                     Basis.CONSOLIDATED, Basis.STANDALONE, Basis.UNKNOWN)):
        self.company_id = company_id
        self._all = [s for s in statements if s.company_id == company_id]
        self.basis_preference = basis_preference
        self._selected = self._select(self._all)

    # ── selection ──────────────────────────────────────────────────────────
    @staticmethod
    def _rank(rec: StatementRecord):
        """Higher is better: quality, then restatement (a correction supersedes
        the original), then most recent ingestion as a final tie-break."""
        q = _QUALITY_RANK.get(rec.quality, 1)
        is_restatement = 1 if rec.restated_of else 0
        ing = (rec.provenance.ingestion_date if rec.provenance else None) or ""
        return (q, is_restatement, ing)

    def _select(self, records: List[StatementRecord]
                ) -> Dict[Tuple[str, str, str, str], StatementRecord]:
        """One record per (type, period_end, period_type, basis). A restatement of
        an identity outranks its original (see `_rank`), so the latest corrected
        figure is analysed; the original stays traceable via `restated_of` and is
        still present in `self._all`. REJECTED records are never selected."""
        best: Dict[Tuple[str, str, str, str], StatementRecord] = {}
        for r in records:
            if r.quality == DataQuality.REJECTED:
                continue
            key = (r.statement_type.value, r.period.period_end,
                   r.period.period_type.value, r.period.basis.value)
            cur = best.get(key)
            if cur is None or self._rank(r) > self._rank(cur):
                best[key] = r
        return best

    # ── basis resolution ─────────────────────────────────────────────────────
    def basis_in_use(self, period_type: PeriodType) -> Optional[Basis]:
        """The single basis the engine will analyse for this period type: the first
        in `basis_preference` that actually has data. Analysis never mixes bases."""
        available = {b.period.basis for b in self._selected.values()
                     if b.period.period_type == period_type}
        for pref in self.basis_preference:
            if pref in available:
                return pref
        return next(iter(available), None)

    # ── period series ─────────────────────────────────────────────────────────
    def series(self, statement_type: StatementType, period_type: PeriodType,
               basis: Optional[Basis] = None) -> List[StatementRecord]:
        """Statements of one type on ONE basis, oldest → newest by period_end."""
        if basis is None:
            basis = self.basis_in_use(period_type)
        out = [r for r in self._selected.values()
               if r.statement_type == statement_type
               and r.period.period_type == period_type
               and (basis is None or r.period.basis == basis)]
        out.sort(key=lambda r: _iso(r.period.period_end) or _dt.date.min)
        return out

    def latest(self, statement_type: StatementType, period_type: PeriodType,
               basis: Optional[Basis] = None) -> Optional[StatementRecord]:
        s = self.series(statement_type, period_type, basis)
        return s[-1] if s else None

    def yoy_pair(self, statement_type: StatementType, period_type: PeriodType,
                 basis: Optional[Basis] = None
                 ) -> Optional[Tuple[StatementRecord, StatementRecord]]:
        """(prior_year, latest) for the most recent period that has a genuine
        year-earlier comparable (≈365 days back, within tolerance). Returns None if
        no comparable prior exists — never compares incompatible periods."""
        s = self.series(statement_type, period_type, basis)
        if len(s) < 2:
            return None
        latest = s[-1]
        le = _iso(latest.period.period_end)
        if le is None:
            return None
        tol = 45  # days of slack around a 1-year gap (fiscal-end drift, 52/53-wk)
        for prior in reversed(s[:-1]):
            pe = _iso(prior.period.period_end)
            if pe is None:
                continue
            gap = (le - pe).days
            if abs(gap - 365) <= tol:
                return prior, latest
        return None

    # ── value access (with provenance) ─────────────────────────────────────────
    def value(self, rec: Optional[StatementRecord], key: str
              ) -> Tuple[Optional[float], Dict[str, Any], DataQuality]:
        """Canonical line-item value + a provenance stub + the record's quality.
        Returns (None, {...}, quality) when absent — never zero."""
        if rec is None:
            return None, {}, DataQuality.UNVERIFIED
        li = rec.line_items.get(key)
        val = li.value if (li is not None and isinstance(li.value, (int, float))
                           and not isinstance(li.value, bool)) else None
        prov = self.provenance_of(rec)
        return val, prov, rec.quality

    @staticmethod
    def provenance_of(rec: StatementRecord) -> Dict[str, Any]:
        p = rec.provenance
        return {
            "provider": (p.provider if p else None),
            "statement": rec.statement_type.value,
            "period_end": rec.period.period_end,
            "period_type": rec.period.period_type.value,
            "basis": rec.period.basis.value,
            "quality": rec.quality.value,
            "restated_of": rec.restated_of,
            "filing_date": (p.filing_date if p else None),
            "source_url": (p.source_url if p else None),
        }

    def has_restatements(self) -> bool:
        return any(r.restated_of for r in self._all)


def from_store(store, company_id: str, **kw) -> CompanyFinancials:
    """Build the view from any FinStore implementation (provider-independent)."""
    return CompanyFinancials(company_id, store.get_statements(company_id), **kw)
