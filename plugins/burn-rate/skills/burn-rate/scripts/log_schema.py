# log_schema.py
"""What the transcripts look like, compared with the format this skill was tested on.

The parser reads usage fields defensively: a renamed field would silently become 0. This
module records which record types, usage fields and usage values actually occur, so the
self-audit can say when they stop matching references/log-schema.json. Only names,
counts and enum-like values are kept - never message content.
"""
from __future__ import annotations
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "references" / "log-schema.json"
_TOKEN_KEYS = {"input_tokens", "output_tokens", "inputTokens", "outputTokens"}
_VALUE_FIELDS = ("speed", "service_tier", "inference_geo")


def load(path: Path = DATA_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


BASELINE = load()
_KNOWN_TYPES = frozenset(BASELINE["record_types"])


def version_key(version) -> tuple | None:
    """'2.1.358' -> (2, 1, 358); None for anything that is not dotted numbers."""
    parts = str(version).split(".")
    return tuple(int(p) for p in parts) if all(p.isdecimal() for p in parts) else None


def _has_token_counts(value) -> bool:
    if isinstance(value, dict):
        return not _TOKEN_KEYS.isdisjoint(value) or any(map(_has_token_counts, value.values()))
    if isinstance(value, list):
        return any(map(_has_token_counts, value))
    return False


def _usage_field_names(usage: dict) -> set:
    names = set(usage)
    split = usage.get("cache_creation")
    if isinstance(split, dict):
        names |= {f"cache_creation.{key}" for key in split}
    return names


@dataclass
class SchemaObservation:
    record_types: Counter = field(default_factory=Counter)
    types_with_tokens: set = field(default_factory=set)   # only among unfamiliar types
    assistant_replies: int = 0                            # model replies, synthetic excluded
    usage_fields: Counter = field(default_factory=Counter)
    usage_values: dict = field(default_factory=dict)      # field -> Counter of values
    newest_version: str | None = None

    def observe(self, raw: dict) -> None:
        kind = str(raw.get("type"))
        self.record_types[kind] += 1
        if kind not in _KNOWN_TYPES and _has_token_counts(raw):
            self.types_with_tokens.add(kind)
        self._see_version(raw.get("version"))
        if kind == "assistant":
            self._observe_usage(raw.get("message"))

    def _observe_usage(self, message) -> None:
        message = message if isinstance(message, dict) else {}
        if message.get("model") == "<synthetic>":
            return
        self.assistant_replies += 1
        usage = message.get("usage")
        if not isinstance(usage, dict):
            return
        self.usage_fields.update(_usage_field_names(usage))
        for name in _VALUE_FIELDS:
            if usage.get(name):
                self._see_value(name, usage[name])
        for iteration in usage.get("iterations") or []:
            if isinstance(iteration, dict):
                self._see_value("iterations.type", iteration.get("type"))

    def _see_value(self, name: str, value) -> None:
        self.usage_values.setdefault(name, Counter())[str(value)] += 1

    def _see_version(self, version) -> None:
        key = version_key(version)
        if key and key > (version_key(self.newest_version) or ()):
            self.newest_version = version

    def merge(self, other: SchemaObservation) -> None:
        self.record_types.update(other.record_types)
        self.types_with_tokens |= other.types_with_tokens
        self.assistant_replies += other.assistant_replies
        self.usage_fields.update(other.usage_fields)
        for name, values in other.usage_values.items():
            self.usage_values.setdefault(name, Counter()).update(values)
        self._see_version(other.newest_version)
