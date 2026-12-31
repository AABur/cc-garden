# pricing.py
"""Price model for Claude Code token usage, read from references/pricing.json.

Rates are looked up by exact model ID (or a listed alias) - never by family or prefix,
because neighbouring versions are priced differently. A model, speed or region that the
table does not know is *unpriced*: the cost is None, never 0. Only synthetic turns, which
no model produced, cost 0. ccusage stays the reference for the spend baseline.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "references" / "pricing.json"
RATE_FIELDS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
SYNTHETIC = "<synthetic>"

_MODEL_ID = re.compile(r"claude-([a-z]+)-(\d{1,2}(?:-\d{1,2})*)(?:-\d{8})?")


@dataclass
class TokenBreakdown:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_5m_tokens: int = 0
    cache_write_1h_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        """Everything sent to the model. Price tiers are chosen by this number."""
        return (self.input_tokens + self.cache_write_5m_tokens
                + self.cache_write_1h_tokens + self.cache_read_tokens)

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.output_tokens


def breakdown(usage) -> TokenBreakdown:
    return TokenBreakdown(
        input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
        cache_write_5m_tokens=usage.cache_write_5m_tokens,
        cache_write_1h_tokens=usage.cache_write_1h_tokens,
        cache_read_tokens=usage.cache_read_tokens)


def line_and_version(model: str | None) -> tuple | None:
    """'claude-opus-4-5-20251101' -> ('opus', (4, 5)); None when there is no version."""
    match = _MODEL_ID.fullmatch(model or "")
    if not match:
        return None
    return match[1], tuple(int(part) for part in match[2].split("-"))


class PriceTable:
    def __init__(self, data: dict):
        self.verified_on: str = data["verified_on"]
        self.source: str = data["source"]
        self.source_markdown: str = data["source_markdown"]
        self.models: dict = data["models"]
        self.comparison_models: dict = data["comparison_models"]
        self._geo_multipliers: dict = data["inference_geo_multipliers"]
        self._ids = {model: model for model in self.models}
        for model, entry in self.models.items():
            self._ids.update({alias: model for alias in entry.get("aliases", [])})

    @classmethod
    def load(cls, path: Path = DATA_FILE) -> PriceTable:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def canonical(self, model: str | None) -> str | None:
        """The table's ID for an exact model ID or alias; None when it is not listed."""
        return self._ids.get(model or "")

    def comparison_model(self, line: str) -> str:
        """The model a detector compares against, e.g. the current Sonnet."""
        return self.comparison_models[line]

    def outdated_comparisons(self, model_ids) -> dict:
        """{comparison model: newest model of the same line in model_ids}, if newer."""
        outdated = {}
        for current in self.comparison_models.values():
            line, version = line_and_version(current)
            newest = max(
                ((parsed[1], model) for model in model_ids
                 if (parsed := line_and_version(model)) and parsed[0] == line),
                default=(version, current))
            if newest[0] > version:
                outdated[current] = newest[1]
        return outdated

    def _rates(self, model, prompt_tokens, speed, inference_geo) -> dict | None:
        canonical = self.canonical(model)
        multiplier = self._geo_multipliers.get(inference_geo) if inference_geo else 1.0
        if canonical is None or multiplier is None:
            return None
        entry = self.models[canonical]
        tier = next(t for t in entry["tiers"]
                    if t["up_to_prompt_tokens"] is None or prompt_tokens <= t["up_to_prompt_tokens"])
        rates = {field: tier[field] for field in RATE_FIELDS}
        if speed not in (None, "", "standard"):
            fast = entry.get("fast") if speed == "fast" else None
            if fast is None:
                return None
            # Cache multipliers apply on top of the fast-mode input price.
            scale = fast["input"] / tier["input"]
            rates = {field: rate * scale for field, rate in rates.items()}
            rates["output"] = fast["output"]
        return {field: rate * multiplier for field, rate in rates.items()}

    def estimate_cost(self, b: TokenBreakdown, model: str | None,
                      speed: str | None = None, inference_geo: str | None = None) -> float | None:
        """USD at list price, or None when any part of the price is unknown."""
        if model == SYNTHETIC:
            return 0.0
        rates = self._rates(model, b.prompt_tokens, speed, inference_geo)
        if rates is None:
            return None
        return (b.input_tokens * rates["input"] + b.output_tokens * rates["output"]
                + b.cache_write_5m_tokens * rates["cache_write_5m"]
                + b.cache_write_1h_tokens * rates["cache_write_1h"]
                + b.cache_read_tokens * rates["cache_read"]) / 1_000_000

    def turn_cost(self, turn, model: str | None = None) -> float | None:
        """Cost of a parsed turn. With `model`, what it would cost on that model at
        standard speed (fast mode is a per-model option, so it does not carry over)."""
        speed = turn.speed if model is None else None
        return self.estimate_cost(breakdown(turn.usage), model or turn.model, speed, turn.inference_geo)

    def cacheable_minimum(self, model: str | None) -> int | None:
        canonical = self.canonical(model)
        return self.models[canonical]["cacheable_min"] if canonical else None


TABLE = PriceTable.load()

# Detectors receive this module as their price source.
estimate_cost = TABLE.estimate_cost
turn_cost = TABLE.turn_cost
comparison_model = TABLE.comparison_model
cacheable_minimum = TABLE.cacheable_minimum
