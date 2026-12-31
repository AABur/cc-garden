# test_pricing.py
import re
import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pricing  # noqa: E402
from jsonl_parser import Turn, Usage  # noqa: E402

MILLION = 1_000_000


def _table(**overrides):
    data = {
        "verified_on": "2026-01-01",
        "source": "https://example.test/pricing",
        "source_markdown": "https://example.test/pricing.md",
        "inference_geo_multipliers": {"global": 1.0, "us": 1.1},
        "comparison_models": {"sonnet": "claude-sonnet-9"},
        "models": {
            "claude-sonnet-9": {
                "name": "Claude Sonnet 9", "aliases": ["claude-sonnet-9-20260101"],
                "cacheable_min": 512,
                "tiers": [{"up_to_prompt_tokens": None, "input": 2.0, "cache_write_5m": 2.5,
                           "cache_write_1h": 4.0, "cache_read": 0.1, "output": 10.0}],
                "fast": {"input": 4.0, "output": 20.0},
            },
            "claude-haiku-9": {
                "name": "Claude Haiku 9", "aliases": [], "cacheable_min": None,
                "tiers": [
                    {"up_to_prompt_tokens": 100_000, "input": 0.1, "cache_write_5m": 0.125,
                     "cache_write_1h": 0.2, "cache_read": 0.01, "output": 0.5},
                    {"up_to_prompt_tokens": None, "input": 0.5, "cache_write_5m": 0.625,
                     "cache_write_1h": 1.0, "cache_read": 0.05, "output": 2.5},
                ],
            },
        },
    }
    data.update(overrides)
    return pricing.PriceTable(data)


def _all_buckets():
    return pricing.TokenBreakdown(
        input_tokens=MILLION, output_tokens=MILLION, cache_write_5m_tokens=MILLION,
        cache_write_1h_tokens=MILLION, cache_read_tokens=MILLION)


class TestExactIds(unittest.TestCase):
    def test_each_bucket_uses_its_own_rate(self):
        # 2 + 10 + 2.5 + 4 + 0.1
        self.assertAlmostEqual(_table().estimate_cost(_all_buckets(), "claude-sonnet-9"), 18.6)

    def test_listed_alias_resolves(self):
        self.assertEqual(_table().canonical("claude-sonnet-9-20260101"), "claude-sonnet-9")

    def test_no_prefix_or_family_matching(self):
        table = _table()
        for model in ("claude-sonnet-9-1", "claude-sonnet", "claude-sonnet-9-20270101"):
            with self.subTest(model=model):
                self.assertIsNone(table.canonical(model))
                self.assertIsNone(table.estimate_cost(_all_buckets(), model))

    def test_unknown_model_is_unpriced_never_zero(self):
        for model in ("claude-nova-6", "gpt-5.4", None, ""):
            with self.subTest(model=model):
                self.assertIsNone(_table().estimate_cost(_all_buckets(), model))

    def test_synthetic_turns_are_free(self):
        self.assertEqual(_table().estimate_cost(_all_buckets(), "<synthetic>"), 0.0)


class TestPromptLengthTiers(unittest.TestCase):
    def test_exactly_at_the_limit_pays_the_lower_rate(self):
        b = pricing.TokenBreakdown(cache_read_tokens=100_000)
        self.assertAlmostEqual(_table().estimate_cost(b, "claude-haiku-9"), 0.001)

    def test_all_prompt_tokens_count_and_the_whole_request_moves_up(self):
        # 60k read + 30k write + 20k input = 110k prompt: every bucket at the upper tier.
        b = pricing.TokenBreakdown(input_tokens=20_000, cache_read_tokens=60_000,
                                   cache_write_1h_tokens=30_000, output_tokens=10_000)
        expected = (20_000 * 0.5 + 60_000 * 0.05 + 30_000 * 1.0 + 10_000 * 2.5) / MILLION
        self.assertAlmostEqual(_table().estimate_cost(b, "claude-haiku-9"), expected)

    def test_output_does_not_count_towards_the_limit(self):
        b = pricing.TokenBreakdown(input_tokens=50_000, output_tokens=90_000)
        expected = (50_000 * 0.1 + 90_000 * 0.5) / MILLION
        self.assertAlmostEqual(_table().estimate_cost(b, "claude-haiku-9"), expected)


