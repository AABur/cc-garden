# spend.py
"""Local spend estimate per model, and how much of it the price table covers."""
from __future__ import annotations

import pricing


def _rounded_pct(part: int, whole: int) -> float:
    pct = round(100 * part / whole, 1)
    # 99.97% must not be shown as full coverage.
    return min(pct, 99.9) if part < whole else pct


def summarize(sessions: list, table: pricing.PriceTable) -> dict:
    """Coverage is measured in tokens: the cost of an unpriced token is unknown by
    definition, so a share of dollars cannot be computed."""
    by_model: dict = {}
    for turn in (t for s in sessions for t in s.turns):
        if not turn.usage or turn.model == pricing.SYNTHETIC:
            continue
        row = by_model.setdefault(turn.model or "<missing>", {
            "turns": 0, "tokens": 0, "unpriced_tokens": 0, "cost_usd": None})
        tokens = pricing.breakdown(turn.usage).total
        cost = table.turn_cost(turn)
        row["turns"] += 1
        row["tokens"] += tokens
        if cost is None:
            row["unpriced_tokens"] += tokens
        else:
            row["cost_usd"] = (row["cost_usd"] or 0.0) + cost
    total = sum(row["tokens"] for row in by_model.values())
    unpriced = sum(row["unpriced_tokens"] for row in by_model.values())
    priced_cost = sum(row["cost_usd"] or 0.0 for row in by_model.values())
    for row in by_model.values():
        if row["cost_usd"] is not None:
            row["cost_usd"] = round(row["cost_usd"], 4)
    return {
        "by_model": by_model,
        "priced_cost_usd": round(priced_cost, 2),
        "total_tokens": total,
        "unpriced_tokens": unpriced,
        "priced_token_pct": _rounded_pct(total - unpriced, total) if total else None,
        "unpriced_models": sorted(m for m, row in by_model.items() if row["unpriced_tokens"]),
    }
