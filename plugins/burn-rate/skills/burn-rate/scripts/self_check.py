# self_check.py
"""Self-audit: has burn-rate itself fallen behind the models, prices or log format?

Local signs are checked on every run without a network. Any sign (or --self-check) then
triggers one comparison with the official pricing page. A sign alone does not change the
status; what it turns out to mean does:

    NEEDS_FIX   the numbers in this report are affected
    UNVERIFIED  a sign fired and the official page could not confirm or refute it
    STALE       something lags behind, but this report's numbers do not depend on it
    OK          no sign, or every sign was checked and found harmless (see notes)

The skill never edits itself: every reason names the files a maintainer has to change.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from datetime import date

import log_schema
import price_source

MAX_SNAPSHOT_AGE_DAYS = 30
SEVERITIES = ("NEEDS_FIX", "UNVERIFIED", "STALE")
CHECKS = ("unpriced_models", "snapshot_age", "ccusage_divergence", "log_format",
          "claude_code_version", "reference_models")

PRICES = "references/pricing.json"
SCHEMA = "references/log-schema.json"
PARSER = "scripts/jsonl_parser.py"
PRICING_CODE = "scripts/pricing.py"
CCUSAGE = "scripts/ccusage.py"
PAGE_READER = "scripts/price_source.py"
ALL_FILES = (PRICES, SCHEMA, PARSER, PRICING_CODE, CCUSAGE, PAGE_READER)


@dataclass
class Finding:
    check: str
    severity: str
    message: str
    files: list


@dataclass
class OnlineCheck:
    status: str                      # not_needed, verified, differences, unverified
    reason: str = ""
    differences: list = field(default_factory=list)
    newer_models: dict = field(default_factory=dict)


def _check_online(table, fetch) -> OnlineCheck:
    try:
        official = price_source.parse(fetch(table.source_markdown))
    except price_source.PriceSourceError as error:
        return OnlineCheck("unverified", reason=str(error))
    differences = price_source.compare(table.models, official)
    return OnlineCheck(
        "differences" if differences else "verified", differences=differences,
        newer_models=table.outdated_comparisons(map(price_source.model_id, official)))


def _unpriced(spend) -> list:
    if not spend["unpriced_models"]:
        return []
    names = ", ".join(spend["unpriced_models"])
    return [Finding("unpriced_models", "NEEDS_FIX",
                    f"no price for: {names} (or for the speed/region it ran with); only "
                    f"{spend['priced_token_pct']}% of tokens are priced", [PRICES])]


def _log_format(schema: dict, seen) -> list:
    findings = []

    def add(severity, names, text, files):
        if names:
            findings.append(Finding("log_format", severity, f"{text}: {', '.join(sorted(names))}", files))

    unknown_types = set(seen.record_types) - set(schema["record_types"])
    add("NEEDS_FIX", unknown_types & seen.types_with_tokens,
        "unfamiliar record types that carry token counts, possibly uncounted spend", [PARSER, SCHEMA])
    replies = seen.assistant_replies
    add("NEEDS_FIX", [f"{name} (absent in {replies - seen.usage_fields[name]} of {replies} records)"
                      for name in schema["required_usage_fields"] if seen.usage_fields[name] < replies],
        "usage fields the parser relies on are missing and were read as 0", [PARSER, SCHEMA])
    add("NEEDS_FIX", [f"{name}={value}" for name, values in seen.usage_values.items()
                      for value in values if value not in schema["known_usage_values"].get(name, [value])],
        "usage values that may be billed differently", [PRICING_CODE, PRICES, SCHEMA])
    add("STALE", unknown_types - seen.types_with_tokens, "unfamiliar record types without token counts", [SCHEMA])
    add("STALE", set(seen.usage_fields) - set(schema["known_usage_fields"]), "unfamiliar usage fields", [SCHEMA])
    return findings


def _is_newer(seen_version, tested_version) -> bool:
    seen, tested = log_schema.version_key(seen_version), log_schema.version_key(tested_version)
    return bool(seen and tested and seen > tested)


def _divergence(rows: list, online: OnlineCheck) -> list:
    """Same tokens but different dollars is a price question, which the official page
    settles. Different tokens means one side counts replies wrongly."""
    findings = []
    disputed = {d.model for d in online.differences}
    for row in rows:
        text = (f"{row['model']}: local ${row['local_usd']:.2f} vs ccusage ${row['ccusage_usd']:.2f} "
                "on closed days")
        if not row["tokens_match"]:
            finding = ("NEEDS_FIX", f"{text}; token counts differ too, check the parser", [PARSER, SCHEMA])
        elif online.status == "unverified":
            finding = ("UNVERIFIED", f"{text}; token counts agree, unclear whose price is wrong", [PRICES, CCUSAGE])
        elif row["model"] in disputed:
            finding = ("NEEDS_FIX", f"{text}; the official page disagrees with the local price", [PRICES])
        else:
            finding = ("STALE", f"{text}; the official page confirms the local price, so ccusage "
                                "lags behind: update its pinned version", [CCUSAGE])
        findings.append(Finding("ccusage_divergence", *finding))
    return findings


def _reference_models(outdated: dict, leaks) -> list:
    used = {leak.reference_model for leak in leaks}
    return [Finding("reference_models", "NEEDS_FIX" if old in used else "STALE",
                    f"detectors compare against {old}, but {new} is newer", [PRICES])
            for old, new in outdated.items()]


def _online_findings(online: OnlineCheck, used_models: set) -> list:
    if online.status == "unverified":
        return [Finding("online_check", "UNVERIFIED",
                        f"prices and model list were not verified: {online.reason}", [])]
    findings = []
    for severity, affected in (("NEEDS_FIX", True), ("STALE", False)):
        models = sorted({d.model for d in online.differences if (d.model in used_models) is affected})
        if models:
            scope = "used in this report" if affected else "not used in this report"
            findings.append(Finding("online_check", severity,
                                    f"official prices differ for models {scope}: {', '.join(models)}", [PRICES]))
    return findings


def _summary(status: str, spend: dict) -> str:
    coverage = spend["priced_token_pct"]
    covered = "no token usage found" if coverage is None else f"prices cover {coverage}% of tokens"
    if status == "OK":
        return f"OK: {covered}"
    return f"{status}: dollar estimates are unreliable; {covered}"


def run(*, table, schema: dict, observation, spend: dict, reconciliation: dict, leaks: list,
        today: date, force_online: bool = False, offline: bool = False,
        fetch=price_source.fetch) -> dict:
    age = (today - date.fromisoformat(table.verified_on)).days
    tested = schema["verified_claude_code_version"]
    diverged = [row for row in reconciliation["models"] if row["diverged"]]
    unpriced, log_format = _unpriced(spend), _log_format(schema, observation)
    outdated = table.outdated_comparisons(spend["by_model"])
    signs = {
        "unpriced_models": bool(unpriced),
        "snapshot_age": age > MAX_SNAPSHOT_AGE_DAYS,
        "ccusage_divergence": bool(diverged),
        "log_format": bool(log_format),
        "claude_code_version": _is_newer(observation.newest_version, tested),
        "reference_models": bool(outdated),
    }

    triggered_by = [name for name in CHECKS if signs[name]] + (["--self-check"] if force_online else [])
    if not triggered_by:
        online = OnlineCheck("not_needed")
    elif offline:
        online = OnlineCheck("unverified", reason="network use is disabled (--offline)")
    else:
        online = _check_online(table, fetch)

    outdated = {**outdated, **online.newer_models}
    signs["reference_models"] = bool(outdated)
    used_models = {table.canonical(m) or m for m in spend["by_model"]} | {leak.reference_model for leak in leaks}
    findings = (unpriced + log_format + _divergence(diverged, online)
                + _reference_models(outdated, leaks) + _online_findings(online, used_models))
    notes = []
    if signs["snapshot_age"]:
        text = f"the price snapshot is {age} days old (limit {MAX_SNAPSHOT_AGE_DAYS})"
        if online.status == "verified":
            notes.append(Finding("snapshot_age", "NOTE",
                                 f"{text}, but the official page confirms every price: update verified_on", [PRICES]))
        elif online.status == "differences":
            findings.append(Finding("snapshot_age", "STALE", f"{text} and no longer matches the official page",
                                    [PRICES]))
        else:
            findings.append(Finding("snapshot_age", "UNVERIFIED", text, [PRICES]))
    if signs["claude_code_version"]:
        verdict = "see log_format" if log_format else "the log format still matches: update the tested version"
        notes.append(Finding("claude_code_version", "NOTE",
                             f"logs were written by Claude Code {observation.newest_version}, tested up to "
                             f"{tested}; {verdict}", [SCHEMA]))
    if reconciliation["status"] not in ("matched", "diverged"):
        notes.append(Finding("ccusage_divergence", "NOTE",
                             f"not checked: the ccusage comparison is {reconciliation['status']}", []))

    findings.sort(key=lambda f: SEVERITIES.index(f.severity))
    status = findings[0].severity if findings else "OK"
    checks = {name: "triggered" if signs[name] else "ok" for name in CHECKS}
    if reconciliation["status"] not in ("matched", "diverged"):
        checks["ccusage_divergence"] = "not_checked"
    return {
        "status": status,
        "summary": _summary(status, spend),
        "reasons": [asdict(f) for f in findings],
        "files_to_fix": list(dict.fromkeys(path for f in findings for path in f.files)),
        "files_note": "paths are relative to the skill directory; change them in the plugin's source "
                      "repository, not in the installed copy",
        "notes": [{key: value for key, value in asdict(f).items() if key != "severity"} for f in notes],
        "checks": checks,
        "online_check": {
            "status": online.status, "reason": online.reason, "triggered_by": triggered_by,
            "source": table.source, "diff": [d.line for d in online.differences],
            "scope": "model list, token prices, prompt-length tiers, fast-mode prices; "
                     "not cacheable minimums or regional multipliers",
        },
        "price_coverage": {
            "priced_token_pct": spend["priced_token_pct"], "unpriced_tokens": spend["unpriced_tokens"],
            "unpriced_models": spend["unpriced_models"], "snapshot_date": table.verified_on,
        },
        "dollar_estimates": {
            "reliable": status == "OK",
            "note": "" if status == "OK" else "treat every dollar figure below as unreliable until the reasons are fixed",
        },
    }
