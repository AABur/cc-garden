---
name: burn-rate
description: >-
  Audit Claude Code token spend, read-only, and rank where tokens are leaking.
  Deduplicated transcript analysis with skill/plugin/MCP/agent attribution,
  exact per-model pricing, ccusage baseline, a self-audit that says when its own
  prices or log format are outdated, and concrete fixes — no config is ever
  modified and burn-rate writes no output files.

  Use when the user asks to audit token usage, find token leaks, understand why
  they are hitting weekly limits, or optimize Claude Code spend.

  Trigger on: "/burn-rate", "burn rate", "token audit", "where are my tokens
  going", "why am I hitting limits", "optimize my Claude Code", "token leak".

  Skip when: the user wants a luck/retrospective reflection (use lucky-break or
  retro), or wants to APPLY config changes (this skill only diagnoses).
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/audit.py *) Read Grep
disallowed-tools: Edit Write
---

# Burn Rate — Read-Only Token-Spend Audit

> Concept and leak taxonomy adapted from *token-audit* by Bayram Annakov —
> https://github.com/BayramAnnakov/token-audit-skill. This is an independent
> implementation.

Find where Claude Code tokens are leaking — and what to fix first. Read-only:
no settings, CLAUDE.md, hooks, or skills are modified, and burn-rate writes no
output files. All analysis is local and nothing from the transcripts leaves the
machine. There are two external calls, and `--offline` disables both:

