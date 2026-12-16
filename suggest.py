#!/usr/bin/env python3
"""Perfect-suggestions engine — the quality-first 10-point method, composed.

This module is ADDITIVE and PURE. It imports and READS the existing engines
(engine.py weekly 9/21·21/50, quality.py fundamental gates, intel.research's
8-point checklist) and fuses them into ONE ranked shortlist. It NEVER modifies
any of them, never changes a threshold, and never fabricates a metric: a value
that isn't on file is reported UNAVAILABLE and is NEVER counted as a pass.

The method it implements (the owner's standing framework):
  * QUALITY FIRST — a name is only a *suggestion* if the fundamental quality
    gate passes (PASS/NEAR) AND the weekly momentum supports it. Quality that
    fails is never a top pick, however bullish the chart.
  * TWO weekly EMA crossovers — 9/21 (short-term entry trigger / alignment) and
    21/50 (long-term structural trend). A FRESH 9/21 golden cross inside a 21/50
    uptrend, on a quality name, is the strongest classification.
  * A 10-POINT SCORECARD per stock — the 8 fundamental points (reused from the
    research engine, with per-rule pass/fail and missing→UNAVAILABLE) PLUS the
    two EMA crossover points — so the user sees exactly which rule passes.
  * HONEST BUCKETS — top picks, quality-in-uptrend, quality-watch-awaiting-
    momentum, chart-only (never a top pick), and weakening/exit — kept separate.

Nothing here places an order or gives advice; it ranks candidates by how well
they match the method, with the reasons shown.
"""
from __future__ import annotations

import datetime as _dt

from intel import research as _research

SUGGEST_VERSION = "suggest-v1.0"

# Transparent, documented weights for the method-match score (0–100). They are a
# RANKING AID, shown with their breakdown — not a probability and not advice.
_W_FUNDAMENTAL = 0.45
_W_MOMENTUM = 0.35
_W_VALUATION = 0.12
_W_CONFLUENCE = 0.08


# ─────────────────────────── EMA crossover points (9/10) ───────────────────────────
def _ema_point(n, title, pair, short_term):
    """Build one EMA-crossover scorecard point from an engine signal pair
    ({fast, slow, fresh_bull, fresh_bear, regime} or None)."""
    if not pair:
        return {"n": n, "title": title, "status": "unavailable", "applicable": True,
                "pass": None, "available": False,
                "value": None, "thresh": "fast EMA above slow EMA",
                "assessment": "Not enough completed weekly data for this crossover."}
    up = pair.get("regime") == "above"
    fresh_bull = bool(pair.get("fresh_bull"))
    fresh_bear = bool(pair.get("fresh_bear"))
    fast, slow = pair.get("fast"), pair.get("slow")
    if short_term:
        if fresh_bull:
            note = "FRESH 9/21 golden cross on the last completed week — the entry trigger."
        elif fresh_bear:
            note = "Fresh 9/21 death cross — exit signal."
        elif up:
            note = "9/21 in an uptrend (above), but no fresh cross — alignment, not a new entry."
        else:
            note = "9-week EMA below the 21-week — short-term downtrend, no buy trigger."
    else:
        note = ("Long-term 21/50 trend is UP (21-week above 50-week)." if up
                else "Long-term 21/50 trend is DOWN (21-week below 50-week).")
    return {"n": n, "title": title, "status": "verified", "applicable": True,
            "pass": bool(up), "available": True,
            "value": ("%.2f / %.2f" % (fast, slow)) if (fast is not None and slow is not None) else None,
            "thresh": "fast EMA above slow EMA",
            "fresh_bull": fresh_bull, "fresh_bear": fresh_bear,
            "assessment": note}


def scorecard(symbol, fund, s9, s21):
    """The full 10-point scorecard: 8 fundamental points (reused, per-rule
    pass/fail, missing→UNAVAILABLE) + the two weekly EMA crossover points."""
    ep = _research.eight_point(symbol, fund)
    points = []
    for p in ep["points"]:
        q = dict(p)
        q["method_pass"], q["method_state"] = _fund_point_state(p)
        points.append(q)
    p9 = _ema_point(9, "Weekly 9/21 crossover (short-term entry)", s9, short_term=True)
    p10 = _ema_point(10, "Weekly 21/50 trend (long-term)", s21, short_term=False)
    for p in (p9, p10):
        if not p["applicable"]:
            p["method_pass"], p["method_state"] = None, "na"
        elif not p["available"]:
            p["method_pass"], p["method_state"] = None, "unknown"
        else:
            p["method_pass"], p["method_state"] = bool(p["pass"]), ("pass" if p["pass"] else "fail")
    points.extend([p9, p10])

    # fundamental evidence (points 1–8) — from the research engine's own tally
    fund_applicable = ep["applicable"]
    fund_passed = sum(1 for p in ep["points"] if p.get("applicable") and _point_passed(p))
    # momentum (points 9–10)
    mom_applicable = sum(1 for p in (p9, p10) if p["available"])
    mom_passed = sum(1 for p in (p9, p10) if p["available"] and p["pass"])
    total_applicable = fund_applicable + mom_applicable
    total_passed = fund_passed + mom_passed
    return {
        "points": points,
        "fundamental_applicable": fund_applicable, "fundamental_passed": fund_passed,
        "momentum_applicable": mom_applicable, "momentum_passed": mom_passed,
        "applicable": total_applicable, "passed": total_passed,
        "missing": ep["missing"],
        "ema": {"s9_fresh_bull": p9.get("fresh_bull"), "s9_up": bool(p9["pass"]) if p9["available"] else None,
                "s21_up": bool(p10["pass"]) if p10["available"] else None,
                "s9_fresh_bear": p9.get("fresh_bear")},
    }


