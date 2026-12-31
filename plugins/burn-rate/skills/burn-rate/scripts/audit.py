# audit.py
"""burn-rate orchestrator. Read-only token-spend audit -> JSON on stdout.

Runs ccusage for the spend baseline, parses deduped transcripts, inventories config,
computes attribution Pareto, runs the leak detectors, and audits itself: whether its own
prices, model list and log format are still current. The SKILL.md body narrates the JSON
in the user's language. burn-rate writes nothing. Its only external calls are ccusage
(via npx, which may create npm cache entries) and a GET of the public pricing page when a
staleness sign fires or --self-check is given; --offline disables both.
"""
from __future__ import annotations
import argparse
import importlib
import json
from dataclasses import asdict, is_dataclass
from datetime import date

import ccusage
import config_inspector
import jsonl_parser
import log_schema
import price_source
import pricing
import attribution
import reconcile
import self_check
import spend
from detectors import DETECTOR_MODULES

# Resolve detector modules at import time so tests can patch audit._DETECTOR_MODULES.
_DETECTOR_MODULES = [importlib.import_module(mod) for mod in DETECTOR_MODULES]


def _dollars(value: float | None) -> float:
    """Sort key: an unknown price ranks last, it is not a zero-cost finding."""
    return float("-inf") if value is None else value


def _reconciliation(sessions, ccusage_data, ccusage_error, skipped: bool, days: int) -> dict:
    if ccusage_data is not None:
        return reconcile.compare(sessions, ccusage_data, days, pricing.TABLE)
    status = "skipped" if skipped else "failed"
    return {"status": status, "note": f"no ccusage baseline ({ccusage_error}); local analysis does not need it",
            "models": []}


def run_audit(days: int = 7, skip_ccusage: bool = False, ccusage_timeout: int = 25,
              self_check_online: bool = False, offline: bool = False) -> dict:
    skip_ccusage = skip_ccusage or offline
    if skip_ccusage:
        ccusage_data, ccusage_error = None, "skipped"
    else:
        ccusage_data, ccusage_error = ccusage.run_daily(days=days, timeout=ccusage_timeout)
    sessions, causal_events, parse_stats, parser_errors = jsonl_parser.parse_all(since_days=days)
    config = config_inspector.build_snapshot()

    leaks, detector_errors = [], []
    for mod in _DETECTOR_MODULES:
        try:
            leaks.extend(mod.detect(sessions, causal_events, config, pricing))
        except Exception as e:
            detector_errors.append(f"{mod.__name__}: {type(e).__name__}: {e}")
    leaks.sort(key=lambda leak: _dollars(leak.est_weekly_savings_usd), reverse=True)

    bottlenecks = {
        "by_skill": attribution.top_n(attribution.by_dimension(sessions, "attribution_skill")),
        "by_plugin": attribution.top_n(attribution.by_dimension(sessions, "attribution_plugin")),
        "by_agent": attribution.top_n(attribution.by_dimension(sessions, "attribution_agent")),
        "by_session_kind": attribution.top_n(attribution.by_dimension(sessions, "session_kind")),
    }

    model_mix: dict = {}
    for s in sessions:
        for m, c in s.models_used.items():
            model_mix[m] = model_mix.get(m, 0) + c

    accounting_basis = {
        "primary": "local_deduped_transcript_usage",
        "raw_assistant_records": parse_stats.raw_assistant_records,
        "deduped_assistant_requests": parse_stats.deduped_assistant_requests,
        "duplicates_removed": parse_stats.duplicates_removed,
        "sidechain_records": parse_stats.sidechain_assistant_records,
        "user_tool_events": parse_stats.user_tool_events,
        "hook_events": parse_stats.hook_events,
        "total_parsed_events": parse_stats.total_parsed_events,
        "note": (
            "Spend calculations use deduplicated assistant usage records. "
            "Workflow diagnostics use the event stream."
        ),
    }

    spend_estimate = spend.summarize(sessions, pricing.TABLE)
    reconciliation = _reconciliation(sessions, ccusage_data, ccusage_error, skip_ccusage, days)
    self_audit = self_check.run(
        table=pricing.TABLE, schema=log_schema.BASELINE, observation=parse_stats.schema,
        spend=spend_estimate, reconciliation=reconciliation, leaks=leaks, today=date.today(),
        force_online=self_check_online, offline=offline, fetch=price_source.fetch)
    dollars_reliable = self_audit["dollar_estimates"]["reliable"]

    return {
        "self_audit": self_audit,
        "summary": {
            "window_days": days,
            "session_count": len(sessions),
            "turn_count": sum(s.deduped_turn_count for s in sessions),
            "model_mix": model_mix,
            "tool_search_enabled": config.tool_search_enabled,
            "tool_search_mode": config.tool_search_mode,
            "hooks": len(config.hooks),
            "skills_installed": config.skill_count,
            "mcp_servers": len(config.mcp_servers),
            "plugins": len(config.plugins),
        },
        "ccusage": ccusage_data,
        "ccusage_error": ccusage_error,
        "reconciliation": reconciliation,
        "spend_estimate": spend_estimate,
        "accounting_basis": accounting_basis,
        "parser_errors": parser_errors,
        "detector_errors": detector_errors,
        "bottlenecks": bottlenecks,
        "leaks": [{**(asdict(leak) if is_dataclass(leak) else leak), "dollars_reliable": dollars_reliable}
                  for leak in leaks],
        "opportunity_ranking": sorted(
            [
                {
                    "id": leak.id,
                    "rank_signal_tokens": leak.est_weekly_tokens,
                    "rank_signal_cost_usd": leak.est_weekly_cost_usd,
                    "dollars_reliable": dollars_reliable,
                    "additive": leak.additive,
                    "overlap_group": leak.overlap_group,
                }
                for leak in leaks
            ],
            key=lambda x: _dollars(x["rank_signal_cost_usd"]),
            reverse=True,
        ),
        "total_savings": {
            "status": "not_reported",
            "reason": "detector scopes overlap; summing them would overstate recoverable spend",
        },
        "pricing_snapshot_date": pricing.TABLE.verified_on,
    }


def main():
    ap = argparse.ArgumentParser(description="Audit Claude Code token usage (read-only).")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--skip-ccusage", action="store_true",
                    help="Skip the ccusage baseline (the pricing page may still be read, see --offline).")
    ap.add_argument("--ccusage-timeout", type=int, default=25,
                    help="Seconds to wait for ccusage before giving up (default: 25).")
    network = ap.add_mutually_exclusive_group()
    network.add_argument("--self-check", action="store_true",
                         help="Compare local prices and models with the official pricing page even if "
                              "nothing looks stale.")
    network.add_argument("--offline", action="store_true",
                         help="Make no external calls: no ccusage and no pricing page.")
    args = ap.parse_args()
    print(json.dumps(
        run_audit(days=args.days, skip_ccusage=args.skip_ccusage, ccusage_timeout=args.ccusage_timeout,
                  self_check_online=args.self_check, offline=args.offline),
        indent=2, default=str,
    ))


if __name__ == "__main__":
    main()
