"""Canonical financial data model (Phase 3).

Provider-independent dataclasses + enums. Every monetary value carries its unit
and currency; every record carries full provenance and the FIVE distinct dates
the brief requires (they are never interchangeable):

  reporting_date  — the financial reporting date (period end).
  filing_date     — when the company/exchange published the filing.
  retrieval_date  — when a provider returned the data to us.
  ingestion_date  — when we accepted it into our store.
  validation_date — when we last validated it.

Nothing here invents or zero-fills: a missing value is `None`, always.
"""
import dataclasses as _dc
import datetime as _dt
import enum
from typing import Any, Dict, List, Optional


# ─────────────────────────── enumerations ───────────────────────────
class Exchange(str, enum.Enum):
    NSE = "NSE"
    BSE = "BSE"
    OTHER = "OTHER"


class StatementType(str, enum.Enum):
    INCOME = "income"
    BALANCE = "balance"
    CASHFLOW = "cashflow"


class PeriodType(str, enum.Enum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"


class Basis(str, enum.Enum):
    STANDALONE = "standalone"
    CONSOLIDATED = "consolidated"
    UNKNOWN = "unknown"          # provider did not specify — never guessed


class Currency(str, enum.Enum):
    INR = "INR"


class Unit(str, enum.Enum):
    ABSOLUTE = "absolute"
    THOUSAND = "thousand"
    LAKH = "lakh"
    MILLION = "million"
    CRORE = "crore"
    BILLION = "billion"


class DataQuality(str, enum.Enum):
    """Transparent classification (brief §6). Never silently upgraded."""
    VERIFIED_FILING = "VERIFIED_FILING"   # reconciles against the official filing
    RELIABLE = "RELIABLE"                 # curated/official provider, passes checks
    SUPPLEMENTARY = "SUPPLEMENTARY"       # secondary provider, unverified figure
    UNVERIFIED = "UNVERIFIED"             # accepted but no validation evidence yet
    REJECTED = "REJECTED"                 # failed a hard validation rule


class JobStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"


# ─────────────────────────── identity ───────────────────────────
@_dc.dataclass
class Company:
    internal_id: str                      # our stable id (never a provider's)
    name: str
    isin: Optional[str] = None            # cross-provider key, but not guaranteed
    nse_symbol: Optional[str] = None
    bse_code: Optional[str] = None
    exchange: Exchange = Exchange.NSE
    sector: Optional[str] = None
    industry: Optional[str] = None
    active: bool = True
    listing_meta: Dict[str, Any] = _dc.field(default_factory=dict)


@_dc.dataclass
class ProviderIdentifier:
    """How one provider names a company (so different symbols never create dupes)."""
    internal_id: str
    provider: str
    provider_symbol: Optional[str] = None
    provider_isin: Optional[str] = None
    extra: Dict[str, Any] = _dc.field(default_factory=dict)


# ─────────────────────────── provenance ───────────────────────────
@_dc.dataclass
class Provenance:
    provider: str
    endpoint: Optional[str] = None            # data category / endpoint used
    filing_date: Optional[str] = None         # ISO date, when published (if known)
    retrieval_date: Optional[str] = None      # ISO datetime, provider returned it
    ingestion_date: Optional[str] = None      # ISO datetime, we accepted it
    validation_date: Optional[str] = None     # ISO datetime, last validated
    parser_version: Optional[str] = None
    source_url: Optional[str] = None


@_dc.dataclass
class RawResponse:
    """Original provider payload, preserved before any normalisation (brief §5)."""
    provider: str
    endpoint: str
    company_ref: str                          # the id/symbol/isin we asked with
    http_status: Optional[int]
    body: Any                                 # the untouched response
    retrieval_date: str
    period_hint: Optional[str] = None
    parser_version: Optional[str] = None
    meta: Dict[str, Any] = _dc.field(default_factory=dict)


# ─────────────────────────── periods & statements ───────────────────────────
@_dc.dataclass
class ReportingPeriod:
    period_end: str                           # ISO date — the reporting_date
    period_type: PeriodType
    basis: Basis = Basis.UNKNOWN
    fiscal_year: Optional[int] = None
    fiscal_quarter: Optional[int] = None      # 1..4 for quarterly


@_dc.dataclass
class LineItem:
    key: str                                  # canonical key, e.g. "revenue"
    value: Optional[float]                    # None = missing; never zero-filled
    unit: Unit = Unit.CRORE
    currency: Currency = Currency.INR
    reported_label: Optional[str] = None      # the provider's own label, preserved
    reported_value: Optional[float] = None    # pre-normalisation value, preserved


@_dc.dataclass
class StatementRecord:
    company_id: str
    statement_type: StatementType
    period: ReportingPeriod
    currency: Currency = Currency.INR
    unit: Unit = Unit.CRORE
    line_items: Dict[str, LineItem] = _dc.field(default_factory=dict)
    provenance: Optional[Provenance] = None
    quality: DataQuality = DataQuality.UNVERIFIED
    validation_status: Optional[str] = None
    restated_of: Optional[str] = None         # id of the filing this restates
    record_id: Optional[str] = None

    def dedupe_key(self) -> str:
        """Identity for duplicate detection: a provider may supply the same
        (company, statement, period_end, period_type, basis) more than once."""
        return "|".join([
            self.company_id, self.statement_type.value,
            self.period.period_end, self.period.period_type.value,
            self.period.basis.value,
            (self.provenance.provider if self.provenance else "?"),
        ])


@_dc.dataclass
class ShareholdingRecord:
    company_id: str
    period_end: str
    promoters: Optional[float] = None
    fii: Optional[float] = None
    dii: Optional[float] = None
    public: Optional[float] = None
    government: Optional[float] = None
    promoter_pledge: Optional[float] = None
    provenance: Optional[Provenance] = None
    quality: DataQuality = DataQuality.UNVERIFIED


@_dc.dataclass
class CorporateAction:
    company_id: str
    action_type: str                          # dividend|split|bonus|rights|buyback|merger|other
    ex_date: Optional[str] = None
    amount: Optional[float] = None
    ratio: Optional[str] = None
    details: Optional[str] = None
    provenance: Optional[Provenance] = None


@_dc.dataclass
class ProviderRatio:
    """A ratio the PROVIDER computed — kept separate, only ever a cross-check."""
    company_id: str
    metric: str                               # pe|pb|roe|roce|roa|ev_ebitda|...
    company_value: Optional[float]
    sector_value: Optional[float] = None
    period_end: Optional[str] = None
    provenance: Optional[Provenance] = None


# ─────────────────────────── validation / jobs ───────────────────────────
@_dc.dataclass
class ValidationIssue:
    code: str
    severity: str                             # "error" (reject) | "warn" | "info"
    message: str
    field: Optional[str] = None


@_dc.dataclass
class ValidationResult:
    ok: bool                                  # False if any hard error
    quality: DataQuality
    issues: List[ValidationIssue] = _dc.field(default_factory=list)
    evidence: Dict[str, Any] = _dc.field(default_factory=dict)
    validated_at: Optional[str] = None


@_dc.dataclass
class IngestionJob:
    job_id: str
    kind: str                                 # full|annual|quarterly|shareholding|corp_action|backfill|single|batch
    status: JobStatus = JobStatus.PENDING
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    companies_processed: int = 0
    records_received: int = 0
    records_accepted: int = 0
    records_rejected: int = 0
    failures: List[Dict[str, Any]] = _dc.field(default_factory=list)
    provider: Optional[str] = None

    def note_failure(self, company_ref: str, reason: str) -> None:
        self.failures.append({"company": company_ref, "reason": reason})


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()
