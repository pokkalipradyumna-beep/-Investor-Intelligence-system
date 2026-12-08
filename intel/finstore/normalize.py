"""Normalisation boundary (brief §5): units, currencies, periods, provenance.

Turns provider-neutral inputs into canonical model objects WITHOUT inventing
anything. The original reported label and value are preserved on every LineItem
so a normalised record is always traceable back to what the provider actually
sent. Normalisation never fills a missing value; it only converts the scale and
tags provenance.
"""
import datetime as _dt
from typing import Any, Dict, Optional

from . import PARSER_VERSION
from .model import (Basis, Currency, LineItem, PeriodType, Provenance,
                    ReportingPeriod, StatementRecord, StatementType, Unit, now_iso)

# Scale of each unit relative to 1 (absolute rupees). Canonical store unit = crore.
_UNIT_FACTOR = {
    Unit.ABSOLUTE: 1.0,
    Unit.THOUSAND: 1e3,
    Unit.LAKH: 1e5,
    Unit.MILLION: 1e6,
    Unit.CRORE: 1e7,
    Unit.BILLION: 1e9,
}
CANONICAL_UNIT = Unit.CRORE


def to_canonical_unit(value: Optional[float], src: Unit,
                      dst: Unit = CANONICAL_UNIT) -> Optional[float]:
    """Convert a monetary value between units. None stays None (never zero)."""
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("non-numeric monetary value: %r" % (value,))
    factor = _UNIT_FACTOR[src] / _UNIT_FACTOR[dst]
    return round(value * factor, 4)


def parse_unit(text: Optional[str]) -> Unit:
    t = (text or "").strip().lower()
    for u in Unit:
        if u.value == t:
            return u
    if t in ("cr", "crores", "inr crore", "rs crore"):
        return Unit.CRORE
    if t in ("mn", "mln"):
        return Unit.MILLION
    if t in ("bn",):
        return Unit.BILLION
    return Unit.ABSOLUTE


def parse_period_end(text: str) -> str:
    """Accept ISO (YYYY-MM-DD) or YYYY-MM; return an ISO date. Raises on garbage
    so an invalid date is rejected upstream rather than silently stored."""
    t = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%d-%m-%Y", "%b %Y", "%B %Y"):
        try:
            d = _dt.datetime.strptime(t, fmt).date()
            return d.isoformat()
        except ValueError:
            continue
    raise ValueError("unparseable period_end: %r" % (text,))


def make_provenance(provider: str, endpoint: str, retrieval_date: Optional[str] = None,
                    filing_date: Optional[str] = None, source_url: Optional[str] = None,
                    validated: bool = False) -> Provenance:
    return Provenance(
        provider=provider, endpoint=endpoint,
        filing_date=filing_date,
        retrieval_date=retrieval_date or now_iso(),
        ingestion_date=now_iso(),
        validation_date=now_iso() if validated else None,
        parser_version=PARSER_VERSION, source_url=source_url,
    )


def line_item(key: str, reported_value: Optional[float], src_unit: Unit,
              reported_label: Optional[str] = None,
              currency: Currency = Currency.INR) -> LineItem:
    """Build a normalised LineItem, preserving the reported label + value."""
    norm = to_canonical_unit(reported_value, src_unit, CANONICAL_UNIT)
    return LineItem(key=key, value=norm, unit=CANONICAL_UNIT, currency=currency,
                    reported_label=reported_label, reported_value=reported_value)


def normalise_statement(company_id: str, statement_type: StatementType,
                        period_end: str, period_type: PeriodType, basis: Basis,
                        reported_items: Dict[str, Any], src_unit: Unit,
                        provenance: Provenance,
                        currency: Currency = Currency.INR) -> StatementRecord:
    """Build a canonical StatementRecord from a provider's reported line items.

    `reported_items`: {canonical_key: reported_value|None|{"value":..,"label":..}}.
    Missing keys/None stay None. Values are converted to the canonical unit.
    The period_end is re-parsed to ISO (raises on an invalid date).
    """
    iso_end = parse_period_end(period_end)
    items: Dict[str, LineItem] = {}
    for key, raw in reported_items.items():
        if isinstance(raw, dict):
            items[key] = line_item(key, raw.get("value"), src_unit,
                                    reported_label=raw.get("label"), currency=currency)
        else:
            items[key] = line_item(key, raw, src_unit, currency=currency)
    period = ReportingPeriod(period_end=iso_end, period_type=period_type, basis=basis)
    return StatementRecord(
        company_id=company_id, statement_type=statement_type, period=period,
        currency=currency, unit=CANONICAL_UNIT, line_items=items,
        provenance=provenance,
    )
