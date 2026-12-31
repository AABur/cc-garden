# burn-rate

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)
[![Read-only](https://img.shields.io/badge/mode-read--only-blue.svg)](#)

Read-only audit of Claude Code token spend: deduplicated transcript analysis,
skill/plugin/MCP/agent attribution, exact per-model pricing, a `ccusage` baseline,
a self-audit of its own prices, and ranked leaks with concrete fixes.
**No configuration is ever modified and burn-rate writes no output files.**
(The optional `ccusage` baseline is fetched via `npx` and may create npm cache entries.)

## Why

`ccusage` and dashboards tell you *how much* you spent; burn-rate tells you
*where it is leaking and what to fix first*. It improves on the original
token-audit concept with deduplicated usage (`message.id` + `requestId`), a
price table keyed by exact model ID, rich attribution from the transcript, and a diagnostics-only
posture (no confirmation prompts because nothing is changed).

## Install

```
/plugin marketplace add AABur/cc-garden
/plugin install burn-rate@cc-garden
```

## Usage

Run `/burn-rate`, or ask "audit my token usage" / "where are my tokens going".
The skill runs `scripts/audit.py --days 7` and narrates the result in your
language.

Requirements: Python 3.11+. `ccusage` is optional (auto-fetched via `npx`); the
audit still runs without it. If `ccusage` is installed globally, it must be 20.0 or newer.

### CLI flags

| Flag | Default | Description |
|---|---|---|
| `--days N` | 7 | Look-back window in days |
| `--skip-ccusage` | off | Skip the `ccusage` baseline entirely |
| `--ccusage-timeout N` | 25 | Seconds to wait for `npx ccusage` before aborting |
| `--self-check` | off | Compare prices and models with the official page even if nothing looks stale |
| `--offline` | off | Make no external calls: no ccusage, no pricing page |

## Self-audit

A token audit with outdated prices looks just as convincing as a correct one. So every
report starts with a check of burn-rate itself:

```text
NEEDS_FIX: dollar estimates are unreliable; prices cover 2.0% of tokens
- no price for: claude-opus-5-6                          -> references/pricing.json
- claude-opus-5-6: missing locally -> official input $4, ..., output $20
```

| Status | Meaning |
|---|---|
| `OK` | No sign of staleness, or every sign was checked and is harmless |
| `STALE` | Something lags behind, but this report's numbers do not depend on it |
| `UNVERIFIED` | A sign fired and the official page could not be read |
| `NEEDS_FIX` | This report's numbers are affected |

Signs, checked locally on every run: models without a price, a price snapshot older than
30 days, a per-model gap to `ccusage` above 2% and $0.10 on closed days, unfamiliar record
types or missing usage fields, logs from a newer Claude Code than the tested one, and
detectors that compare against a superseded model. Any of them triggers one request to the
official pricing page and a line-by-line comparison. If the request fails, the status is
`UNVERIFIED`, not `OK`. The page is not checked for cacheable minimums or regional multipliers.

A model without a price costs `null`, never 0, and the report shows the share of tokens
that has a known price.

### Updating the data

burn-rate never edits itself. When it asks for a fix, change the files in this repository:

| File | Holds | After editing |
|---|---|---|
| `skills/burn-rate/references/pricing.json` | Rates by exact model ID, prompt-length tiers, fast mode, cacheable minimums, the model detectors compare against | Set `verified_on`, then run `audit.py --self-check` |
| `skills/burn-rate/references/log-schema.json` | Known record types and usage fields, last tested Claude Code version | Set both `verified_*` fields |

Run the tests with `python3 -m pytest skills/burn-rate/scripts`.

## What it checks (Phase 1 + Phase 2 + Phase 3)

### Spend detectors

| id | what it catches |
|---|---|
| `model_routing:interactive_opus_simple` | Opus on short interactive turns (excludes workflow/subagent fan-out) |
| `model_routing:subagent_opus_simple` | Opus on short background/subagent turns |
| `context:rot_zone` | Turns past 400k context, the default auto-compact window: it was raised, is off, or the session was resumed past it |
| `cache:low_hit_ratio` | Cache churn, cacheable-minimum aware |
| `cache:prefix_rewrite_after_pause` | A >5-min pause precedes a large cache-write (prefix rewrite); evidence includes peak-day token concentration |
| `claude_md:bloat` | CLAUDE.md over ~2k tokens |

### Config detectors (Phase 3)

| id | what it catches |
|---|---|
| `config:skill_description_tax` | Skill/plugin descriptions load into context every turn (tool-search does not defer them); measures that per-turn description tax |

### Causal detectors (Phase 2 + Phase 3)

| id | what it catches |
|---|---|
| `causal:tool_output_bloat` | Large tool_result text inflating per-session context; images and PDFs are counted separately, not measured |
| `causal:hook_injection_bloat` | Hook-injected content imposing a recurring context tax (groups by hook_name + hook_event; flags per-turn SessionStart/UserPromptSubmit hooks) |
| `causal:bash_antipatterns` | Per-command breakdown (grep/find/cat/head/tail/sed/awk), each mapped to its native Claude Code tool (Grep/Glob/Read/Edit) |
| `causal:repeated_reads` | Same file read 4+ times in a session with large content |

### Workload detectors (Phase 2 + Phase 3)

| id | what it catches |
|---|---|
| `workload:high_volume_parallel_workload` | Projects with high parallel session volume (>10 sessions/day); emits cadence evidence + an optional local-model routing suggestion (not a savings claim) |
| `workload:possible_recurring_automation` | Multi-signal: high volume + short sessions + no tool-search + many hooks |

## Output schema

Key top-level fields:

| Field | Description |
|---|---|
| `self_audit` | Always first: status, reasons, files to fix, online diff, price coverage |
| `spend_estimate` | Local cost per model and `priced_token_pct`; `cost_usd: null` means unpriced |
| `accounting_basis` | Local deduplication stats: raw vs deduped records, sidechain count, event totals. `hook_events` is now populated — hook injections are parsed and counted. |
| `opportunity_ranking` | Ranked list of findings by `rank_signal_cost_usd` (descending). **Not additive** — entries may overlap. |
| `total_savings` | Always `status: "not_reported"` because ranking scopes overlap |
| `reconciliation` | Per-model comparison with `ccusage` over closed local days: `matched`, `diverged`, `not_compared`, `skipped`, or `failed` |
| `leaks` | Individual findings, each with a `basis` field (`spend`, `causal`, `workload`, or `mixed`) and `dollars_reliable` |
| `bottlenecks` | Top consumers by skill / plugin / agent / session-kind |

> Primary cost basis is local deduplicated assistant usage. Causal and workload
> events are parsed for attribution and workflow diagnosis only; their estimates
> are not additive spend.

## Attribution Pareto

`bottlenecks` ranks token consumers by skill, plugin, agent, and session-kind.
This is the attribution view the original token-audit concept does not provide.

## Privacy

All analysis is local. Payload content is inspected to extract names and sizes but is never persisted or emitted.
Nothing from the transcripts is sent anywhere. There are two external calls, and
`--offline` disables both: the optional `ccusage` baseline, and a plain GET of the public
[Claude pricing page](https://platform.claude.com/docs/en/about-claude/pricing) when the
self-audit sees a sign of staleness or `--self-check` is given.

## Credits

Concept and leak taxonomy adapted from
[token-audit](https://github.com/BayramAnnakov/token-audit-skill) by Bayram
Annakov. The implementation here is original. MIT — see [LICENSE](./LICENSE) for
both copyright lines.
