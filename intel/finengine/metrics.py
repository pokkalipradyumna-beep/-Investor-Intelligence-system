"""Phase 4 — the shared metric primitive and safe arithmetic.

Every number the engine produces is a `MetricResult`: a value *plus* its full
calculation audit — the formula, the exact inputs used, the period(s), the basis,
the provenance of each input, a transparent data-quality class, and a status.

The arithmetic here NEVER invents, zero-fills, or hides a problem:

  * a missing input  → status NOT_AVAILABLE (value None)
  * a zero / missing / tiny denominator → status INVALID_DENOMINATOR (value None)
  * a non-numeric input → status INVALID_INPUT (value None)

A `MetricResult` with `value is None` is a first-class, explainable outcome — it
is never collapsed to 0. Downstream code checks `.ok` / `.status`, not the value.

Pure standard library. No provider, no network, no frontend.
"""
import dataclasses as _dc
import datetime as _dt
import enum
from typing import Any, Dict, List, Optional


# ─────────────────────────── enumerations ───────────────────────────
class MetricStatus(str, enum.Enum):
    CALCULATED = "CALCULATED"                 # computed from valid inputs
    NOT_AVAILABLE = "NOT_AVAILABLE"           # a required input was missing (None)
    INVALID_DENOMINATOR = "INVALID_DENOMINATOR"   # denominator 0 / missing / tiny
    INVALID_INPUT = "INVALID_INPUT"           # an input was the wrong type
    INSUFFICIENT_PERIODS = "INSUFFICIENT_PERIODS"  # not enough comparable periods
    INCOMPATIBLE_PERIODS = "INCOMPATIBLE_PERIODS"  # periods not comparable (basis/type)
    STALE_MARKET_DATA = "STALE_MARKET_DATA"   # computed, but a market input is stale
    NOT_APPLICABLE = "NOT_APPLICABLE"         # metric not applicable to this company


class MetricKind(str, enum.Enum):
    """Brief §6: distinguish calculated / reported / (future) estimated."""
    CALCULATED = "CALCULATED"                 # the engine derived it from statements
    REPORTED = "REPORTED"                     # taken verbatim from a provider/filing
    ESTIMATED = "ESTIMATED"                   # NOT USED in this phase (no invention)


# Re-export the store's quality ladder so the engine speaks the same language,
# with a defined ordering so we can take the *worst* quality across inputs.
from intel.finstore.model import DataQuality  # noqa: E402

_QUALITY_RANK = {
    DataQuality.VERIFIED_FILING: 4,
    DataQuality.RELIABLE: 3,
    DataQuality.SUPPLEMENTARY: 2,
    DataQuality.UNVERIFIED: 1,
    DataQuality.REJECTED: 0,
}


def worst_quality(qualities: List[DataQuality]) -> DataQuality:
    """A derived metric is only as trustworthy as its weakest input."""
    present = [q for q in qualities if q is not None]
    if not present:
        return DataQuality.UNVERIFIED
    return min(present, key=lambda q: _QUALITY_RANK.get(q, 1))


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


# ─────────────────────────── the metric record ───────────────────────────
@_dc.dataclass
class MetricResult:
    name: str
    value: Optional[float] = None
    unit: str = ""                            # "%", "x", "₹ crore", "₹", "ratio", ...
    status: MetricStatus = MetricStatus.NOT_AVAILABLE
    kind: MetricKind = MetricKind.CALCULATED
    methodology: str = ""                     # the formula, in words
    inputs: Dict[str, Any] = _dc.field(default_factory=dict)  # exact values used
    periods: List[str] = _dc.field(default_factory=list)      # period_end(s) used
    basis: Optional[str] = None               # standalone/consolidated/unknown
    data_quality: DataQuality = DataQuality.UNVERIFIED
    provenance: List[Dict[str, Any]] = _dc.field(default_factory=list)
    notes: List[str] = _dc.field(default_factory=list)
    computed_at: str = _dc.field(default_factory=_now)

    @property
    def ok(self) -> bool:
        """A usable number is present. STALE_MARKET_DATA is 'ok but flagged'."""
        return self.value is not None and self.status in (
            MetricStatus.CALCULATED, MetricStatus.STALE_MARKET_DATA)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name, "value": self.value, "unit": self.unit,
            "status": self.status.value, "kind": self.kind.value,
            "methodology": self.methodology, "inputs": self.inputs,
            "periods": self.periods, "basis": self.basis,
            "data_quality": self.data_quality.value,
            "provenance": self.provenance, "notes": self.notes,
            "computed_at": self.computed_at,
        }


def na(name: str, unit: str, methodology: str,
       status: MetricStatus = MetricStatus.NOT_AVAILABLE,
       inputs: Optional[Dict[str, Any]] = None,
       notes: Optional[List[str]] = None,
       data_quality: DataQuality = DataQuality.UNVERIFIED,
       kind: MetricKind = MetricKind.CALCULATED) -> MetricResult:
    """Build an explicit 'no value' result — the honest alternative to zero."""
    return MetricResult(name=name, value=None, unit=unit, status=status,
                        methodology=methodology, inputs=inputs or {},
                        notes=notes or [], data_quality=data_quality, kind=kind)


# ─────────────────────────── safe arithmetic ───────────────────────────
_EPS = 1e-9


