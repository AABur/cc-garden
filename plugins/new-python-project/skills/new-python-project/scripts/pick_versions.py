#!/usr/bin/env python3
"""Pick dependency versions by one rule: never the current release line.

A release line is MAJOR.MINOR. Pre-releases, withdrawn versions and anything
younger than 14 days are ignored. The pick is the newest version of the current
major outside the current line, then of the previous major, then of whatever is
left. Languages use the newest line whose bug-fix phase is over.

Usage:
    pick_versions.py [--format json|constraint|version] SPEC...
    pick_versions.py --package-json PATH [SPEC...]

SPEC is `python`, `node`, `pypi:NAME`, `npm:NAME` or `gh:OWNER/REPO`. A package
can be held to a line with `=MAJOR`, `=MAJOR.MINOR` or `=X.Y.Z`; an exact version
also skips the age limit, for a security fix that exists only in a fresh release.
With --package-json every direct dependency in the file is rewritten to `~X.Y.Z`,
and each SPEC overrides the package it names.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

MIN_AGE_DAYS = 14
RUNTIMES = {"python": "python", "node": "nodejs"}
NAMES = {
    "pypi": re.compile(r"[\w.-]+"),
    "npm": re.compile(r"(?:@[\w.-]+/)?[\w.-]+"),
    "gh": re.compile(r"[\w.-]+/[\w.-]+"),
}
LINE = re.compile(r"\d+(?:\.\d+){0,2}")
VERSION = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?")


class PickError(Exception):
    """No version can be picked."""


@dataclass(frozen=True)
class Release:
    """One published stable version."""

    version: tuple[int, int, int]
    text: str
    published: datetime


@dataclass(frozen=True)
class Pick:
    """The version chosen for one spec."""

    spec: str
    current: str
    chosen: str
    published: str | None
    reason: str
    sha: str | None

    @property
    def constraint(self) -> str:
        """Requirement that allows patch releases only."""
        source, name, _ = parse_spec(self.spec)
        version = ".".join(str(part) for part in parse_version(self.chosen))
        return f"{name}@~{version}" if source == "npm" else f"{name}~={version}"


def fetch_json(url: str):
    """Download and decode a JSON document."""
    headers = {"User-Agent": "pick-versions", "Accept-Encoding": "gzip"}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        packed = response.headers.get("Content-Encoding") == "gzip"
    return json.loads(gzip.decompress(body) if packed else body)


def run_gh(path: str, jq: str | None = None) -> str:
    """Call the GitHub API through the signed-in gh CLI."""
    command = ["gh", "api", path] + (["--jq", jq] if jq else [])
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise PickError(result.stderr.strip() or "gh api failed")
    return result.stdout


def parse_version(text: str) -> tuple[int, int, int] | None:
    """Return the numeric version, or None for pre-releases and other tags."""
    match = VERSION.fullmatch(text)
    return tuple(int(part or 0) for part in match.groups()) if match else None


def parse_spec(spec: str) -> tuple[str, str, str]:
    """Split a package spec into source, name and line."""
    source, _, rest = spec.partition(":")
    name, held, within = rest.partition("=")
    known = source in NAMES and NAMES[source].fullmatch(name)
    if not known or (held and not LINE.fullmatch(within)):
        raise PickError("not a valid spec")
    return source, name, within


def _release(text: str, stamp: str) -> Release | None:
    version = parse_version(text)
    if version is None:
        return None
    return Release(version, text, datetime.fromisoformat(stamp.replace("Z", "+00:00")))


def parse_pypi(payload: dict) -> list[Release]:
    """Read stable releases from the PyPI JSON API."""
    found = [
        _release(text, files[0]["upload_time_iso_8601"])
        for text, files in payload["releases"].items()
        if files and not all(item["yanked"] for item in files)
    ]
    return [release for release in found if release]


def parse_npm(payload: dict) -> list[Release]:
    """Read stable releases from an npm registry document."""
    found = [
        _release(text, payload["time"][text])
        for text, manifest in payload["versions"].items()
        if not manifest.get("deprecated")
    ]
    return [release for release in found if release]


def parse_github(payload: list) -> list[Release]:
    """Read stable releases from the GitHub releases API."""
    found = [
        _release(item["tag_name"], item["published_at"])
        for item in payload
        if not item["draft"] and not item["prerelease"]
    ]
    return [release for release in found if release]


def choose(releases: list[Release], now: datetime, within: str = "") -> tuple[Release, str]:
    """Apply the version rule and say which part of it decided."""
    prefix = tuple(int(part) for part in within.split(".")) if within else ()
    pool = [release for release in releases if release.version[: len(prefix)] == prefix]
    if not pool:
        raise PickError(f"no stable release in {within or 'the registry'}")
    if len(prefix) == 3:
        return pool[0], "exact version"
    old_enough = [
        release for release in pool if release.published <= now - timedelta(days=MIN_AGE_DAYS)
    ]
    major, minor, _ = max(release.version for release in pool)
    steps = (
        ("previous line", lambda version: version[0] == major and version[1] < minor),
        ("previous major", lambda version: version[0] < major),
        ("only line", lambda version: True),
    )
    for reason, matches in steps:
        candidates = [release for release in old_enough if matches(release.version)]
        if candidates:
            return max(candidates, key=lambda release: release.version), reason
    raise PickError(f"every release is younger than {MIN_AGE_DAYS} days")


def _cycle_key(cycle: dict) -> tuple[int, ...]:
    return tuple(int(part) for part in cycle["cycle"].split("."))


def choose_runtime(cycles: list[dict], today: date, lts_only: bool) -> str:
    """Return the newest supported line whose bug-fix phase is over."""
    candidates = [
        cycle
        for cycle in cycles
        if date.fromisoformat(cycle["support"]) < today < date.fromisoformat(cycle["eol"])
        and (cycle["lts"] or not lts_only)
    ]
    if not candidates:
        raise PickError("no supported line is past its bug-fix phase")
    return max(candidates, key=_cycle_key)["cycle"]


def _pick_runtime(name: str, now: datetime) -> Pick:
    cycles = fetch_json(f"https://endoflife.date/api/{RUNTIMES[name]}.json")
    dated = ("support", "eol")
    cycles = [cycle for cycle in cycles if all(isinstance(cycle.get(key), str) for key in dated)]
    chosen = choose_runtime(cycles, now.date(), lts_only=name == "node")
    current = max(cycles, key=_cycle_key)["cycle"]
    return Pick(name, current, chosen, None, "bug-fix phase is over", None)


def _pick_package(spec: str, now: datetime) -> Pick:
    source, name, within = parse_spec(spec)
    if source == "pypi":
        releases = parse_pypi(fetch_json(f"https://pypi.org/pypi/{name}/json"))
    elif source == "npm":
        quoted = urllib.parse.quote(name, safe="@")
        releases = parse_npm(fetch_json(f"https://registry.npmjs.org/{quoted}"))
    else:
        releases = parse_github(json.loads(run_gh(f"repos/{name}/releases?per_page=100")))
    chosen, reason = choose(releases, now, within)
    current = max(releases, key=lambda release: release.version)
    sha = None
    if source == "gh":
        sha = run_gh(f"repos/{name}/commits/{chosen.text}", ".sha").strip()
    return Pick(spec, current.text, chosen.text, chosen.published.date().isoformat(), reason, sha)


def _pick(spec: str, now: datetime) -> Pick:
    try:
        return _pick_runtime(spec, now) if spec in RUNTIMES else _pick_package(spec, now)
    except (PickError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise PickError(f"{spec}: {error}") from error


def resolve(specs: list[str], now: datetime) -> dict[str, Pick]:
    """Pick a version for every spec, or fail naming the one that could not be picked."""
    unique = list(dict.fromkeys(specs))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(unique, pool.map(lambda spec: _pick(spec, now), unique)))


def rewrite_package_json(path: Path, overrides: list[str], now: datetime) -> dict[str, Pick]:
    """Pin every direct registry dependency of a package.json to the chosen patch line."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    by_name = {parse_spec(spec)[1]: spec for spec in overrides}
    wanted = [
        (section, name, by_name.get(name, f"npm:{name}"))
        for section in ("dependencies", "devDependencies")
        for name, value in manifest.get(section, {}).items()
        if ":" not in value and "/" not in value
    ]
    picks = resolve([spec for _, _, spec in wanted], now)
    for section, name, spec in wanted:
        manifest[section][name] = "~" + picks[spec].chosen
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return picks


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("specs", nargs="*", metavar="SPEC")
    parser.add_argument("--format", choices=("json", "constraint", "version"), default="json")
    parser.add_argument("--package-json", type=Path, metavar="PATH")
    options = parser.parse_args(argv)
    if not options.specs and not options.package_json:
        parser.error("name at least one SPEC")
    now = datetime.now(timezone.utc)
    try:
        if options.package_json:
            picks = rewrite_package_json(options.package_json, options.specs, now)
        else:
            picks = resolve(options.specs, now)
    except (PickError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if options.format == "json":
        print(json.dumps({spec: asdict(pick) for spec, pick in picks.items()}, indent=2))
    else:
        attribute = {"constraint": "constraint", "version": "chosen"}[options.format]
        for pick in picks.values():
            print(getattr(pick, attribute))
    return 0


if __name__ == "__main__":
    sys.exit(main())
