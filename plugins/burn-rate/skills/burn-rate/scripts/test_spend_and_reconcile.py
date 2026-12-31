# test_spend_and_reconcile.py
"""Local spend summary, price coverage, and the comparison with ccusage."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pricing  # noqa: E402
import reconcile  # noqa: E402
import spend  # noqa: E402
from jsonl_parser import Session, Turn, Usage  # noqa: E402

NOW = datetime(2026, 12, 31, 15, 0).astimezone()
OPUS, HAIKU = "claude-opus-5-6", "claude-haiku-5-5"


def _turn(model, days_ago=1, **usage):
    return Turn(uuid="u", message_id="m", request_id="r", session_id="s", cwd="/tmp/p",
                timestamp=NOW - timedelta(days=days_ago), model=model, usage=Usage(**usage))


def _sessions(*turns):
    return [Session(session_id="s", cwd="/tmp/p", turns=list(turns))]


def _ccusage(day, *rows, key="period"):
    return {"daily": [{key: day, "modelBreakdowns": [
        {"modelName": m, "cost": cost, "inputTokens": tokens, "outputTokens": 0,
         "cacheReadTokens": 0, "cacheCreationTokens": 0} for m, cost, tokens in rows]}]}


class TestSpendSummary(unittest.TestCase):
    def test_full_coverage(self):
        result = spend.summarize(_sessions(_turn(OPUS, input_tokens=1_000_000)), pricing.TABLE)
        self.assertEqual(result["priced_token_pct"], 100.0)
        self.assertEqual(result["unpriced_models"], [])
        self.assertGreater(result["by_model"][OPUS]["cost_usd"], 0)

    def test_unknown_model_is_unpriced_not_zero(self):
        result = spend.summarize(_sessions(
            _turn(OPUS, input_tokens=750), _turn("claude-nova-6", input_tokens=250)), pricing.TABLE)
        self.assertEqual(result["priced_token_pct"], 75.0)
        self.assertEqual(result["unpriced_tokens"], 250)
        self.assertEqual(result["unpriced_models"], ["claude-nova-6"])
        self.assertIsNone(result["by_model"]["claude-nova-6"]["cost_usd"])

    def test_a_sliver_of_unpriced_tokens_never_rounds_to_100(self):
        result = spend.summarize(_sessions(
            _turn(OPUS, input_tokens=10_000_000), _turn("claude-nova-6", input_tokens=1)), pricing.TABLE)
        self.assertLess(result["priced_token_pct"], 100.0)

    def test_synthetic_turns_and_empty_windows(self):
        result = spend.summarize(_sessions(_turn("<synthetic>")), pricing.TABLE)
        self.assertEqual(result["by_model"], {})
        self.assertIsNone(result["priced_token_pct"])


class TestReconcile(unittest.TestCase):
    def _compare(self, sessions, data, days=7):
        return reconcile.compare(sessions, data, days, pricing.TABLE, now=NOW)

    def test_only_fully_closed_days_are_compared(self):
        self.assertEqual(reconcile.closed_days(7, NOW),
                         ["2026-12-25", "2026-12-26", "2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30"])
        self.assertEqual(reconcile.closed_days(1, NOW), [])

    def test_matching_costs(self):
        # Opus 5.6 input: $4 per million.
        result = self._compare(_sessions(_turn(OPUS, input_tokens=1_000_000)),
                               _ccusage("2026-12-30", (OPUS, 4.0, 1_000_000)))
        self.assertEqual(result["status"], "matched")

    def test_todays_turns_are_ignored(self):
        result = self._compare(
            _sessions(_turn(OPUS, input_tokens=1_000_000), _turn(OPUS, days_ago=0, input_tokens=9_000_000)),
            _ccusage("2026-12-30", (OPUS, 4.0, 1_000_000)))
        self.assertEqual(result["status"], "matched")

    def test_price_divergence_with_equal_tokens(self):
        result = self._compare(_sessions(_turn(OPUS, input_tokens=1_000_000)),
                               _ccusage("2026-12-30", (OPUS, 5.0, 1_000_000)))
        self.assertEqual(result["status"], "diverged")
        row = result["models"][0]
        self.assertTrue(row["diverged"])
        self.assertTrue(row["tokens_match"])

    def test_small_model_error_is_not_hidden_by_the_total(self):
        # The real case: Haiku off by 2x while Opus dominates the bill.
        result = self._compare(
            _sessions(_turn(OPUS, input_tokens=50_000_000), _turn(HAIKU, input_tokens=600_000)),
            _ccusage("2026-12-30", (OPUS, 200.0, 50_000_000), (HAIKU, 0.06, 600_000)))
        self.assertEqual([r["model"] for r in result["models"] if r["diverged"]], [HAIKU])

    def test_noise_below_either_threshold_is_ignored(self):
        cases = {"under 2%": (1_000_000_000, 4050.0), "under 10 cents": (10_000, 0.08)}
        for case, (tokens, cost) in cases.items():
            with self.subTest(case=case):
                result = self._compare(_sessions(_turn(OPUS, input_tokens=tokens)),
                                       _ccusage("2026-12-30", (OPUS, cost, tokens)))
                self.assertEqual(result["status"], "matched")

    def test_missing_tokens_are_a_counting_problem(self):
        result = self._compare(_sessions(), _ccusage("2026-12-30", (OPUS, 4.0, 1_000_000)))
        self.assertEqual(result["status"], "diverged")
        self.assertFalse(result["models"][0]["tokens_match"])

    def test_other_agents_are_excluded(self):
        result = self._compare(_sessions(_turn(OPUS, input_tokens=1_000_000)),
                               _ccusage("2026-12-30", (OPUS, 4.0, 1_000_000), ("gpt-6.2-sol", 9.0, 5)))
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["excluded_non_claude_cost_usd"], 9.0)
        self.assertEqual(result["ccusage_claude_cost_usd"], 4.0)

    def test_locally_unpriced_models_are_left_to_the_unpriced_check(self):
        result = self._compare(_sessions(_turn("claude-nova-6", input_tokens=1_000_000)),
                               _ccusage("2026-12-30", ("claude-nova-6", 4.0, 1_000_000)))
        self.assertEqual(result["models"], [])
        self.assertEqual(result["status"], "not_compared")

    def test_nothing_to_compare_is_not_a_match(self):
        for data in ({"daily": []}, {}, {"daily": [{"totalCost": 1.0}]}, {"daily": "oops"}):
            with self.subTest(data=data):
                self.assertEqual(self._compare(_sessions(), data)["status"], "not_compared")
        one_day = self._compare(_sessions(_turn(OPUS, input_tokens=5)),
                                _ccusage("2026-12-30", (OPUS, 4.0, 5)), days=1)
        self.assertEqual(one_day["status"], "not_compared")

    def test_older_ccusage_date_key(self):
        result = self._compare(_sessions(_turn(OPUS, input_tokens=1_000_000)),
                               _ccusage("2026-12-30", (OPUS, 4.0, 1_000_000), key="date"))
        self.assertEqual(result["status"], "matched")


if __name__ == "__main__":
    unittest.main()
