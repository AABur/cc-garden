# detectors/context_rot.py
"""Turns past 400k context, the default auto-compact window of Claude Code on 1M models.

By default a session compacts at about 367k, so turns beyond 400k mean the window was
raised, auto-compaction is off, or the session is one of the documented exceptions
(resumed past 400k, scheduled tasks). Anthropic calls that default its best trade-off of
cost and performance: https://code.claude.com/docs/en/model-config
The docs say recall degrades as context grows ("context rot") but give no exact number,
so 400k is a settings signal, not a measured quality cliff. It cannot fire on models
with a 200k window. Counts over-threshold turns and excess tokens."""
from __future__ import annotations
from detectors import Leak

ZONE = 400_000
# Floor before flagging: a handful of late-context turns is normal; a sustained
# pattern (this many over the zone) is what signals a workflow-level habit.
MIN_TURNS = 10


def detect(sessions, causal_events, config, pricing) -> list:
    over = 0
    excess = 0
    peak = 0
    for s in sessions:
        for t in s.turns:
            if not t.usage:
                continue
            ctx = t.usage.context_size
            peak = max(peak, ctx)
            if ctx > ZONE:
                over += 1
                excess += ctx - ZONE
    if over < MIN_TURNS:
        return []
    return [Leak(
        id="context:rot_zone",
        title=f"{over} turns past the {ZONE // 1000}k context-rot zone",
        severity="warning", category="context",
        basis="spend", overlap_group="context", additive=False,
        evidence=[f"{over} turns over {ZONE // 1000}k context (peak {peak // 1000}k)",
                  f"~{excess:,} excess tokens re-fed past the threshold",
                  "Claude Code auto-compacts near 400k by default, so the window was raised, "
                  "auto-compact is off, or the session was resumed past it"],
        est_weekly_tokens=excess,
        fix_action="Run `/autocompact` to see the current window and `/autocompact auto` to restore the default; "
                   "compact earlier with a scope hint (`/compact focus on X, drop Y`) or start a new session per task.")]
