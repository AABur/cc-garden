# reconcile.py
"""Compare the local estimate with ccusage, per model, over fully closed days.

Why these rules (measured on real logs, 2026-12-31):
- With correct prices the two agree to a fraction of a cent on closed days, so any real gap is
  signal. Today is excluded: new replies land between the two reads.
- Per model, because a small model hides in the total: Haiku priced 2x off moved the
  weekly total by only 0.08%.
- 2% is about what a 10% error in a single main Opus rate causes (2-5%). The $0.10 floor
  keeps rounding on rarely used models out.
"""
from __future__ import annotations
from datetime import datetime, timedelta

import pricing

RELATIVE_THRESHOLD = 0.02
ABSOLUTE_THRESHOLD_USD = 0.10

_CCUSAGE_TOKEN_KEYS = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheCreationTokens")


def closed_days(days: int, now: datetime) -> list:
    """Local calendar days that lie completely inside the rolling window."""
    return [f"{now - timedelta(days=back):%Y-%m-%d}" for back in range(days - 1, 0, -1)]


def _result(status: str, note: str, days: list, rows: list) -> dict:
    return {
        "status": status, "note": note, "days_compared": days, "models": rows,
        "thresholds": {"relative_pct": RELATIVE_THRESHOLD * 100, "absolute_usd": ABSOLUTE_THRESHOLD_USD},
    }


def _local_totals(sessions, days, table) -> tuple:
    """({model: [cost, tokens]}, {models with unpriced turns}) for the given days."""
    totals: dict = {}
    unpriced = set()
    for turn in (t for s in sessions for t in s.turns):
        model = table.canonical(turn.model)
        if not (turn.usage and turn.timestamp and model):
            continue
        if f"{turn.timestamp.astimezone():%Y-%m-%d}" not in days:
            continue
        cost = table.turn_cost(turn)
        if cost is None:
            unpriced.add(model)
            continue
        row = totals.setdefault(model, [0.0, 0])
        row[0] += cost
        row[1] += pricing.breakdown(turn.usage).total
    return totals, unpriced


def _ccusage_totals(data: dict, days, table) -> dict:
    totals: dict = {}
    for day in data["daily"]:
        if day.get("date", day.get("period")) not in days:
            continue
        for entry in day["modelBreakdowns"]:
            model = table.canonical(entry["modelName"].removesuffix("-fast"))
            if model:
                row = totals.setdefault(model, [0.0, 0])
                row[0] += entry["cost"]
                row[1] += sum(entry[key] for key in _CCUSAGE_TOKEN_KEYS)
    return totals


def _differs(a: float, b: float) -> bool:
    return abs(a - b) > RELATIVE_THRESHOLD * max(a, b)


def _row(model: str, local: list, other: list) -> dict:
    (local_usd, local_tokens), (ccusage_usd, ccusage_tokens) = local, other
    gap = local_usd - ccusage_usd
    return {
        "model": model,
        "local_usd": round(local_usd, 4), "ccusage_usd": round(ccusage_usd, 4),
        "diff_pct": round(100 * gap / ccusage_usd, 2) if ccusage_usd else None,
        "local_tokens": local_tokens, "ccusage_tokens": ccusage_tokens,
        "tokens_match": not _differs(local_tokens, ccusage_tokens),
        "diverged": abs(gap) > ABSOLUTE_THRESHOLD_USD and _differs(local_usd, ccusage_usd),
    }


def compare(sessions: list, data: dict, window_days: int, table: pricing.PriceTable,
            now: datetime | None = None) -> dict:
    days = closed_days(window_days, now or datetime.now().astimezone())
    local, unpriced = _local_totals(sessions, days, table)
    try:
        other = _ccusage_totals(data, days, table)
    except (KeyError, TypeError, AttributeError) as error:
        return _result("not_compared", f"unexpected ccusage output ({type(error).__name__}: {error})", days, [])
    rows = [_row(model, local.get(model, [0.0, 0]), other.get(model, [0.0, 0]))
            for model in sorted((local.keys() | other.keys()) - unpriced)]
    if not rows:
        return _result("not_compared", "no priced usage on fully closed days to compare", days, [])
    status = "diverged" if any(row["diverged"] for row in rows) else "matched"
    return _result(status, "per-model comparison over closed local days; today is excluded", days, rows)
