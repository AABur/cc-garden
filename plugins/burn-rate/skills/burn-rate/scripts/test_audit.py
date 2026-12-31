# test_audit.py
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audit  # noqa: E402
import jsonl_parser as jp  # noqa: E402
import price_source  # noqa: E402
from detectors import Leak  # noqa: E402


def _empty_stats():
    return jp.ParseStats()


def _make_leak(id_, cost_usd, savings_usd):
    return Leak(
        id=id_,
        title=f"Leak {id_}",
        severity="warning",
        category="test",
        est_weekly_cost_usd=cost_usd,
        est_weekly_savings_usd=savings_usd,
    )


class TestAudit(unittest.TestCase):
    def test_run_audit_shape(self):
        with mock.patch("audit.jsonl_parser.parse_all", return_value=([], [], _empty_stats(), [])), \
             mock.patch("audit.ccusage.run_daily", return_value=(None, "ccusage skipped")), \
             mock.patch("audit.config_inspector.build_snapshot",
                        return_value=mock.Mock(tool_search_enabled=True, tool_search_mode="default",
                                               hooks=[], mcp_servers=[], plugins=[], skill_count=0,
                                               claude_md_tokens={})):
            result = audit.run_audit(days=7)
        for key in ("summary", "ccusage_error", "parser_errors", "bottlenecks",
                    "leaks", "opportunity_ranking", "total_savings", "detector_errors"):
            self.assertIn(key, result)
        self.assertNotIn("total_weekly_savings_usd", result)
        self.assertIsInstance(result["opportunity_ranking"], list)
        self.assertEqual(result["total_savings"]["status"], "not_reported")
        # Must be JSON-serializable
        json.dumps(result, default=str)

    def test_parser_errors_surface_in_output(self):
        errors = ["foo.jsonl: 3 unparseable line(s)", "bar.jsonl: PermissionError"]
        with mock.patch("audit.jsonl_parser.parse_all", return_value=([], [], _empty_stats(), errors)), \
             mock.patch("audit.ccusage.run_daily", return_value=(None, "ccusage skipped")), \
             mock.patch("audit.config_inspector.build_snapshot",
                        return_value=mock.Mock(tool_search_enabled=True, tool_search_mode="default",
                                               hooks=[], mcp_servers=[], plugins=[], skill_count=0,
                                               claude_md_tokens={})):
            result = audit.run_audit(days=7)
        self.assertEqual(result["parser_errors"], errors)

    def test_opportunity_ranking_sorted_by_cost(self):
        leak_a = _make_leak("detector:a", cost_usd=5.0, savings_usd=1.0)
        leak_b = _make_leak("detector:b", cost_usd=20.0, savings_usd=3.0)
        with mock.patch("audit.jsonl_parser.parse_all", return_value=([], [], _empty_stats(), [])), \
             mock.patch("audit.ccusage.run_daily", return_value=(None, "ccusage skipped")), \
             mock.patch("audit.config_inspector.build_snapshot",
                        return_value=mock.Mock(tool_search_enabled=True, tool_search_mode="default",
                                               hooks=[], mcp_servers=[], plugins=[], skill_count=0,
                                               claude_md_tokens={})), \
             mock.patch("audit._DETECTOR_MODULES", [mock.Mock(detect=lambda *_: [leak_a, leak_b])]):
            result = audit.run_audit(days=7)
        ranking = result["opportunity_ranking"]
        self.assertEqual(len(ranking), 2)
        # Sorted descending by rank_signal_cost_usd
        self.assertGreaterEqual(
            ranking[0]["rank_signal_cost_usd"],
            ranking[1]["rank_signal_cost_usd"],
        )
        self.assertEqual(ranking[0]["id"], "detector:b")
        self.assertEqual(ranking[1]["id"], "detector:a")
        # Each entry has the required fields
        for entry in ranking:
            for f in ("id", "rank_signal_tokens", "rank_signal_cost_usd", "additive", "overlap_group"):
                self.assertIn(f, entry)


