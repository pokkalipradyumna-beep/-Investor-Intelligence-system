"""The common provider interface (brief §2 — provider independence).

Every provider (Upstox, DalalOS, EODHD, a filings parser, …) implements this
ONE interface and returns RawResponse objects. The ingestion layer and the
fundamental engine never import a concrete provider — they depend only on this
abstraction, so a provider can be replaced without touching the database,
calculations, sector models, Company Research UI or screener logic.

A provider declares its CAPABILITIES (which data categories it can supply) so the
ingestion layer can skip categories a provider does not offer — instead of
assuming every provider supplies everything (it never does).
"""
import abc
import enum
from typing import List, Optional

from ..model import RawResponse


class Capability(str, enum.Enum):
    PROFILE = "profile"
    INCOME_STATEMENT = "income_statement"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"
    SHAREHOLDING = "shareholding"
    CORPORATE_ACTIONS = "corporate_actions"
    PROVIDER_RATIOS = "provider_ratios"
    PRICES = "prices"                     # market data — licensed separately


class ProviderError(Exception):
    def __init__(self, code: str, message: str, http: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http = http


class FinancialDataProvider(abc.ABC):
    """Common interface. Methods return a RawResponse (never a parsed figure):
    normalisation happens in the ingestion layer, not in the adapter, so the raw
    payload is always preserved first. `company_ref` is whatever identifier this
    provider needs (ISIN, symbol, …) — the caller resolves it via identifier maps.
    """

    #: short, stable name stored in provenance, e.g. "upstox", "dalalos".
    name: str = "base"

    @abc.abstractmethod
    def capabilities(self) -> List[Capability]:
        """Which data categories this provider can supply. Never claim more than
        the provider's own documentation verifies."""

    def supports(self, cap: Capability) -> bool:
        return cap in self.capabilities()

    # Each fetch_* is OPTIONAL to implement; the default raises so the ingestion
    # layer records an explicit "unsupported" rather than silently skipping.
    def fetch_profile(self, company_ref: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: profile not supported" % self.name)

    def fetch_income_statement(self, company_ref: str, period_type: str,
                               basis: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: income statement not supported" % self.name)

    def fetch_balance_sheet(self, company_ref: str, basis: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: balance sheet not supported" % self.name)

    def fetch_cash_flow(self, company_ref: str, basis: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: cash flow not supported" % self.name)

    def fetch_shareholding(self, company_ref: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: shareholding not supported" % self.name)

    def fetch_corporate_actions(self, company_ref: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: corporate actions not supported" % self.name)

    def fetch_provider_ratios(self, company_ref: str) -> RawResponse:
        raise ProviderError("unsupported", "%s: provider ratios not supported" % self.name)


# ────────────────────────────────────────────────────────────────────────────
# HOW UPSTOX WOULD IMPLEMENT THIS LATER (documentation only — NOT wired).
#
# A future intel/finstore/providers/upstox_fund.py would subclass
# FinancialDataProvider with name="upstox" and:
#   capabilities() -> [PROFILE, INCOME_STATEMENT, BALANCE_SHEET, CASH_FLOW,
#                      SHAREHOLDING, CORPORATE_ACTIONS, PROVIDER_RATIOS]
#   company_ref    -> the company's ISIN (Upstox fundamentals are ISIN-keyed)
#   fetch_income_statement -> GET /v2/fundamentals/{isin}/income-statement
#                             ?type={standalone|consolidated}&time_period={yearly|quarterly}&fs=true
#   fetch_balance_sheet    -> GET /v2/fundamentals/{isin}/balance-sheet?type=...&fs=true
#   fetch_cash_flow        -> GET /v2/fundamentals/{isin}/cash-flow?type=...&fs=true
#   fetch_shareholding     -> GET /v2/fundamentals/{isin}/share-holdings
#   fetch_corporate_actions-> GET /v2/fundamentals/{isin}/corporate-actions
#   fetch_provider_ratios  -> GET /v2/fundamentals/{isin}/key-ratios   (CROSS-CHECK ONLY)
# It would read the UPSTOX_ANALYTICS_TOKEN from the server environment (never the
# browser) and preserve each raw body in RawResponse before any normalisation.
#
# It must NOT be built until: (1) a live 5-company test confirms the actual
# fields, historical depth and standalone/consolidated support, and (2) Upstox
# confirms in writing that multi-user display of Fundamentals data is permitted.
# See docs/UPSTOX_NEXT_STEPS.md.
# ────────────────────────────────────────────────────────────────────────────