def _point_passed(p):
    """A fundamental point 'passes' when at least one of its metrics is available
    and passing, and NONE of its available metrics fails. Missing metrics never
    make a point pass (honesty), and never fail it either."""
    avail = [m for m in p.get("metrics", []) if m.get("available") and m.get("pass") is not None]
    if not avail:
        return False
    return all(m["pass"] for m in avail)


def _fund_point_state(p):
    """Tri-state for a fundamental point so the UI renders all 10 points the same
    way. pass = every available graded metric passes; fail = an available metric
    fails; na = not applicable to this business; unknown = no graded evidence yet
    (missing data — never counted as a pass)."""
    if not p.get("applicable"):
        return None, "na"
    graded = [m for m in p.get("metrics", []) if m.get("available") and m.get("pass") is not None]
    if not graded:
        return None, "unknown"
    if all(m["pass"] for m in graded):
        return True, "pass"
    return False, "fail"


# ─────────────────────────── bucketing (quality-first) ───────────────────────────
# Bucket order = suggestion priority. Lower rank sorts first.
BUCKETS = {
    "TOP_PICK":        (0, "Top pick"),
    "BUY_CAUTION":     (1, "Buy (caution)"),
    "QUALITY_UPTREND": (2, "Quality · in uptrend"),
    "QUALITY_WATCH":   (3, "Quality watch · awaiting momentum"),
    "CHART_ONLY":      (4, "Chart-only setup"),
    "WEAKENING":       (5, "Weakening / exit"),
    "EXCLUDED":        (6, "Not a candidate"),
}


def classify(qscore, ema):
    """Assign a stock to a bucket from the quality gate + the two EMA crossovers.
    QUALITY FIRST: only quality PASS/NEAR names can be real suggestions."""
    available = bool(qscore and qscore.get("available"))
    bucket = qscore.get("quality") if available else None     # PASS / NEAR / FAIL
    quality_ok = bucket in ("PASS", "NEAR")
    up9 = ema.get("s9_up")
    up21 = ema.get("s21_up")
    fresh_bull = bool(ema.get("s9_fresh_bull"))
    fresh_bear = bool(ema.get("s9_fresh_bear"))

    # Exit/weakening always surfaces, regardless of quality (it's a warning).
    if fresh_bear:
        return "WEAKENING", ("Fresh weekly 9/21 death cross — exit signal."
                             + ("" if quality_ok else " Quality is %s." % (bucket or "not rated")))

    if not available:
        # No fundamentals on file — can never be a quality-qualified suggestion.
        if up9 and up21:
            return "CHART_ONLY", ("Bullish weekly setup (9/21 and 21/50 up) but NO fundamentals on file — "
                                  "a chart observation, not a quality-qualified suggestion.")
        return "EXCLUDED", "No fundamentals on file and no bullish weekly setup."

    if bucket == "FAIL":
        if up9 and up21:
            return "CHART_ONLY", ("Bullish weekly setup but fails the fundamental quality gate — "
                                  "shown as chart-only, never a top pick.")
        return "EXCLUDED", "Fails the fundamental quality gate."

    # quality_ok from here on
    if fresh_bull and up21:
        return "TOP_PICK", ("Passes quality (%s) AND a FRESH weekly 9/21 golden cross inside a 21/50 uptrend — "
                            "the strongest classification in the method." % bucket)
    if fresh_bull and not up21:
        return "BUY_CAUTION", ("Passes quality (%s) with a fresh 9/21 cross, but the long-term 21/50 trend is "
                               "still down — a cautious entry, not a top pick." % bucket)
    if up9 and up21:
        return "QUALITY_UPTREND", ("Passes quality (%s) and both weekly EMAs are up, but there is no FRESH 9/21 "
                                   "cross — in an uptrend (alignment), watch for a pullback entry." % bucket)
    if up9 and not up21:
        return "QUALITY_UPTREND", ("Passes quality (%s); short-term 9/21 up but long-term 21/50 still down — "
                                   "early, no fresh trigger yet." % bucket)
    # quality passes but 9/21 is below — the classic 'quality watch, awaiting momentum'
    return "QUALITY_WATCH", ("Passes quality (%s) but the weekly 9/21 is still down — a quality name awaiting a "
                             "momentum turn (no buy trigger yet)." % bucket)