def _config():
    return mock.Mock(tool_search_enabled=True, tool_search_mode="default", hooks=[], mcp_servers=[],
                     plugins=[], skill_count=0, claude_md_tokens={})


class TestSelfAudit(unittest.TestCase):
    def _audit(self, model="claude-opus-5-6", turns=1, **kw):
        session = jp.Session(session_id="s", cwd="/tmp/p", turns=[
            jp.Turn(uuid="u", message_id=str(i), request_id="r", session_id="s", cwd="/tmp/p", timestamp=None,
                    model=model, usage=jp.Usage(input_tokens=1000, output_tokens=10)) for i in range(turns)])
        with mock.patch("audit.jsonl_parser.parse_all", return_value=([session], [], _empty_stats(), [])), \
             mock.patch("audit.ccusage.run_daily", return_value=(None, "down")) as ccusage_run, \
             mock.patch("audit.config_inspector.build_snapshot", return_value=_config()), \
             mock.patch("audit.price_source.fetch",
                        side_effect=price_source.PriceSourceError("no route")) as fetch:
            result = audit.run_audit(days=7, **kw)
        return json.loads(json.dumps(result, default=str)), fetch, ccusage_run

    def test_self_audit_is_the_first_field(self):
        result, _, _ = self._audit()
        self.assertEqual(next(iter(result)), "self_audit")

    def test_made_up_model_gives_needs_fix_not_zero_cost(self):
        result, fetch, _ = self._audit(model="claude-nova-6")
        self.assertEqual(result["self_audit"]["status"], "NEEDS_FIX")
        self.assertIsNone(result["spend_estimate"]["by_model"]["claude-nova-6"]["cost_usd"])
        self.assertEqual(result["spend_estimate"]["priced_token_pct"], 0.0)
        fetch.assert_called_once()

    def test_dollars_are_flagged_wherever_they_appear(self):
        for model, reliable in (("claude-opus-99", False), ("claude-opus-5-6", True)):
            with self.subTest(model=model), \
                 mock.patch("audit.pricing.TABLE.verified_on", date.today().isoformat()):
                result, _, _ = self._audit(model=model, turns=40)
                self.assertTrue(result["leaks"])
                for entry in result["leaks"] + result["opportunity_ranking"]:
                    self.assertIs(entry["dollars_reliable"], reliable)

    def test_unpriced_leaks_sort_without_crashing(self):
        priced, unpriced = _make_leak("a", 5.0, 1.0), _make_leak("b", None, None)
        with mock.patch("audit._DETECTOR_MODULES", [mock.Mock(detect=lambda *_: [unpriced, priced])]):
            result, _, _ = self._audit()
        self.assertEqual([x["id"] for x in result["opportunity_ranking"]], ["a", "b"])

    def test_self_check_flag_forces_the_online_check(self):
        with mock.patch("audit.pricing.TABLE.verified_on", date.today().isoformat()):
            _, fetch, _ = self._audit()
            fetch.assert_not_called()
            result, fetch, _ = self._audit(self_check_online=True)
        fetch.assert_called_once()
        self.assertEqual(result["self_audit"]["status"], "UNVERIFIED")

    def test_offline_makes_no_external_calls(self):
        result, fetch, ccusage_run = self._audit(model="claude-nova-6", offline=True)
        fetch.assert_not_called()
        ccusage_run.assert_not_called()
        self.assertEqual(result["reconciliation"]["status"], "skipped")

    def test_cli_flags(self):
        for argv, expected in ((["--self-check"], {"self_check_online": True, "offline": False}),
                               (["--offline"], {"self_check_online": False, "offline": True})):
            with self.subTest(argv=argv), mock.patch("sys.argv", ["audit.py", *argv]), \
                 mock.patch("audit.run_audit", return_value={}) as run, mock.patch("builtins.print"):
                audit.main()
                self.assertLessEqual(expected.items(), run.call_args[1].items())
        with mock.patch("sys.argv", ["audit.py", "--self-check", "--offline"]), \
             mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            audit.main()


if __name__ == "__main__":
    unittest.main()
