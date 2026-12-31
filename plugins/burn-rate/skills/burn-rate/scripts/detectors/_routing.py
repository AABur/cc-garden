# detectors/_routing.py
"""Shared arithmetic for the model-routing detectors: what the flagged turns cost now
and what they would cost on the comparison model."""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class RoutingCost:
    reference_model: str
    tokens: int
    unpriced_turns: int
    current_usd: float | None     # None when no flagged turn has a known price
    reference_usd: float | None

    @property
    def savings_usd(self) -> float | None:
        if self.current_usd is None:
            return None
        return self.current_usd - self.reference_usd

    def evidence(self) -> list:
        lines = []
        if self.current_usd is not None:
            lines.append(f"Opus est ${self.current_usd:.2f} vs {self.reference_model} "
                         f"est ${self.reference_usd:.2f} (weekly, list)")
        if self.unpriced_turns:
            lines.append(f"{self.unpriced_turns} turns have no known price and are left out of the dollars")
        return lines


def compare_with(line: str, turns: list, pricing) -> RoutingCost:
    """Price `turns` as they ran and on the current model of `line` (e.g. "sonnet")."""
    reference = pricing.comparison_model(line)
    costs = [(pricing.turn_cost(t), pricing.turn_cost(t, model=reference)) for t in turns]
    priced = [(now, ref) for now, ref in costs if now is not None and ref is not None]
    return RoutingCost(
        reference_model=reference,
        tokens=sum(t.usage.context_size + t.usage.output_tokens for t in turns),
        unpriced_turns=len(costs) - len(priced),
        current_usd=sum(now for now, _ in priced) if priced else None,
        reference_usd=sum(ref for _, ref in priced) if priced else None)


def rounded(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)
