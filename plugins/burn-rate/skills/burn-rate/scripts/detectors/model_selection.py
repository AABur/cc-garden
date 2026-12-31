# detectors/model_selection.py
"""Opus used on interactive simple turns (output < 1k), excluding workflow/subagent
turns (those are a separate fan-out concern). Output length is a weak proxy, so this
is a signal to investigate, not proof."""
from __future__ import annotations
from detectors import Leak
from detectors._routing import compare_with, rounded

OUTPUT_THRESHOLD = 1000
# Minimum sample before the weak output-length proxy is worth surfacing — fewer
# short Opus turns than this is noise, not a pattern.
MIN_TURNS = 30


def detect(sessions, causal_events, config, pricing) -> list:
    simple = []
    for s in sessions:
        for t in s.turns:
            if not (t.usage and t.model and "opus" in t.model.lower()):
                continue
            if t.is_sidechain or t.session_kind == "bg":
                continue
            if t.usage.output_tokens < OUTPUT_THRESHOLD:
                simple.append(t)
    if len(simple) < MIN_TURNS:
        return []
    cost = compare_with("sonnet", simple, pricing)
    savings = rounded(cost.savings_usd, 2)
    severity = "suggestion" if savings is None or savings < 1 else "warning" if savings < 5 else "critical"
    return [Leak(
        id="model_routing:interactive_opus_simple",
        title=f"Opus on {len(simple)} interactive simple turns",
        severity=severity, category="model",
        basis="spend",
        overlap_group="model_routing",
        additive=False,
        evidence=[f"{len(simple)} interactive Opus turns with <{OUTPUT_THRESHOLD} output tokens",
                  "Excludes workflow/subagent turns (separate concern)",
                  *cost.evidence()],
        est_weekly_tokens=cost.tokens, est_weekly_cost_usd=rounded(cost.current_usd, 2),
        est_weekly_savings_usd=savings,
        reference_model=cost.reference_model,
        fix_action="Set project default model to Sonnet in .claude/settings.json; escalate to Opus only for hard reasoning.")]
