#!/usr/bin/env python3
"""Trader Dashboard - quality scorer (S-2). Standard library only.

Reads fundamentals.json and scores a stock against the method's gates, split
into two honest groups:
  - BUSINESS QUALITY: ROE, ROCE, revenue & profit growth, debt, free cash flow
  - VALUATION & OWNERSHIP: P/E, P/B, promoter holding
Banks are scored on bank metrics (ROE, NPA, deposits, NIM, P/B) instead.
Data is a curated, periodically-updated file (NOT live) with an as_of date.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = None
_FETCH = None  # Yahoo supplementary store: live-price valuation anchors (eps/book)


def _load():
    global _DATA
    if _DATA is None:
        with open(os.path.join(HERE, "fundamentals.json"), encoding="utf-8") as f:
            _DATA = json.load(f)
    return _DATA


def _load_fetch():
    """The Yahoo quoteSummary store (data/fundamentals_fetch.json). Used ONLY for
    the per-share valuation anchors (TTM EPS, book value) so P/E and P/B can be
    recomputed from the live price. Never used for the quality CAGR gates. Absent
    file / parse error degrades silently to {}."""
    global _FETCH
    if _FETCH is None:
        try:
            with open(os.path.join(HERE, "data", "fundamentals_fetch.json"), encoding="utf-8") as f:
                _FETCH = (json.load(f).get("stocks") or {})
        except Exception:  # noqa: BLE001 — missing/corrupt file: fall back to manual pe/pb
            _FETCH = {}
    return _FETCH


def _mval(stock, key):
    node = (stock.get("metrics") or {}).get(key)
    return node.get("value") if isinstance(node, dict) else None


def _live_valuation(symbol, price):
    """Recompute P/E and P/B from the LIVE price and Yahoo's TTM EPS / book value
    per share (quarterly-stable anchors). Returns a dict or None. The anchors
    move only on a new quarter; the price is current, so the ratio is current.
    Nothing is fabricated — a missing anchor yields None and the caller falls
    back to the stored ratio."""
    if not price or price <= 0:
        return None
    stock = _load_fetch().get(symbol.upper())
    if not stock or not stock.get("ok"):
        return None
    eps = _mval(stock, "eps_ttm")
    bv = _mval(stock, "book_value")
    pe = round(price / eps, 2) if (isinstance(eps, (int, float)) and eps > 0) else None
    pb = round(price / bv, 2) if (isinstance(bv, (int, float)) and bv > 0) else None
    if pe is None and pb is None:
        return None
    return {"pe": pe, "pb": pb, "eps_ttm": eps, "book_value": bv, "price": round(price, 2),
            "anchor_period": stock.get("period"), "retrieved_at": stock.get("retrieved_at"),
            "source": "live price × Yahoo TTM EPS / book value (quoteSummary)"}


def _val_meta(lv):
    """Provenance for the valuation block: live when recomputed from a current
    price, otherwise the dated manual snapshot."""
    if lv and (lv.get("pe") is not None or lv.get("pb") is not None):
        return {"valuation_live": True, "valuation_source": lv["source"],
                "valuation_price": lv["price"], "valuation_anchor": lv.get("anchor_period")}
    return {"valuation_live": False}


def _gate(name, value, ok, thresh, unit=""):
    return {"name": name, "value": value, "pass": bool(ok), "thresh": thresh, "unit": unit}


def score(symbol, price=None):
    data = _load()
    f = (data.get("companies") or {}).get(symbol.upper())
    meta = {"as_of": data.get("as_of"), "source": data.get("source")}
    lv = _live_valuation(symbol, price)
    if not f:
        return {"available": False, "note": "No fundamentals on file for " + symbol, **meta}
    if f.get("type") == "bank":
        return _bank(symbol, f, meta, lv)
    return _nonbank(symbol, f, meta, lv)


def _bucket(passed, total, near=1):
    if passed == total:
        return "PASS"
    if passed >= total - near:
        return "NEAR"
    return "FAIL"


def _nonbank(sym, f, meta, lv=None):
    q = [
        _gate("ROE", f.get("roe"), (f.get("roe") or 0) >= 15, ">=15", "%"),
        _gate("ROCE", f.get("roce"), (f.get("roce") or 0) >= 15, ">=15", "%"),
        _gate("Revenue growth 3y", f.get("rev_cagr"), (f.get("rev_cagr") or -99) >= 10, ">=10", "%"),
        _gate("Profit growth 3y", f.get("profit_cagr"), (f.get("profit_cagr") or -99) >= 10, ">=10", "%"),
        _gate("Debt / Equity", f.get("de"), (f.get("de") if f.get("de") is not None else 99) <= 1.0, "<=1.0", ""),
    ]
    if "fcf_positive" in f:
        q.append(_gate("Free cash flow", "positive" if f["fcf_positive"] else "negative",
                       f["fcf_positive"], ">0", ""))
    # Valuation uses the LIVE price-based ratio when available, else the manual snapshot.
    pe = lv["pe"] if (lv and lv.get("pe") is not None) else f.get("pe")
    pb = lv["pb"] if (lv and lv.get("pb") is not None) else f.get("pb")
    v = [
        _gate("P/E", pe, (pe if pe is not None else 999) <= 35, "<=35", ""),
        _gate("P/B", pb, (pb if pb is not None else 999) <= 6, "<=6", ""),
        _gate("Promoter holding", f.get("promoter"), (f.get("promoter") or 0) >= 50, ">=50", "%"),
    ]
    qp = sum(x["pass"] for x in q)
    vp = sum(x["pass"] for x in v)
    valuation = "CHEAP" if vp == len(v) else ("FAIR" if vp >= len(v) - 1 else "EXPENSIVE")
    return {"available": True, "type": "non-bank", "name": f.get("name", sym),
            "quality_gates": q, "value_gates": v,
            "quality": _bucket(qp, len(q)), "quality_passed": qp, "quality_total": len(q),
            "valuation": valuation, "value_passed": vp, "value_total": len(v),
            "flag": f.get("flag"), **meta, **_val_meta(lv)}


def _bank(sym, f, meta, lv=None):
    q = [
        _gate("ROE", f.get("roe"), (f.get("roe") or 0) >= 15, ">=15", "%"),
        _gate("Gross NPA", f.get("gnpa"), (f.get("gnpa") if f.get("gnpa") is not None else 99) <= 3, "<=3", "%"),
        _gate("Net NPA", f.get("nnpa"), (f.get("nnpa") if f.get("nnpa") is not None else 99) <= 1, "<=1", "%"),
        _gate("Deposit growth 3y", f.get("deposit_growth"), (f.get("deposit_growth") or 0) >= 10, ">=10", "%"),
    ]
    if f.get("nim") is not None:
        q.append(_gate("Net Interest Margin", f.get("nim"), (f.get("nim") or 0) >= 3, ">=3", "%"))
    pb = lv["pb"] if (lv and lv.get("pb") is not None) else f.get("pb")
    v = [_gate("P/B", pb, (pb if pb is not None else 999) <= 3.5, "<=3.5", "")]
    qp = sum(x["pass"] for x in q)
    vp = sum(x["pass"] for x in v)
    valuation = "CHEAP" if vp == len(v) else "EXPENSIVE"
    return {"available": True, "type": "bank", "name": f.get("name", sym),
            "quality_gates": q, "value_gates": v,
            "quality": _bucket(qp, len(q)), "quality_passed": qp, "quality_total": len(q),
            "valuation": valuation, "value_passed": vp, "value_total": len(v),
            "note": "Bank metrics (ROE/NPA/deposits/NIM/P-B); non-bank gates don't apply.",
            **meta, **_val_meta(lv)}
