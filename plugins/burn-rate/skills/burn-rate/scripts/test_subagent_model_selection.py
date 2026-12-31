# test_subagent_model_selection.py
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from jsonl_parser import Turn, Usage, Session  # noqa: E402
import pricing  # noqa: E402
from detectors import subagent_model_selection  # noqa: E402


def _opus(out, sidechain=False, kind=None):
    return Turn(uuid="u", message_id="m", request_id="r", session_id="s", cwd="/tmp/p",
                timestamp=None, model="claude-opus-4-8",
                usage=Usage(input_tokens=5, output_tokens=out, cache_read_tokens=1000),
                is_sidechain=sidechain, session_kind=kind)


class TestSubagentModelSelection(unittest.TestCase):
    def _sess(self, turns):
        s = Session(session_id="s", cwd="/tmp/p")
        s.turns = turns
        return s

    def test_flags_short_opus_sidechain(self):
        """Sidechain turns with short Opus output should produce a leak."""
        turns = [_opus(50, sidechain=True) for _ in range(15)]
        leaks = subagent_model_selection.detect([self._sess(turns)], [], None, pricing)
        self.assertEqual(len(leaks), 1)
        self.assertEqual(leaks[0].id, "model_routing:subagent_opus_simple")

    def test_flags_short_opus_bg(self):
        """Background (session_kind='bg') turns with short Opus output should produce a leak."""
        turns = [_opus(50, kind="bg") for _ in range(15)]
        leaks = subagent_model_selection.detect([self._sess(turns)], [], None, pricing)
        self.assertEqual(len(leaks), 1)
        self.assertEqual(leaks[0].id, "model_routing:subagent_opus_simple")

    def test_excludes_interactive_turns(self):
        """Interactive (non-sidechain, non-bg) turns must NOT be flagged — that is model_selection.py's job."""
        turns = [_opus(50) for _ in range(40)]
        leaks = subagent_model_selection.detect([self._sess(turns)], [], None, pricing)
        self.assertEqual(leaks, [])

    def test_below_min_count_no_flag(self):
        """Fewer than MIN_TURNS (10) matching turns should produce no leak."""
        turns = [_opus(50, sidechain=True) for _ in range(5)]
        leaks = subagent_model_selection.detect([self._sess(turns)], [], None, pricing)
        self.assertEqual(leaks, [])


class TestUnpricedAndReference(unittest.TestCase):
    def _detect(self, *models):
        turns = []
        for model in models:
            for _ in range(40):
                turn = _opus(50, sidechain=True)
                turn.model = model
                turns.append(turn)
        return subagent_model_selection.detect([Session(session_id="s", cwd="/tmp/p", turns=turns)], [], None, pricing)[0]

    def test_savings_are_positive_for_current_models(self):
        leak = self._detect("claude-opus-5-6")
        self.assertGreater(leak.est_weekly_cost_usd, 0)
        self.assertGreater(leak.est_weekly_savings_usd, 0)
        self.assertEqual(leak.reference_model, pricing.comparison_model("sonnet"))

    def test_unpriced_opus_reports_no_dollars_instead_of_negative_savings(self):
        leak = self._detect("claude-opus-99")
        self.assertIsNone(leak.est_weekly_cost_usd)
        self.assertIsNone(leak.est_weekly_savings_usd)
        self.assertGreater(leak.est_weekly_tokens, 0)
        self.assertIn("40 turns have no known price", " ".join(leak.evidence))

    def test_mixed_turns_price_only_the_known_ones(self):
        mixed = self._detect("claude-opus-5-6", "claude-opus-99")
        self.assertAlmostEqual(mixed.est_weekly_cost_usd, self._detect("claude-opus-5-6").est_weekly_cost_usd)


if __name__ == "__main__":
    unittest.main()
