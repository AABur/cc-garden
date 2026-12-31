# test_self_check.py
"""The self-audit: every staleness sign, its resolution online, and the network failing."""
import copy
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import price_source  # noqa: E402
import pricing  # noqa: E402
import self_check  # noqa: E402
import spend  # noqa: E402
from detectors import Leak  # noqa: E402
from jsonl_parser import Session, Turn, Usage  # noqa: E402
from log_schema import SchemaObservation  # noqa: E402

VERIFIED = date(2026, 12, 1)
HEADER = ("| Model | Base input tokens | 5m cache writes | 1h cache writes "
          "| Cache hits and refreshes | Output tokens |\n|---|---|---|---|---|---|\n")
OPUS_ROW = "| Claude Opus 9 | $4 / MTok | $5 / MTok | $8 / MTok | $0.20 / MTok | $20 / MTok |\n"
SONNET_ROW = "| Claude Sonnet 9 | $2 / MTok | $2.50 / MTok | $4 / MTok | $0.10 / MTok | $10 / MTok |\n"
FAST = "\n### Fast mode pricing\n\n| Model | Input | Output |\n|---|---|---|\n| Claude Opus 9 | $8 / MTok | $40 / MTok |\n"
PAGE = "## Model pricing\n\n" + HEADER + OPUS_ROW + SONNET_ROW + FAST

SCHEMA = {
    "verified_claude_code_version": "2.1.100",
    "verified_on": "2026-12-01",
    "record_types": ["assistant", "user"],
    "required_usage_fields": ["input_tokens"],
    "known_usage_fields": ["input_tokens", "speed"],
    "known_usage_values": {"speed": ["standard", "fast"]},
}


def _tier(*rates):
    return [{"up_to_prompt_tokens": None, **dict(zip(pricing.RATE_FIELDS, rates))}]


TABLE_DATA = {
    "verified_on": VERIFIED.isoformat(),
    "source": "https://example.test/pricing",
    "source_markdown": "https://example.test/pricing.md",
    "inference_geo_multipliers": {"global": 1.0},
    "comparison_models": {"sonnet": "claude-sonnet-9"},
    "models": {
        "claude-opus-9": {"name": "Claude Opus 9", "aliases": [], "cacheable_min": 512,
                          "tiers": _tier(4, 5, 8, 0.2, 20), "fast": {"input": 8, "output": 40}},
        "claude-sonnet-9": {"name": "Claude Sonnet 9", "aliases": [], "cacheable_min": 512,
                            "tiers": _tier(2, 2.5, 4, 0.1, 10)},
    },
}


class Fetch:
    """Stands in for price_source.fetch and records whether it was called."""

    def __init__(self, page=PAGE, error=None):
        self.page, self.error, self.urls = page, error, []

    def __call__(self, url):
        self.urls.append(url)
        if self.error:
            raise price_source.PriceSourceError(self.error)
        return self.page


def _run(models=("claude-opus-9",), fetch=None, age_days=1, observation=None,
         reconciliation=None, leaks=(), table=None, **kw):
    table = table or pricing.PriceTable(copy.deepcopy(TABLE_DATA))
    turns = [Turn(uuid="u", message_id=str(i), request_id="r", session_id="s", cwd="/p", timestamp=None,
                  model=m, usage=Usage(input_tokens=1000)) for i, m in enumerate(models)]
    summary = spend.summarize([Session(session_id="s", turns=turns)], table)
    fetch = fetch or Fetch()
    result = self_check.run(
        table=table, schema=SCHEMA, observation=observation or SchemaObservation(), spend=summary,
        reconciliation=reconciliation or {"status": "matched", "models": []}, leaks=list(leaks),
        today=VERIFIED + timedelta(days=age_days), fetch=fetch, **kw)
    json.dumps(result)
    return result, fetch


def _reasons(result, check):
    return [r for r in result["reasons"] if r["check"] == check]


def _routing_leak():
    return Leak(id="model_routing:x", title="t", severity="warning", category="model",
                reference_model="claude-sonnet-9")


def _diverged(tokens_match):
    return {"status": "diverged", "models": [{
        "model": "claude-opus-9", "local_usd": 4.0, "ccusage_usd": 8.0, "diff_pct": -50.0,
        "tokens_match": tokens_match, "diverged": True}]}


class TestHealthy(unittest.TestCase):
    def test_ok_without_any_network_call(self):
        result, fetch = _run()
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["files_to_fix"], [])
        self.assertTrue(result["dollar_estimates"]["reliable"])
        self.assertEqual(result["online_check"]["status"], "not_needed")
        self.assertEqual(fetch.urls, [])

    def test_forced_check_confirms_prices(self):
        result, fetch = _run(force_online=True)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["online_check"]["status"], "verified")
        self.assertEqual(fetch.urls, ["https://example.test/pricing.md"])