- the optional `ccusage` baseline (via `npx`, which may create npm cache entries);
- one GET of the public [Claude pricing page](https://platform.claude.com/docs/en/about-claude/pricing),
  made only when the self-audit sees a sign of staleness or `--self-check` is given.

## Self-audit

Every run first checks whether burn-rate itself is still current. The result is the
first JSON field, `self_audit`, and must be the first block of the report.

| Status | Meaning |
|---|---|
| `OK` | No sign of staleness, or every sign was checked and is harmless (see `notes`) |
| `STALE` | Something lags behind, but the numbers in this report do not depend on it |
| `UNVERIFIED` | A sign fired and the official page could not be read, so it is unknown whether the prices are right |
| `NEEDS_FIX` | The numbers in this report are affected |

Signs, all checked without a network:

| Check | Sign |
|---|---|
| `unpriced_models` | A model (or its speed/region) has no price. Its cost is `null`, never 0 |
| `snapshot_age` | The price snapshot is older than 30 days |
| `ccusage_divergence` | Local estimate and ccusage differ by more than 2% and $0.10 for a model on closed days. Needs the ccusage baseline, otherwise `not_checked` |
| `log_format` | Unfamiliar record types, usage fields or usage values, or missing usage fields |
| `claude_code_version` | Logs come from a newer Claude Code than the one burn-rate was tested on |
| `reference_models` | Detectors compare against a model that is no longer the newest of its line |

Any sign triggers the online check, which compares local prices and the model list with
the official page line by line. A failed request gives `UNVERIFIED`, never `OK`.

burn-rate never edits itself. `files_to_fix` names what a maintainer has to change.

## What it measures

The audit builds three accounting ledgers from the local transcript store:

- **Spend ledger** — deduplicated assistant-turn usage (`message.id` +
  `requestId`). This is the primary cost basis. Claude Code writes each content block
  of a reply as its own record and repeats the reply's usage in it; that usage is
  counted once.
- **Causal ledger** — every tool call of every reply, plus hook and user events,
  parsed for attribution and workflow diagnosis. Estimates here identify *why* tokens
  were generated; they are not additive spend.
- **Workload ledger** — session-level metadata (volume, timing, parallelism)
  used to classify usage patterns.

Hook injections are now parsed from the transcript (`accounting_basis.hook_events`
is populated), and skill/plugin description tax — the description tokens that load
into context every turn — is measured as a config-level context-tax signal.

> Primary cost basis is local deduplicated assistant usage. Tool, hook, and user
> events are parsed for attribution and workflow diagnosis only; their estimates
> are not additive spend unless explicitly reconciled.

## CLI flags

| Flag | Default | Description |
|---|---|---|
| `--days N` | 7 | Look-back window in days |
| `--skip-ccusage` | off | Skip the `ccusage` baseline entirely |
| `--ccusage-timeout N` | 25 | Seconds to wait for `npx ccusage` before aborting |
| `--self-check` | off | Compare prices and models with the official page even if nothing looks stale |
| `--offline` | off | Make no external calls: no ccusage, no pricing page. Cannot be combined with `--self-check` |

## Key output fields

| Field | Description |
|---|---|
| `self_audit` | Always first: `status`, `reasons`, `files_to_fix`, `notes`, `checks`, `online_check.diff`, `price_coverage`, `dollar_estimates.reliable` |
| `spend_estimate` | Local cost per model and `priced_token_pct`, the share of tokens with a known price. `cost_usd: null` means unpriced |
| `accounting_basis` | Local deduplication stats: raw vs deduped records, sidechain count, event totals. `hook_events` is now populated — hook injections are parsed from the transcript and counted here. |
| `opportunity_ranking` | Ranked list of findings by `rank_signal_cost_usd` (descending). Not additive — entries may overlap. |
| `total_savings.status` | Always `"not_reported"` because ranking scopes overlap; no single total is meaningful |
| `reconciliation` | Per-model comparison with `ccusage` over closed local days: `matched`, `diverged`, `not_compared`, `skipped`, or `failed` |
| `leaks` | Individual findings, each with a `basis` field (`spend`, `causal`, `workload`, or `mixed`) and `dollars_reliable` |
| `bottlenecks` | Top consumers by skill / plugin / agent / session-kind (Pareto attribution) |

## Detectors

| id | ledger | what it catches |
|---|---|---|
| `model_routing:interactive_opus_simple` | spend | Opus on short interactive turns (excludes fan-out) |
| `model_routing:subagent_opus_simple` | spend | Opus on short background/subagent turns |
| `context:rot_zone` | spend | Turns past 400k context, the default auto-compact window: it was raised, is off, or the session was resumed past it |
| `cache:low_hit_ratio` | spend | Cache churn, cacheable-minimum aware |
| `cache:prefix_rewrite_after_pause` | spend | A >5-min pause between turns precedes a large cache-write (prefix rewrite); evidence includes peak-day token concentration |
| `claude_md:bloat` | spend | CLAUDE.md over ~2k tokens |
| `config:skill_description_tax` | mixed | Skill/plugin descriptions load every turn (tool-search does not defer them); measures that per-turn description tax |
| `causal:tool_output_bloat` | causal | Large tool_result text inflating per-session context; images and PDFs are counted separately, not measured |
| `causal:hook_injection_bloat` | causal | Hook-injected content imposing a recurring context tax (groups by hook_name + hook_event; flags per-turn SessionStart/UserPromptSubmit hooks) |
| `causal:bash_antipatterns` | causal | Per-command breakdown (grep/find/cat/head/tail/sed/awk), each mapped to its native Claude Code tool (Grep/Glob/Read/Edit) |
| `causal:repeated_reads` | causal | Same file read 4+ times in a session with large content |
| `workload:high_volume_parallel_workload` | workload | Projects with high parallel session volume (>10 sessions/day); emits cadence evidence + optional local-model routing suggestion |
| `workload:possible_recurring_automation` | workload | Multi-signal: high volume + short sessions + no tool-search + many hooks |

## Workflow

### Step 1: Run the audit

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/audit.py" --days 7
```

`${CLAUDE_SKILL_DIR}` resolves to this skill's directory. If — and only if — the
command fails with "No such file or directory" (the variable did not expand),
locate the script with `find ~/.claude -path '*burn-rate*/scripts/audit.py' | head -1`
and run that path. Pass `--days N` to change the window (default 7).

To skip the ccusage baseline: `--skip-ccusage`.
To set a custom timeout: `--ccusage-timeout 30`.
To verify prices against the official page: `--self-check`.
To forbid any external call: `--offline`.

### Step 2: Narrate the JSON as a report

Parse the JSON and write a tight report in the user's conversation language
(default English; for a Russian conversation, write the report in Russian — keep
technical terms like ccusage, /compact, CLAUDE.md, MCP untranslated).

Sections:
0. **Self-audit** — always first, from `self_audit`. Give the status and
   `price_coverage.priced_token_pct`. If the status is not `OK`, list each reason with
   the files to change, show every `online_check.diff` line, and say that the dollar
   estimates are unreliable; repeat that mark next to every dollar figure below. For
   `UNVERIFIED` say "not verified", never "fine". If the status is `OK`, one line is
   enough, plus any `notes`. Never edit the named files yourself.
1. **Spend summary** — from `ccusage` (total, by model, trend). If `ccusage_error`
   is set, say so and use the local `spend_estimate` instead. If `parser_errors` is
   non-empty, warn that some transcripts were skipped or partially unreadable, so
   the totals below may be incomplete.
2. **Where to look first (Pareto)** — from `bottlenecks`: top skills / plugins /
   agents / session-kinds by tokens. This is the attribution view the original
   skill lacks.
3. **Ranked opportunities** — from `opportunity_ranking`: for each entry show
   severity badge (🔴 critical / 🟡 warning / 🟢 suggestion), evidence bullets
   with numbers, tokens at stake, and the fix. Note that entries may overlap —
   do not sum them.
4. **One fix to apply this week** — the single highest-leverage action.

High-volume workload findings now carry cadence evidence (modal inter-session
interval + CV%, off-hours %, interactive share, sidechain share, top sessions) and
an optional `suggested_action` that may recommend routing an unattended batch job
to a local model (e.g. Ollama). Surface that suggestion as routing advice only — it
is explicitly not a token/cost savings claim.

### Step 3: Framing rules (read this)

- **Lead with tokens reclaimed/week and % category reduction**, not dollars.
- Most users are on a flat subscription — put `$` in parentheses labeled
  "reference only at API list pricing — your subscription is flat-fee", and
  translate to **plan headroom** where useful.
- Detector dollars are a **ranking signal**, not billing. The authoritative
  spend figure is the `ccusage` baseline.
- Note honestly: the 2k-token CLAUDE.md target is cited, not re-confirmed for
  2026; the "Opus on simple turns" signal uses output length as a weak proxy.

## What it does NOT do

- Never edits settings.json, CLAUDE.md, hooks, or skills.
- Never writes the report or any output file — chat output only.
- Never fixes itself: the self-audit reports which files need a change.
- Sends nothing from the transcripts anywhere. The only external calls are the optional
  `ccusage` baseline (may write npm cache) and a GET of the public pricing page when the
  self-audit needs it; `--offline` disables both.