def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def safe_ratio(name: str, numerator: Optional[float], denominator: Optional[float],
               *, unit: str, methodology: str, inputs: Dict[str, Any],
               pct: bool = False, data_quality: DataQuality = DataQuality.UNVERIFIED,
               provenance: Optional[List[Dict[str, Any]]] = None,
               periods: Optional[List[str]] = None, basis: Optional[str] = None,
               notes: Optional[List[str]] = None) -> MetricResult:
    """num / denom, with every failure mode made explicit. `pct` multiplies by 100.

    Missing input  → NOT_AVAILABLE. Non-numeric → INVALID_INPUT.
    denom 0/|denom|<eps → INVALID_DENOMINATOR (the brief's "invalid denominator").
    """
    base = dict(name=name, unit=unit, methodology=methodology, inputs=inputs,
                data_quality=data_quality, provenance=provenance or [],
                periods=periods or [], basis=basis, notes=list(notes or []))
    if numerator is None or denominator is None:
        return MetricResult(status=MetricStatus.NOT_AVAILABLE, value=None, **base)
    if not _is_num(numerator) or not _is_num(denominator):
        return MetricResult(status=MetricStatus.INVALID_INPUT, value=None, **base)
    if abs(denominator) < _EPS:
        r = MetricResult(status=MetricStatus.INVALID_DENOMINATOR, value=None, **base)
        r.notes.append("denominator is zero or negligible — ratio undefined")
        return r
    val = (numerator / denominator) * (100.0 if pct else 1.0)
    return MetricResult(status=MetricStatus.CALCULATED, value=round(val, 4), **base)


def safe_growth(name: str, current: Optional[float], prior: Optional[float],
                *, methodology: str, inputs: Dict[str, Any],
                data_quality: DataQuality = DataQuality.UNVERIFIED,
                provenance: Optional[List[Dict[str, Any]]] = None,
                periods: Optional[List[str]] = None, basis: Optional[str] = None
                ) -> MetricResult:
    """Period-over-period growth %, = (current - prior) / |prior| * 100.

    Uses |prior| so the sign of growth is meaningful when the base is negative,
    and FLAGS a sign change (loss→profit etc.) because a plain % is misleading
    there. A zero/negligible base → INVALID_DENOMINATOR (never divide-by-zero).
    """
    base = dict(name=name, unit="%", methodology=methodology, inputs=inputs,
                data_quality=data_quality, provenance=provenance or [],
                periods=periods or [], basis=basis, notes=[])
    if current is None or prior is None:
        return MetricResult(status=MetricStatus.NOT_AVAILABLE, value=None, **base)
    if not _is_num(current) or not _is_num(prior):
        return MetricResult(status=MetricStatus.INVALID_INPUT, value=None, **base)
    if abs(prior) < _EPS:
        r = MetricResult(status=MetricStatus.INVALID_DENOMINATOR, value=None, **base)
        r.notes.append("base period is zero — growth % is undefined")
        return r
    val = (current - prior) / abs(prior) * 100.0
    r = MetricResult(status=MetricStatus.CALCULATED, value=round(val, 4), **base)
    if (current < 0) != (prior < 0):
        r.notes.append("sign change between periods — growth %% is directional only "
                       "(from %s to %s)" % (prior, current))
    if prior < 0:
        r.notes.append("base period is negative — interpret growth %% with care")
    return r


def safe_cagr(name: str, latest: Optional[float], earliest: Optional[float],
              years: Optional[float], *, methodology: str, inputs: Dict[str, Any],
              data_quality: DataQuality = DataQuality.UNVERIFIED,
              provenance: Optional[List[Dict[str, Any]]] = None,
              periods: Optional[List[str]] = None, basis: Optional[str] = None
              ) -> MetricResult:
    """Compound annual growth rate over `years`.

    CAGR is only meaningful for strictly positive start and end values; if either
    end is <= 0 it is NOT mathematically defined (fractional power of a negative,
    or a meaningless rate), so we FLAG it rather than emit a fake number — the
    brief forbids calculating through negatives silently.
    """
    base = dict(name=name, unit="%", methodology=methodology, inputs=inputs,
                data_quality=data_quality, provenance=provenance or [],
                periods=periods or [], basis=basis, notes=[])
    if latest is None or earliest is None or years is None:
        return MetricResult(status=MetricStatus.NOT_AVAILABLE, value=None, **base)
    if not (_is_num(latest) and _is_num(earliest) and _is_num(years)):
        return MetricResult(status=MetricStatus.INVALID_INPUT, value=None, **base)
    if years < _EPS:
        r = MetricResult(status=MetricStatus.INVALID_DENOMINATOR, value=None, **base)
        r.notes.append("period span is zero — CAGR undefined")
        return r
    if earliest <= 0 or latest <= 0:
        r = MetricResult(status=MetricStatus.INVALID_INPUT, value=None, **base)
        r.notes.append("CAGR undefined when start or end value is non-positive "
                       "(start=%s, end=%s)" % (earliest, latest))
        return r
    val = ((latest / earliest) ** (1.0 / years) - 1.0) * 100.0
    return MetricResult(status=MetricStatus.CALCULATED, value=round(val, 4), **base)


def reported(name: str, value: Optional[float], *, unit: str, source: str,
             data_quality: DataQuality = DataQuality.SUPPLEMENTARY,
             provenance: Optional[List[Dict[str, Any]]] = None,
             periods: Optional[List[str]] = None,
             notes: Optional[List[str]] = None) -> MetricResult:
    """A number taken verbatim from a provider/filing (brief §6: REPORTED, kept
    separate from CALCULATED and only ever a cross-check)."""
    status = MetricStatus.CALCULATED if value is not None else MetricStatus.NOT_AVAILABLE
    return MetricResult(name=name, value=value, unit=unit, status=status,
                        kind=MetricKind.REPORTED,
                        methodology="reported as-is by %s (not recomputed)" % source,
                        inputs={"reported": value}, periods=periods or [],
                        data_quality=data_quality, provenance=provenance or [],
                        notes=notes or [])