class TestUnpricedModel(unittest.TestCase):
    def test_made_up_model_needs_fix(self):
        result, fetch = _run(models=("claude-opus-9", "claude-nova-6"))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertIn("claude-nova-6", _reasons(result, "unpriced_models")[0]["message"])
        self.assertIn("references/pricing.json", result["files_to_fix"])
        self.assertEqual(result["price_coverage"]["priced_token_pct"], 50.0)
        self.assertFalse(result["dollar_estimates"]["reliable"])
        self.assertEqual(len(fetch.urls), 1, "an unpriced model triggers the online check")

    def test_still_needs_fix_when_the_network_is_down(self):
        result, _ = _run(models=("claude-nova-6",), fetch=Fetch(error="no route"))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertEqual(result["online_check"]["status"], "unverified")

    def test_official_price_is_shown_when_the_page_has_it(self):
        row = "| Claude Nova 6 | $1 / MTok | $1.25 / MTok | $2 / MTok | $0.10 / MTok | $5 / MTok |\n"
        result, _ = _run(models=("claude-nova-6",), fetch=Fetch(PAGE.replace(SONNET_ROW, SONNET_ROW + row)))
        self.assertTrue(any("claude-nova-6" in line and "$1" in line for line in result["online_check"]["diff"]))


class TestSnapshotAge(unittest.TestCase):
    def test_30_days_is_still_fresh(self):
        result, fetch = _run(age_days=30)
        self.assertEqual((result["status"], fetch.urls), ("OK", []))

    def test_old_but_confirmed_online_is_ok_with_a_note(self):
        result, fetch = _run(age_days=31)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(len(fetch.urls), 1)
        note = next(n for n in result["notes"] if n["check"] == "snapshot_age")
        self.assertEqual(note["files"], ["references/pricing.json"])

    def test_old_and_network_down_is_unverified(self):
        result, _ = _run(age_days=31, fetch=Fetch(error="timed out"))
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIn("timed out", result["online_check"]["reason"])
        self.assertFalse(result["dollar_estimates"]["reliable"])

    def test_old_and_page_unreadable_is_unverified(self):
        result, _ = _run(age_days=31, fetch=Fetch("<html>redesigned</html>"))
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_old_and_offline_is_unverified_without_a_call(self):
        result, fetch = _run(age_days=31, offline=True)
        self.assertEqual((result["status"], fetch.urls), ("UNVERIFIED", []))


class TestOnlineDifferences(unittest.TestCase):
    CHANGED = PAGE.replace("$20 / MTok", "$25 / MTok")

    def test_changed_price_of_a_used_model_needs_fix(self):
        result, _ = _run(force_online=True, fetch=Fetch(self.CHANGED))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertEqual(result["online_check"]["status"], "differences")
        self.assertEqual(result["online_check"]["diff"],
                         ["claude-opus-9 output: local $20 -> official $25"])

    def test_changed_price_of_an_unused_model_is_stale(self):
        result, _ = _run(models=("claude-sonnet-9",), force_online=True, fetch=Fetch(self.CHANGED))
        self.assertEqual(result["status"], "STALE")

    def test_changed_price_of_the_comparison_model_needs_fix_only_if_a_finding_used_it(self):
        page = PAGE.replace("$10 / MTok", "$12 / MTok")
        self.assertEqual(_run(force_online=True, fetch=Fetch(page))[0]["status"], "STALE")
        self.assertEqual(_run(force_online=True, fetch=Fetch(page), leaks=[_routing_leak()])[0]["status"],
                         "NEEDS_FIX")


class TestCcusageDivergence(unittest.TestCase):
    def test_same_tokens_and_confirmed_prices_mean_ccusage_lags(self):
        result, fetch = _run(reconciliation=_diverged(tokens_match=True))
        self.assertEqual(len(fetch.urls), 1)
        self.assertEqual(result["status"], "STALE")
        self.assertEqual(_reasons(result, "ccusage_divergence")[0]["files"], ["scripts/ccusage.py"])

    def test_same_tokens_and_wrong_local_price_needs_fix(self):
        result, _ = _run(reconciliation=_diverged(tokens_match=True),
                         fetch=Fetch(TestOnlineDifferences.CHANGED))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertEqual(_reasons(result, "ccusage_divergence")[0]["files"], ["references/pricing.json"])

    def test_same_tokens_and_no_network_is_unverified(self):
        result, _ = _run(reconciliation=_diverged(tokens_match=True), fetch=Fetch(error="down"))
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_different_tokens_point_at_the_parser(self):
        result, _ = _run(reconciliation=_diverged(tokens_match=False))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertIn("scripts/jsonl_parser.py", _reasons(result, "ccusage_divergence")[0]["files"])

    def test_skipped_comparison_is_reported_as_not_checked(self):
        for status in ("skipped", "failed", "not_compared"):
            with self.subTest(status=status):
                result, _ = _run(reconciliation={"status": status, "models": []})
                self.assertEqual(result["checks"]["ccusage_divergence"], "not_checked")


