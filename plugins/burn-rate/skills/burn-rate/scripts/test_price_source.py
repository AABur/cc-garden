# test_price_source.py
"""Parsing and comparing the official pricing page. All pages here are handwritten."""
import http.client
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import price_source  # noqa: E402

PAGE = """---
title: Pricing
---

## Model pricing

| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |
| :---- | :---- | :---- | :---- | :---- | :---- |
| Claude Sonnet 9 | $2 / MTok | $2.50 / MTok | $4 / MTok | $0.10 / MTok<sup>2</sup> | $10 / MTok |
| Claude Opus 8 ([retired, except on X](https://x.test/a)) | $15 / MTok | $18.75 / MTok | $30 / MTok | $1.50 / MTok | $75 / MTok |
| Claude Haiku 9 (for prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.20 / MTok | $0.01 / MTok | $0.50 / MTok |
| Claude Haiku 9 (for prompts over 100,000 tokens) | $0.50 / MTok | $0.625 / MTok | $1 / MTok | $0.05 / MTok | $2.50 / MTok |

*<sup>2 A footnote.</sup>*

## Feature-specific pricing

### Fast mode pricing

| Model | Input | Output |
| ----- | ----- | ----- |
| Claude Sonnet 9 | $4 USD / MTok | $20 USD / MTok |

### Batch processing

| Model | Batch input | Batch output |
| :---- | :---- | :---- |
| Claude Sonnet 9 | $1 / MTok | $5 / MTok |
"""


def _tier(limit, *rates):
    names = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
    return {"up_to_prompt_tokens": limit, **dict(zip(names, rates))}


def _local():
    return {
        "claude-sonnet-9": {"name": "Claude Sonnet 9", "tiers": [_tier(None, 2, 2.5, 4, 0.1, 10)],
                            "fast": {"input": 4, "output": 20}},
        "claude-opus-8": {"name": "Claude Opus 8", "tiers": [_tier(None, 15, 18.75, 30, 1.5, 75)]},
        "claude-haiku-9": {"name": "Claude Haiku 9", "tiers": [
            _tier(100_000, 0.1, 0.125, 0.2, 0.01, 0.5), _tier(None, 0.5, 0.625, 1, 0.05, 2.5)]},
    }


class TestParse(unittest.TestCase):
    def test_reads_prices_tiers_and_fast_mode(self):
        page = price_source.parse(PAGE)
        self.assertEqual(set(page), {"Claude Sonnet 9", "Claude Opus 8", "Claude Haiku 9"})
        self.assertEqual(page["Claude Haiku 9"]["tiers"], _local()["claude-haiku-9"]["tiers"])
        self.assertEqual(page["Claude Sonnet 9"]["fast"], {"input": 4.0, "output": 20.0})

    def test_changed_layout_is_an_error_not_an_empty_result(self):
        broken = {
            "section gone": PAGE.replace("## Model pricing", "## Rates"),
            "column renamed": PAGE.replace("5m cache writes", "Short cache writes"),
            "price format": PAGE.replace("$2 / MTok", "2 dollars"),
            "unknown tier wording": PAGE.replace("for prompts over 100,000 tokens", "for long prompts"),
            "tier without a pair": PAGE.replace("for prompts over 100,000 tokens", "for prompts over 200,000 tokens"),
            "duplicate row": PAGE.replace("Claude Opus 8 (", "Claude Sonnet 9 ("),
            "fast table gone": PAGE.replace("### Fast mode pricing", "### Quick mode"),
            "html instead": "<!doctype html><html><body>Sign in</body></html>",
            "empty": "",
        }
        for case, text in broken.items():
            with self.subTest(case=case), self.assertRaises(price_source.PriceSourceError):
                price_source.parse(text)


class TestCompare(unittest.TestCase):
    def _diff(self, page=PAGE, local=None):
        return price_source.compare(_local() if local is None else local, price_source.parse(page))

    def test_identical_tables_have_no_diff(self):
        self.assertEqual(self._diff(), [])

    def test_changed_price_names_model_field_and_both_values(self):
        diff = self._diff(PAGE.replace("$0.10 / MTok<sup>2</sup>", "$0.20 / MTok<sup>2</sup>"))
        self.assertEqual(len(diff), 1)
        self.assertEqual(diff[0].model, "claude-sonnet-9")
        self.assertEqual(diff[0].line, "claude-sonnet-9 cache_read: local $0.1 -> official $0.2")

    def test_changed_upper_tier_price_names_the_tier(self):
        diff = self._diff(PAGE.replace("$0.05 / MTok", "$0.06 / MTok"))
        self.assertEqual([d.line for d in diff],
                         ["claude-haiku-9 cache_read (prompts over 100,000 tokens): local $0.05 -> official $0.06"])

    def test_changed_tier_limit(self):
        diff = self._diff(PAGE.replace("100,000 tokens", "200,000 tokens"))
        self.assertEqual([d.line for d in diff],
                         ["claude-haiku-9 prompt-length tiers: local [100000] -> official [200000]"])

    def test_new_model_on_the_page(self):
        row = "| Claude Nova 6.1 | $1 / MTok | $1.25 / MTok | $2 / MTok | $0.10 / MTok | $5 / MTok |\n"
        diff = self._diff(PAGE.replace("| Claude Opus 8 (", row + "| Claude Opus 8 ("))
        self.assertEqual([(d.model, d.kind) for d in diff], [("claude-nova-6-1", "new_model")])
        self.assertIn("input $1", diff[0].line)

    def test_model_gone_from_the_page(self):
        lines = [x for x in PAGE.splitlines() if "Claude Opus 8" not in x]
        self.assertEqual([(d.model, d.kind) for d in self._diff("\n".join(lines))],
                         [("claude-opus-8", "removed_model")])

    def test_fast_price_changes_are_reported(self):
        diff = self._diff(PAGE.replace("$20 USD", "$30 USD"))
        self.assertEqual([d.line for d in diff],
                         ["claude-sonnet-9 fast output: local $20 -> official $30"])
        local = _local()
        del local["claude-sonnet-9"]["fast"]
        self.assertEqual([d.line for d in self._diff(local=local)],
                         ["claude-sonnet-9 fast mode: local none -> official input $4, output $20"])


class TestFetch(unittest.TestCase):
    URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"

    def _response(self, body=b"text", status=200):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = body
        response.status = status
        return response

    def test_sends_only_a_plain_get(self):
        with mock.patch("price_source.urllib.request.urlopen", return_value=self._response()) as opened:
            self.assertEqual(price_source.fetch(self.URL), "text")
        request = opened.call_args[0][0]
        self.assertEqual(request.full_url, self.URL)
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)
        self.assertEqual(set(request.headers), {"User-agent"})
        self.assertLessEqual(opened.call_args[1]["timeout"], 15)

    def test_every_network_failure_becomes_price_source_error(self):
        failures = [
            urllib.error.URLError("no route"), TimeoutError("timed out"), OSError("reset"),
            urllib.error.HTTPError(self.URL, 503, "unavailable", {}, None),
            http.client.IncompleteRead(b"half"),
        ]
        for failure in failures:
            with self.subTest(failure=failure), \
                 mock.patch("price_source.urllib.request.urlopen", side_effect=failure), \
                 self.assertRaises(price_source.PriceSourceError):
                price_source.fetch(self.URL)

    def test_undecodable_body(self):
        with mock.patch("price_source.urllib.request.urlopen", return_value=self._response(b"\xff\xfe")), \
             self.assertRaises(price_source.PriceSourceError):
            price_source.fetch(self.URL)


if __name__ == "__main__":
    unittest.main()
