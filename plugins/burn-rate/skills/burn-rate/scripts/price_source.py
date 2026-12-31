# price_source.py
"""Read the official pricing page and compare it with the local price table.

The page has a Markdown twin (same URL plus `.md`), which is parsed strictly: any layout
change raises PriceSourceError, so a page we no longer understand is reported as "not
verified" and never as "no differences". The request is a plain GET of a fixed public URL;
nothing from the transcripts is sent.
"""
from __future__ import annotations
import http.client
import re
import urllib.request
from dataclasses import dataclass

from pricing import RATE_FIELDS

TIMEOUT_SECONDS = 10

_MODEL_HEADING = "## Model pricing"
_FAST_HEADING = "### Fast mode pricing"
_MODEL_COLUMNS = {
    "Base input tokens": "input",
    "5m cache writes": "cache_write_5m",
    "1h cache writes": "cache_write_1h",
    "Cache hits and refreshes": "cache_read",
    "Output tokens": "output",
}
_FAST_COLUMNS = {"Input": "input", "Output": "output"}

_LABEL = re.compile(r"(Claude [^()<]+?)(?: \((.*)\))?")
_TIER = re.compile(r"for prompts (up to|over) ([\d,]+) tokens")
_PRICE = re.compile(r"\$(\d+(?:\.\d+)?)(?: USD)? / MTok(?:<sup>[^<]*</sup>)?")


class PriceSourceError(Exception):
    """The official prices could not be fetched or understood."""


@dataclass
class Difference:
    model: str
    kind: str    # "price", "tiers", "fast", "new_model" or "removed_model"
    line: str


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "python-price-check"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    except (OSError, ValueError, http.client.HTTPException) as error:
        # OSError covers URLError, HTTPError, timeouts and TLS; ValueError covers bad encoding.
        raise PriceSourceError(f"could not fetch {url}: {error}") from error


def _table_rows(text: str, heading: str, columns: dict) -> list:
    """Rows of the first table under `heading` as (label, {field: price})."""
    lines = iter(text.splitlines())
    if heading not in (line.strip() for line in lines):
        raise PriceSourceError(f"section {heading!r} not found")
    level = heading.split(" ", 1)[0]
    table = []
    for line in lines:
        if line.startswith("|"):
            table.append([cell.strip() for cell in line.strip().strip("|").split("|")])
        elif table or re.match(rf"#{{1,{len(level)}}} ", line):
            break
    if len(table) < 3 or table[0] != ["Model", *columns]:
        raise PriceSourceError(f"the table under {heading!r} has an unexpected layout")
    rows = []
    for label, *cells in table[2:]:
        prices = [_PRICE.fullmatch(cell) for cell in cells]
        if len(prices) != len(columns) or not all(prices):
            raise PriceSourceError(f"unreadable price in the row {label!r}")
        rows.append((label, dict(zip(columns.values(), (float(p[1]) for p in prices)))))
    return rows


def _split_label(label: str) -> tuple:
    """'Claude X 1 (for prompts over 100,000 tokens)' -> ('Claude X 1', 'over', 100000)."""
    match = _LABEL.fullmatch(label)
    if not match:
        raise PriceSourceError(f"unreadable model name {label!r}")
    name, note = match.groups()
    if not (note or "").startswith("for "):
        return name, None, None
    tier = _TIER.fullmatch(note)
    if not tier:
        raise PriceSourceError(f"unknown price condition {note!r} for {name}")
    return name, tier[1], int(tier[2].replace(",", ""))


def _tiers(name: str, rows: list) -> list:
    if [bound for bound, _, _ in rows] == [None]:
        return [{"up_to_prompt_tokens": None, **rows[0][2]}]
    by_bound = {bound: (limit, prices) for bound, limit, prices in rows}
    if len(rows) != 2 or set(by_bound) != {"up to", "over"} or by_bound["up to"][0] != by_bound["over"][0]:
        raise PriceSourceError(f"the price rows of {name} do not form complete tiers")
    limit, lower = by_bound["up to"]
    return [{"up_to_prompt_tokens": limit, **lower},
            {"up_to_prompt_tokens": None, **by_bound["over"][1]}]


def parse(text: str) -> dict:
    """{display name: {"tiers": [...], "fast": {...} (optional)}} from the Markdown page."""
    grouped: dict = {}
    for label, prices in _table_rows(text, _MODEL_HEADING, _MODEL_COLUMNS):
        name, bound, limit = _split_label(label)
        grouped.setdefault(name, []).append((bound, limit, prices))
    official = {name: {"tiers": _tiers(name, rows)} for name, rows in grouped.items()}
    for label, prices in _table_rows(text, _FAST_HEADING, _FAST_COLUMNS):
        name = _split_label(label)[0]
        if name not in official:
            raise PriceSourceError(f"fast mode lists {name}, which has no base price")
        official[name]["fast"] = prices
    return official


def model_id(name: str) -> str:
    """'Claude Opus 5.6' -> 'claude-opus-5-6'."""
    return re.sub(r"[ .]", "-", name.lower())


def _rates_text(rates: dict | None) -> str:
    if not rates:
        return "none"
    return ", ".join(f"{field} ${rates[field]:g}" for field in RATE_FIELDS if field in rates)


def _tier_note(tiers: list, index: int) -> str:
    if len(tiers) == 1:
        return ""
    limit = tiers[index]["up_to_prompt_tokens"]
    bound = f"up to {limit:,}" if limit else f"over {tiers[index - 1]['up_to_prompt_tokens']:,}"
    return f" (prompts {bound} tokens)"


def _compare_tiers(model: str, local: list, official: list) -> list:
    limits = [[t["up_to_prompt_tokens"] for t in tiers if t["up_to_prompt_tokens"]]
              for tiers in (local, official)]
    if limits[0] != limits[1]:
        return [Difference(model, "tiers",
                           f"{model} prompt-length tiers: local {limits[0]} -> official {limits[1]}")]
    return [
        Difference(model, "price", f"{model} {field}{_tier_note(official, i)}: "
                                   f"local ${mine[field]:g} -> official ${theirs[field]:g}")
        for i, (mine, theirs) in enumerate(zip(local, official))
        for field in RATE_FIELDS if mine[field] != theirs[field]
    ]


def _compare_fast(model: str, local: dict | None, official: dict | None) -> list:
    if not (local and official):
        if local == official:
            return []
        return [Difference(model, "fast", f"{model} fast mode: local {_rates_text(local)}"
                                          f" -> official {_rates_text(official)}")]
    return [
        Difference(model, "fast", f"{model} fast {field}: local ${local[field]:g} -> official ${official[field]:g}")
        for field in _FAST_COLUMNS.values() if local[field] != official[field]
    ]


def compare(local_models: dict, official: dict) -> list:
    """Differences between the local table and the parsed page, in table order."""
    differences = []
    by_name = {entry["name"]: (model, entry) for model, entry in local_models.items()}
    for name, page in official.items():
        if name not in by_name:
            tiers = "; ".join(_rates_text(tier) + _tier_note(page["tiers"], i)
                              for i, tier in enumerate(page["tiers"]))
            differences.append(Difference(model_id(name), "new_model",
                                          f"{model_id(name)}: missing locally -> official {tiers}"))
            continue
        model, entry = by_name[name]
        differences += _compare_tiers(model, entry["tiers"], page["tiers"])
        differences += _compare_fast(model, entry.get("fast"), page.get("fast"))
    for name, (model, _entry) in by_name.items():
        if name not in official:
            differences.append(Difference(model, "removed_model",
                                          f"{model}: listed locally -> no longer on the official page"))
    return differences
