# detectors/subagent_model_selection.py
"""Finds short Opus turns inside sidechain/subagent work — model routing opportunity.

This is the complementary detector to model_selection.py: it targets workflow/fan-out
turns (is_sidechain=True or session_kind='bg') rather than interactive turns.
Because subagent work is inherently active parallel workload, findings are always
'suggestion' severity rather than critical/warning.
"""
from __future__ import annotations
from . import Leak
from ._routing import compare_with, rounded

OUTPUT_THRESHOLD = 1000
# Lower threshold than interactive (fan-out work has more variance per-session)
MIN_TURNS = 10


def detect(sessions, causal_events, config, pricing) -> list:
    simple = []
    for s in sessions:
        for t in s.turns:
            if not (t.usage and t.model and "opus" in t.model.lower()):
                continue
            # ONLY sidechain and bg workflow turns (opposite of model_selection.py)
            if not (t.is_sidechain or t.session_kind == "bg"):
                continue
            if t.usage.output_tokens < OUTPUT_THRESHOLD:
                simple.append(t)

    if len(simple) < MIN_TURNS:
        return []

    cost = compare_with("sonnet", simple, pricing)
    return [Leak(
        id="model_routing:subagent_opus_simple",
        title="Short Opus turns in subagent/fan-out work",
        severity="suggestion",
        category="model",
        basis="spend",
        overlap_group="model_routing",
        additive=False,
        evidence=[
            f"{len(simple)} short Opus turns in sidechain/background sessions",
            *cost.evidence(),
            "This appears to be active parallel workload, not automatically a leak",
            f"Estimated model-routing opportunity: {cost.tokens:,} tokens/week",
        ],
        est_weekly_tokens=cost.tokens,
        est_weekly_cost_usd=rounded(cost.current_usd, 4),
        est_weekly_savings_usd=rounded(cost.savings_usd, 4),
        reference_model=cost.reference_model,
        fix_action="Consider routing short worker turns to Sonnet; verify outputs are correct before switching",
    )]
