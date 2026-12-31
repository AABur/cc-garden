# test_jsonl_parser.py
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jsonl_parser as jp  # noqa: E402


def _assistant_line(uuid, msg_id, req_id, model="claude-opus-4-8",
                    cr=0, c5=0, c1=0, out=10, inp=5, sidechain=False,
                    skill=None, plugin=None, mcp=None, agent=None, kind=None, err=None):
    return {
        "type": "assistant", "uuid": uuid, "requestId": req_id,
        "sessionId": "s1", "cwd": "/tmp/proj", "timestamp": "2026-06-10T00:00:00Z",
        "isSidechain": sidechain, "sessionKind": kind, "apiErrorStatus": err,
        "attributionSkill": skill, "attributionPlugin": plugin,
        "attributionMcpServer": mcp, "attributionAgent": agent,
        "message": {
            "id": msg_id, "model": model, "role": "assistant", "content": [],
            "usage": {
                "input_tokens": inp, "output_tokens": out,
                "cache_read_input_tokens": cr,
                "cache_creation": {"ephemeral_5m_input_tokens": c5, "ephemeral_1h_input_tokens": c1},
                "cache_creation_input_tokens": c5 + c1, "service_tier": "standard",
            },
        },
    }


class TestParser(unittest.TestCase):
    def test_cache_split(self):
        t = jp.parse_turn(_assistant_line("u1", "m1", "r1", c5=100, c1=200))
        self.assertEqual(t.usage.cache_write_5m_tokens, 100)
        self.assertEqual(t.usage.cache_write_1h_tokens, 200)

    def test_attribution_extracted(self):
        t = jp.parse_turn(_assistant_line("u1", "m1", "r1", skill="superpowers:brainstorming",
                                          plugin="superpowers", sidechain=True, err="429"))
        self.assertEqual(t.attribution_skill, "superpowers:brainstorming")
        self.assertEqual(t.attribution_plugin, "superpowers")
        self.assertTrue(t.is_sidechain)
        self.assertEqual(t.api_error_status, "429")

    def test_dedup_by_message_and_request_id(self):
        # Same (message.id, requestId) appears twice (resume/branch) -> counted once.
        lines = [_assistant_line("u1", "m1", "r1", out=10),
                 _assistant_line("u2", "m1", "r1", out=10),
                 _assistant_line("u3", "m2", "r2", out=10)]
        sess, _causal_events, _stats = jp.build_session_from_records("s1", lines)
        self.assertEqual(sess.total_usage.output_tokens, 20)  # 2 unique, not 3
        self.assertEqual(sess.deduped_turn_count, 2)

    def test_synthetic_model_preserved(self):
        t = jp.parse_turn(_assistant_line("u1", "m1", "r1", model="<synthetic>"))
        self.assertEqual(t.model, "<synthetic>")

    def test_naive_timestamp_normalized_to_utc(self):
        # A transcript timestamp with no offset must come back tz-aware (UTC),
        # else comparing it against the aware `since` cutoff raises TypeError.
        line = _assistant_line("u1", "m1", "r1")
        line["timestamp"] = "2026-06-10T00:00:00"  # no Z, no offset
        t = jp.parse_turn(line)
        self.assertIsNotNone(t.timestamp.tzinfo)

    def test_non_dict_usage_does_not_crash(self):
        # Malformed transcript: usage is a list, not a dict. Must not raise.
        line = _assistant_line("u1", "m1", "r1")
        line["message"]["usage"] = ["bad"]
        t = jp.parse_turn(line)
        self.assertEqual(t.usage.input_tokens, 0)

    def test_cache_creation_fallback_when_split_absent(self):
        # Older transcript: no cache_creation dict, only the flat total. The whole
        # amount must fall back to the 5m bucket, not be lost.
        line = _assistant_line("u1", "m1", "r1")
        del line["message"]["usage"]["cache_creation"]
        line["message"]["usage"]["cache_creation_input_tokens"] = 700
        t = jp.parse_turn(line)
        self.assertEqual(t.usage.cache_write_5m_tokens, 700)
        self.assertEqual(t.usage.cache_write_1h_tokens, 0)

    def test_session_file_time_window_filters_old_records(self):
        # Records older than `since` are dropped; newer ones are kept.
        from datetime import datetime, timezone
        import tempfile
        import json as _json
        old = _assistant_line("u1", "m1", "r1", out=10)
        old["timestamp"] = "2026-01-01T00:00:00Z"
        new = _assistant_line("u2", "m2", "r2", out=20)
        new["timestamp"] = "2026-06-10T00:00:00Z"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s1.jsonl"
            p.write_text("\n".join(_json.dumps(r) for r in (old, new)), encoding="utf-8")
            since = datetime(2026, 6, 1, tzinfo=timezone.utc)
            sess, _causal_events, _stats, bad = jp.parse_session_file(p, since=since)
        self.assertEqual(bad, 0)
        self.assertEqual(sess.deduped_turn_count, 1)
        self.assertEqual(sess.total_usage.output_tokens, 20)

    def test_session_file_counts_bad_lines(self):
        # Unparseable JSON lines are counted and surfaced, not silently dropped.
        import tempfile
        import json as _json
        good = _json.dumps(_assistant_line("u1", "m1", "r1"))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s1.jsonl"
            p.write_text(good + "\n{not valid json\n", encoding="utf-8")
            sess, _causal_events, _stats, bad = jp.parse_session_file(p, since=None)
        self.assertEqual(bad, 1)
        self.assertEqual(sess.deduped_turn_count, 1)

    def test_session_file_non_dict_json_counted_as_bad(self):
        # A line that is valid JSON but not a dict (e.g. an array) must be counted
        # as bad and skipped — not crash into build_session_from_records.
        import tempfile
        import json as _json
        good = _json.dumps(_assistant_line("u1", "m1", "r1"))
        array_line = _json.dumps([1, 2, 3])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s1.jsonl"
            p.write_text(good + "\n" + array_line + "\n", encoding="utf-8")
            sess, _causal_events, _stats, bad = jp.parse_session_file(p, since=None)
        self.assertEqual(bad, 1)
        self.assertEqual(sess.deduped_turn_count, 1)