# ─────────────────────────── method-match score ───────────────────────────
def _momentum_score(ema):
    up9, up21 = ema.get("s9_up"), ema.get("s21_up")
    if ema.get("s9_fresh_bear"):
        return 0
    if ema.get("s9_fresh_bull") and up21:
        return 100
    if ema.get("s9_fresh_bull"):
        return 70
    if up9 and up21:
        return 60
    if up9 and not up21:
        return 40
    return 10


def _valuation_score(valuation):
    return {"CHEAP": 100, "FAIR": 60, "EXPENSIVE": 20}.get(valuation, 40)


def match_score(sc, ema, valuation, confluence):
    fa = sc["fundamental_applicable"] or 0
    fundamental = round(100.0 * sc["fundamental_passed"] / fa) if fa else 0
    momentum = _momentum_score(ema)
    val = _valuation_score(valuation)
    conf_total = (confluence or {}).get("total") or 0
    conf = round(100.0 * (confluence or {}).get("bull", 0) / conf_total) if conf_total else 50
    total = (_W_FUNDAMENTAL * fundamental + _W_MOMENTUM * momentum
             + _W_VALUATION * val + _W_CONFLUENCE * conf)
    return {"match": round(total), "fundamental": fundamental, "momentum": momentum,
            "valuation": val, "confluence": conf,
            "weights": {"fundamental": _W_FUNDAMENTAL, "momentum": _W_MOMENTUM,
                        "valuation": _W_VALUATION, "confluence": _W_CONFLUENCE}}


# ─────────────────────────── build the ranked shortlist ───────────────────────────
def evaluate(row):
    """Score + classify ONE pre-fetched row.

    `row` must carry: symbol, name, price, fund (companies[sym] or None), qscore
    (quality.score output), s9, s21 (engine signal pairs), valuation, confluence,
    chg1w, spark. Returns the row enriched with bucket, scorecard and match."""
    sym = row["symbol"]
    sc = scorecard(sym, row.get("fund"), row.get("s9"), row.get("s21"))
    bkey, reason = classify(row.get("qscore"), sc["ema"])
    brank, blabel = BUCKETS[bkey]
    ms = match_score(sc, sc["ema"], row.get("valuation"), row.get("confluence"))
    return {
        "symbol": sym, "name": row.get("name") or sym, "price": row.get("price"),
        "bucket": bkey, "bucket_rank": brank, "bucket_label": blabel,
        "is_suggestion": bkey in ("TOP_PICK", "BUY_CAUTION", "QUALITY_UPTREND", "QUALITY_WATCH"),
        "reason": reason,
        "quality": (row.get("qscore") or {}).get("quality") if (row.get("qscore") or {}).get("available") else None,
        "quality_passed": (row.get("qscore") or {}).get("quality_passed"),
        "quality_total": (row.get("qscore") or {}).get("quality_total"),
        "valuation": row.get("valuation"),
        # valuation provenance: live = P/E & P/B recomputed from the current price
        # (vs the dated manual snapshot). Lets the UI show a "live" badge.
        "valuation_live": (row.get("qscore") or {}).get("valuation_live"),
        "valuation_anchor": (row.get("qscore") or {}).get("valuation_anchor"),
        "chg1w": row.get("chg1w"), "spark": row.get("spark"),
        "ema": sc["ema"],
        "fundamental_passed": sc["fundamental_passed"], "fundamental_applicable": sc["fundamental_applicable"],
        "points_passed": sc["passed"], "points_applicable": sc["applicable"],
        "missing": sc["missing"],
        "scorecard": sc["points"],
        "match": ms["match"], "match_breakdown": ms,
    }


def _sort_key(e):
    # bucket first, then match desc, then more fundamental evidence, then cheaper,
    # then symbol — deterministic and fully explainable.
    val_rank = {"CHEAP": 0, "FAIR": 1, "EXPENSIVE": 2}.get(e.get("valuation"), 3)
    return (e["bucket_rank"], -e["match"], -(e.get("fundamental_passed") or 0),
            val_rank, e["symbol"])


def build(rows):
    """Evaluate every pre-fetched row and split into the method's buckets, ranked."""
    evals = [evaluate(r) for r in rows]
    evals.sort(key=_sort_key)
    suggestions = [e for e in evals if e["is_suggestion"]]
    chart_only = [e for e in evals if e["bucket"] == "CHART_ONLY"]
    weakening = [e for e in evals if e["bucket"] == "WEAKENING"]
    counts = {}
    for e in evals:
        counts[e["bucket_label"]] = counts.get(e["bucket_label"], 0) + 1
    return {
        "suggest_version": SUGGEST_VERSION,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "counts": counts,
        "suggestions": suggestions,
        "chart_only": chart_only,
        "weakening": weakening,
        "results": evals,
        "method": ("Quality-first: a name is a suggestion only when the fundamental quality gate passes "
                   "(PASS/NEAR) and the weekly 9/21 supports it. A fresh weekly 9/21 golden cross inside a "
                   "21/50 uptrend, on a quality name, is the top pick. The 10-point scorecard is the 8 "
                   "fundamental points plus the two weekly EMA crossovers. Missing data is never a pass. "
                   "The method-match score is a transparent ranking aid, not investment advice."),
    }