class TestLogFormat(unittest.TestCase):
    def _observe(self, *records):
        observation = SchemaObservation()
        for record in records:
            observation.observe(record)
        return observation

    def _assistant(self, **usage):
        return {"type": "assistant", "message": {"model": "claude-opus-9", "usage": usage}}

    def test_unknown_record_type_without_tokens_is_stale(self):
        result, fetch = _run(observation=self._observe({"type": "sparkle", "value": 1}))
        self.assertEqual(result["status"], "STALE")
        self.assertIn("sparkle", _reasons(result, "log_format")[0]["message"])
        self.assertEqual(result["files_to_fix"], ["references/log-schema.json"])
        self.assertEqual(len(fetch.urls), 1)

    def test_unknown_record_type_carrying_tokens_needs_fix(self):
        record = {"type": "sparkle", "payload": [{"usage": {"output_tokens": 5}}]}
        result, _ = _run(observation=self._observe(record))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertIn("scripts/jsonl_parser.py", result["files_to_fix"])

    def test_missing_usage_field_needs_fix(self):
        result, _ = _run(observation=self._observe(self._assistant(speed="standard")))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertIn("input_tokens", _reasons(result, "log_format")[0]["message"])

    def test_missing_usage_object_needs_fix(self):
        record = {"type": "assistant", "message": {"model": "claude-opus-9"}}
        self.assertEqual(_run(observation=self._observe(record))[0]["status"], "NEEDS_FIX")

    def test_unknown_usage_field_is_stale(self):
        result, _ = _run(observation=self._observe(self._assistant(input_tokens=1, quantum_tokens=2)))
        self.assertEqual(result["status"], "STALE")

    def test_unknown_usage_value_needs_fix(self):
        result, _ = _run(observation=self._observe(self._assistant(input_tokens=1, speed="turbo")))
        self.assertEqual(result["status"], "NEEDS_FIX")
        self.assertIn("turbo", _reasons(result, "log_format")[0]["message"])

    def test_synthetic_messages_are_not_judged(self):
        record = {"type": "assistant", "message": {"model": "<synthetic>", "usage": {}}}
        self.assertEqual(_run(observation=self._observe(record))[0]["status"], "OK")


class TestClaudeCodeVersion(unittest.TestCase):
    def _observation(self, version):
        observation = SchemaObservation()
        observation.observe({"type": "user", "version": version})
        return observation

    def test_newer_version_with_known_format_is_a_note(self):
        result, fetch = _run(observation=self._observation("2.1.101"))
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["checks"]["claude_code_version"], "triggered")
        self.assertEqual(len(fetch.urls), 1)
        note = next(n for n in result["notes"] if n["check"] == "claude_code_version")
        self.assertIn("2.1.101", note["message"])
        self.assertEqual(note["files"], ["references/log-schema.json"])

    def test_versions_compare_as_numbers(self):
        for version in ("2.1.100", "2.1.99", "1.9.900", "garbage"):
            with self.subTest(version=version):
                result, fetch = _run(observation=self._observation(version))
                self.assertEqual((result["checks"]["claude_code_version"], fetch.urls), ("ok", []))

    def test_newer_version_and_no_network_is_unverified(self):
        result, _ = _run(observation=self._observation("2.2.0"), fetch=Fetch(error="down"))
        self.assertEqual(result["status"], "UNVERIFIED")


class TestReferenceModels(unittest.TestCase):
    def test_newer_model_in_the_logs(self):
        result, _ = _run(models=("claude-sonnet-9-1",))
        self.assertIn("claude-sonnet-9-1", _reasons(result, "reference_models")[0]["message"])

    def _with_newer_row(self, **kw):
        row = SONNET_ROW.replace("Sonnet 9", "Sonnet 9.1")
        return _run(force_online=True, fetch=Fetch(PAGE.replace(SONNET_ROW, SONNET_ROW + row)), **kw)[0]

    def test_newer_model_on_the_page_is_stale(self):
        result = self._with_newer_row()
        self.assertEqual(result["status"], "STALE")
        self.assertEqual(result["checks"]["reference_models"], "triggered")

    def test_newer_model_needs_fix_when_a_finding_relied_on_the_old_one(self):
        self.assertEqual(self._with_newer_row(leaks=[_routing_leak()])["status"], "NEEDS_FIX")


class TestReportShape(unittest.TestCase):
    def test_reasons_are_sorted_most_severe_first_and_files_are_unique(self):
        observation = SchemaObservation()
        observation.observe({"type": "sparkle"})
        result, _ = _run(models=("claude-nova-6",), observation=observation, fetch=Fetch(error="down"))
        self.assertEqual([r["severity"] for r in result["reasons"]], ["NEEDS_FIX", "UNVERIFIED", "STALE"])
        self.assertEqual(len(result["files_to_fix"]), len(set(result["files_to_fix"])))

    def test_every_named_file_exists(self):
        skill_dir = HERE.parent
        for path in self_check.ALL_FILES:
            self.assertTrue((skill_dir / path).is_file(), path)


if __name__ == "__main__":
    unittest.main()