class TestModifiers(unittest.TestCase):
    def test_fast_mode_scales_cache_rates_with_the_fast_input_price(self):
        # Fast input is 2x base, so cache rates double: 4 + 20 + 5 + 8 + 0.2
        cost = _table().estimate_cost(_all_buckets(), "claude-sonnet-9", speed="fast")
        self.assertAlmostEqual(cost, 37.2)

    def test_fast_mode_without_a_published_price_is_unpriced(self):
        self.assertIsNone(_table().estimate_cost(_all_buckets(), "claude-haiku-9", speed="fast"))

    def test_us_inference_multiplier(self):
        cost = _table().estimate_cost(_all_buckets(), "claude-sonnet-9", inference_geo="us")
        self.assertAlmostEqual(cost, 18.6 * 1.1)

    def test_unknown_modifier_values_are_unpriced(self):
        table = _table()
        self.assertIsNone(table.estimate_cost(_all_buckets(), "claude-sonnet-9", speed="turbo"))
        self.assertIsNone(table.estimate_cost(_all_buckets(), "claude-sonnet-9", inference_geo="mars"))


class TestTurnCost(unittest.TestCase):
    def _turn(self, **kw):
        return Turn(uuid="u", message_id="m", request_id="r", session_id="s", cwd="/tmp",
                    timestamp=None, usage=Usage(input_tokens=MILLION), **kw)

    def test_uses_the_turns_own_modifiers(self):
        turn = self._turn(model="claude-sonnet-9", speed="fast", inference_geo="us")
        self.assertAlmostEqual(_table().turn_cost(turn), 4.4)

    def test_repricing_for_another_model_assumes_standard_speed(self):
        turn = self._turn(model="claude-sonnet-9", speed="fast")
        self.assertAlmostEqual(_table().turn_cost(turn, model="claude-haiku-9"), 0.5)


class TestShippedData(unittest.TestCase):
    """Sanity of references/pricing.json itself; the values are checked by --self-check."""

    def test_snapshot_has_date_and_official_source(self):
        date.fromisoformat(pricing.TABLE.verified_on)
        self.assertTrue(pricing.TABLE.source.startswith("https://platform.claude.com/"))
        self.assertTrue(pricing.TABLE.source_markdown.startswith("https://platform.claude.com/"))

    def test_every_model_has_complete_ordered_tiers(self):
        for model, entry in pricing.TABLE.models.items():
            with self.subTest(model=model):
                limits = [tier["up_to_prompt_tokens"] for tier in entry["tiers"]]
                self.assertIsNone(limits[-1], "the last tier must be open-ended")
                self.assertEqual(limits[:-1], sorted(limits[:-1]))
                for tier in entry["tiers"]:
                    for rate in pricing.RATE_FIELDS:
                        self.assertGreater(tier[rate], 0)

    def test_models_the_old_table_got_wrong(self):
        b = pricing.TokenBreakdown(input_tokens=MILLION)
        for model in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"):
            self.assertGreater(pricing.TABLE.estimate_cost(b, model), 0)
        self.assertNotEqual(pricing.TABLE.estimate_cost(b, "claude-fable-5-2"),
                            pricing.TABLE.estimate_cost(b, "claude-fable-5"))

    def test_haiku_has_a_100k_step(self):
        tiers = pricing.TABLE.models["claude-haiku-5-5"]["tiers"]
        self.assertEqual([t["up_to_prompt_tokens"] for t in tiers], [100_000, None])

    def test_comparison_models_are_the_newest_of_their_line_in_the_table(self):
        self.assertEqual(pricing.TABLE.outdated_comparisons(pricing.TABLE.models), {})

    def test_detectors_do_not_hardcode_model_ids(self):
        for path in (HERE / "detectors").glob("*.py"):
            with self.subTest(path=path.name):
                self.assertIsNone(re.search(r"claude-[a-z]+-\d", path.read_text(encoding="utf-8")))


class TestLineAndVersion(unittest.TestCase):
    def test_parsing(self):
        cases = {
            "claude-opus-5-6": ("opus", (5, 6)),
            "claude-opus-5": ("opus", (5,)),
            "claude-opus-4-20250514": ("opus", (4,)),
            "claude-haiku-4-5-20251001": ("haiku", (4, 5)),
        }
        for model, expected in cases.items():
            with self.subTest(model=model):
                self.assertEqual(pricing.line_and_version(model), expected)
        for model in ("gpt-5.4", "<synthetic>", None, "claude-mythos-preview"):
            self.assertIsNone(pricing.line_and_version(model))

    def test_outdated_comparisons(self):
        table = _table()
        self.assertEqual(table.outdated_comparisons(["claude-sonnet-9", "claude-haiku-10"]), {})
        self.assertEqual(table.outdated_comparisons(["claude-sonnet-9-1", "claude-sonnet-10"]),
                         {"claude-sonnet-9": "claude-sonnet-10"})


if __name__ == "__main__":
    unittest.main()