def _write(directory, name, *records, age_seconds=0):
    path = Path(directory) / name
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    stamp = time.time() - age_seconds
    os.utime(path, (stamp, stamp))


def _recent(record, hours=1):
    return {**record, "timestamp": (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()}


class TestCrossFileDedup(unittest.TestCase):
    """A resumed session copies earlier replies into a new file; they were billed once."""

    def test_reply_copied_into_a_second_file_counts_once(self):
        first = _recent(_assistant_line("u1", "m1", "r1", out=20))
        second = _recent(_assistant_line("u2", "m2", "r2", out=30))
        with tempfile.TemporaryDirectory() as d:
            _write(d, "resumed.jsonl", first, second)
            _write(d, "original.jsonl", first, age_seconds=600)
            sessions, _events, stats, _errors = jp.parse_all(projects_dir=Path(d), since_days=7)
        self.assertEqual(sum(s.total_usage.output_tokens for s in sessions), 50)
        self.assertEqual(stats.deduped_assistant_requests, 2)
        self.assertEqual(stats.duplicates_removed, 1)
        by_id = {s.session_id: s.deduped_turn_count for s in sessions}
        self.assertEqual(by_id, {"original": 1, "resumed": 1}, "the older file keeps the reply")


class TestPricingModifiers(unittest.TestCase):
    def test_speed_and_geography_are_kept_on_the_turn(self):
        raw = _assistant_line("u1", "m1", "r1")
        raw["message"]["usage"].update(speed="fast", inference_geo="us")
        turn = jp.parse_turn(raw)
        self.assertEqual((turn.speed, turn.inference_geo), ("fast", "us"))


class TestSchemaObservation(unittest.TestCase):
    def test_collected_over_the_window_only(self):
        old = {"type": "ancient", "timestamp": "2020-01-01T00:00:00Z"}
        undated = {"type": "undated"}
        turn = {**_recent(_assistant_line("u1", "m1", "r1")), "version": "2.1.358"}
        with tempfile.TemporaryDirectory() as d:
            _write(d, "a.jsonl", old, undated, turn)
            _write(d, "b.jsonl", undated)
            _sessions, _events, stats, _errors = jp.parse_all(projects_dir=Path(d), since_days=7)
        self.assertEqual(dict(stats.schema.record_types), {"undated": 2, "assistant": 1})
        self.assertEqual(stats.schema.newest_version, "2.1.358")
        self.assertIn("cache_creation.ephemeral_1h_input_tokens", stats.schema.usage_fields)


if __name__ == "__main__":
    unittest.main()
