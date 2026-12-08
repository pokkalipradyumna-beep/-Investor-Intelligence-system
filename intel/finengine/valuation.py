"""Phase 4 §3E — valuation analysis (the only market-dependent module).

Valuation needs a current market price and share count; these are NOT financial
statements and are handled apart from the historical metrics. The brief is strict:

  * never compute valuation on stale or incompatible inputs WITHOUT flagging it;
  * clearly separate historical financial data from market-dependent metrics.

So valuation takes an explicit `MarketData` (price, shares, as_of, and optional
net-debt/cash overrides). If the price is older than `max_staleness_days`, every
result is still computed but marked STALE_MARKET_DATA with the age in the notes —
never silently presented as current. Missing price/shares ⇒ NOT_AVAILABLE.
"""
import dataclasses as _dc
import datetime as _dt
from typing import Dict, Optional

from intel.finstore.model import DataQuality, PeriodType, StatementType

from .access import CompanyFinancials
from .growth import _ebitda
from .metrics import (MetricKind, MetricResult, MetricStatus, na, safe_ratio,
                      worst_quality)


@_dc.dataclass
class MarketData:
    price: Optional[float] = None             # ₹ per share
    shares_outstanding: Optional[float] = None  # crore shares
    as_of: Optional[str] = None               # ISO date of the price
    currency: str = "INR"
    source: Optional[str] = None
    net_debt_override: Optional[float] = None  # ₹ crore, if a fresher figure exists
    cash_override: Optional[float] = None      # ₹ crore


def _age_days(as_of: Optional[str], today: _dt.date) -> Optional[int]:
    try:
        return (today - _dt.date.fromisoformat(as_of)).days
    except (TypeError, ValueError):
        return None


def analyse(cf: CompanyFinancials, market: Optional[MarketData] = None,
            today: Optional[_dt.date] = None, max_staleness_days: int = 5,
            period_type: PeriodType = PeriodType.ANNUAL) -> Dict[str, MetricResult]:
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    out: Dict[str, MetricResult] = {}
    keys = ["pe", "pb", "ev_ebitda", "earnings_yield", "price_to_sales"]
    labels = {"pe": ("P/E", "x"), "pb": ("P/B", "x"), "ev_ebitda": ("EV/EBITDA", "x"),
              "earnings_yield": ("Earnings yield", "%"), "price_to_sales": ("P/S", "x")}

    if market is None or market.price is None or market.shares_outstanding is None:
        for k in keys:
            lbl, u = labels[k]
            out[k] = na(lbl, u, "needs current market price and share count",
                        status=MetricStatus.NOT_AVAILABLE,
                        notes=["valuation is market-dependent and was not supplied a "
                               "valid, current price/share count"])
        return out

    price, shares = market.price, market.shares_outstanding
    market_cap = price * shares                 # ₹ crore (₹/sh × crore shares)
    age = _age_days(market.as_of, today)
    stale = age is not None and age > max_staleness_days
    stale_note = []
    force_status = None
    if stale:
        force_status = MetricStatus.STALE_MARKET_DATA
        stale_note = ["market price is %d days old (as of %s); valuation may not be "
                      "current" % (age, market.as_of)]
    elif age is None:
        stale_note = ["market price carries no as-of date; freshness unverified"]

    inc = cf.latest(StatementType.INCOME, period_type)
    bs = cf.latest(StatementType.BALANCE, period_type)
    mkt_prov = [{"provider": market.source or "market", "as_of": market.as_of,
                 "kind": "market_data", "price": price, "shares": shares}]

    def finish(r: MetricResult, extra_prov=None):
        r.kind = MetricKind.CALCULATED
        r.notes = list(r.notes) + stale_note
        r.provenance = mkt_prov + (extra_prov or [])
        if r.status == MetricStatus.CALCULATED and force_status:
            r.status = force_status
        r.inputs["market_cap"] = round(market_cap, 4)
        return r

    # P/E = market cap / PAT (equivalently price / EPS)
    pat, _, _ = cf.value(inc, "net_profit")
    out["pe"] = finish(safe_ratio(
        "P/E", market_cap, pat, unit="x",
        methodology="market cap / PAT (trailing, from the latest income statement)",
        inputs={"market_cap": round(market_cap, 4), "net_profit": pat},
        data_quality=worst_quality([inc.quality if inc else None]),
        periods=[inc.period.period_end] if inc else []),
        [cf.provenance_of(inc)] if inc else [])

    # earnings yield = PAT / market cap × 100 (inverse of P/E, shown explicitly)
    out["earnings_yield"] = finish(safe_ratio(
        "Earnings yield", pat, market_cap, unit="%", pct=True,
        methodology="PAT / market cap × 100 (inverse of P/E)",
        inputs={"net_profit": pat, "market_cap": round(market_cap, 4)},
        data_quality=worst_quality([inc.quality if inc else None]),
        periods=[inc.period.period_end] if inc else []),
        [cf.provenance_of(inc)] if inc else [])

    # P/B = market cap / total equity (book value)
    equity, _, _ = cf.value(bs, "total_equity")
    out["pb"] = finish(safe_ratio(
        "P/B", market_cap, equity, unit="x",
        methodology="market cap / shareholders' equity (book value)",
        inputs={"market_cap": round(market_cap, 4), "total_equity": equity},
        data_quality=worst_quality([bs.quality if bs else None]),
        periods=[bs.period.period_end] if bs else []),
        [cf.provenance_of(bs)] if bs else [])

    # P/S = market cap / revenue
    rev, _, _ = cf.value(inc, "revenue")
    out["price_to_sales"] = finish(safe_ratio(
        "P/S", market_cap, rev, unit="x",
        methodology="market cap / revenue",
        inputs={"market_cap": round(market_cap, 4), "revenue": rev},
        data_quality=worst_quality([inc.quality if inc else None]),
        periods=[inc.period.period_end] if inc else []),
        [cf.provenance_of(inc)] if inc else [])

    # EV/EBITDA = (market cap + net debt) / EBITDA
    ebitda = _ebitda(cf, inc) if inc else None
    debt, _, _ = cf.value(bs, "total_debt")
    cash, _, _ = cf.value(bs, "cash_and_equivalents")
    net_debt = market.net_debt_override
    if net_debt is None and debt is not None and cash is not None:
        net_debt = debt - cash
    ev = (market_cap + net_debt) if net_debt is not None else None
    out["ev_ebitda"] = finish(safe_ratio(
        "EV/EBITDA", ev, ebitda, unit="x",
        methodology="enterprise value (market cap + net debt) / EBITDA",
        inputs={"market_cap": round(market_cap, 4), "net_debt": net_debt,
                "enterprise_value": (round(ev, 4) if ev is not None else None),
                "ebitda": ebitda},
        data_quality=worst_quality([inc.quality if inc else None,
                                    bs.quality if bs else None]),
        periods=([inc.period.period_end] if inc else [])
        + ([bs.period.period_end] if bs else [])),
        ([cf.provenance_of(inc)] if inc else [])
        + ([cf.provenance_of(bs)] if bs else []))
    return out
