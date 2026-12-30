"""Tests for the version rule. No test touches the network."""

import json
from datetime import date, datetime, timedelta, timezone

import pick_versions as pv
import pytest

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)

PYTHON_CYCLES = [
    {"cycle": "3.15", "support": "2028-10-09", "eol": "2031-10-31", "lts": False},
    {"cycle": "3.14", "support": "2027-10-01", "eol": "2030-10-31", "lts": False},
    {"cycle": "3.13", "support": "2026-10-01", "eol": "2029-10-31", "lts": False},
    {"cycle": "3.12", "support": "2025-04-02", "eol": "2028-10-31", "lts": False},
    {"cycle": "3.9", "support": "2022-05-17", "eol": "2025-10-31", "lts": False},
]
NODE_CYCLES = [
    {"cycle": "26", "support": "2027-10-27", "eol": "2029-04-30", "lts": "2026-10-28"},
    {"cycle": "25", "support": "2026-04-01", "eol": "2027-06-01", "lts": False},
    {"cycle": "24", "support": "2026-10-20", "eol": "2028-04-30", "lts": "2025-10-28"},
    {"cycle": "22", "support": "2025-10-21", "eol": "2027-04-30", "lts": "2024-10-29"},
]


def ago(days):
    return NOW - timedelta(days=days)


def releases(ages):
    """Build releases from a mapping of version to age in days."""
    return [
        pv.Release(tuple(int(part) for part in text.split(".")), text, ago(days))
        for text, days in ages.items()
    ]


def pypi_payload(ages, yanked=()):
    return {
        "releases": {
            text: [
                {
                    "upload_time_iso_8601": ago(days).isoformat(),
                    "yanked": text in yanked,
                }
            ]
            for text, days in ages.items()
        }
    }


def npm_payload(ages, deprecated=()):
    return {
        "versions": {
            text: {"deprecated": "use another"} if text in deprecated else {} for text in ages
        },
        "time": {
            "created": ago(900).isoformat(),
            **{text: ago(days).strftime("%Y-%m-%dT%H:%M:%S.000Z") for text, days in ages.items()},
        },
    }


@pytest.fixture
def registry(monkeypatch):
    """Serve canned payloads by URL fragment; anything else is unreachable."""
    pages = {}

    def fetch_json(url):
        for fragment, payload in pages.items():
            if url.endswith(fragment):
                return payload
        raise OSError("unreachable: " + url)

    monkeypatch.setattr(pv, "fetch_json", fetch_json)
    return pages


@pytest.mark.parametrize(
    ("ages", "expected", "reason"),
    [
        ({"1.2.0": 90, "1.2.3": 40, "1.3.0": 30}, "1.2.3", "previous line"),
        ({"0.168.1": 40, "0.169.1": 3, "0.170.5": 1}, "0.168.1", "previous line"),
        ({"6.0.0": 300, "6.1.0": 200, "7.0.1": 60}, "6.1.0", "previous major"),
        ({"1.0.0": 60, "1.0.1": 30}, "1.0.1", "only line"),
        ({"4.2.4": 60, "4.3.5": 30, "3.9.9": 20}, "4.2.4", "previous line"),
        ({"1.9.0": 90, "1.10.0": 60, "1.11.0": 30}, "1.10.0", "previous line"),
    ],
)
def test_choose_applies_rule(ages, expected, reason):
    chosen, why = pv.choose(releases(ages), NOW)
    assert (chosen.text, why) == (expected, reason)


def test_choose_fails_when_everything_is_younger_than_14_days():
    with pytest.raises(pv.PickError, match="14 days"):
        pv.choose(releases({"1.0.0": 5, "1.1.0": 1}), NOW)


def test_choose_accepts_release_exactly_14_days_old():
    chosen, _ = pv.choose(releases({"1.0.0": 14, "1.1.0": 1}), NOW)
    assert chosen.text == "1.0.0"


def test_choose_within_major_ignores_newer_majors():
    ages = {"5.9.3": 400, "6.0.3": 90, "7.0.2": 60, "7.1.2": 30}
    chosen, _ = pv.choose(releases(ages), NOW, within="6")
    assert chosen.text == "6.0.3"


def test_choose_within_major_still_takes_previous_line():
    ages = {"24.18.0": 90, "24.19.2": 60, "26.6.12": 30}
    chosen, _ = pv.choose(releases(ages), NOW, within="24")
    assert chosen.text == "24.18.0"


def test_choose_within_line_does_not_match_longer_number():
    ages = {"1.2.9": 60, "1.20.0": 30}
    chosen, _ = pv.choose(releases(ages), NOW, within="1.2")
    assert chosen.text == "1.2.9"


def test_choose_exact_version_skips_age_limit():
    ages = {"1.2.0": 90, "1.3.1": 1}
    chosen, reason = pv.choose(releases(ages), NOW, within="1.3.1")
    assert (chosen.text, reason) == ("1.3.1", "exact version")


def test_choose_reports_unknown_line():
    with pytest.raises(pv.PickError, match="9"):
        pv.choose(releases({"1.2.0": 90}), NOW, within="9")


def test_parse_pypi_skips_prereleases_yanked_and_empty():
    payload = pypi_payload({"1.0.0": 90, "1.1.0rc1": 60, "1.1": 30, "1.2.0": 20}, yanked=("1.2.0",))
    payload["releases"]["1.3.0"] = []
    assert [release.text for release in pv.parse_pypi(payload)] == ["1.0.0", "1.1"]


def test_parse_npm_skips_deprecated_and_prereleases():
    payload = npm_payload({"1.0.0": 90, "1.1.0": 60, "2.0.0-beta.1": 30}, deprecated=("1.1.0",))
    assert [release.text for release in pv.parse_npm(payload)] == ["1.0.0"]


def test_parse_github_skips_drafts_and_prereleases_and_keeps_tag():
    stamp = "2026-10-01T00:00:00Z"
    payload = [
        {
            "tag_name": "v6.1.0",
            "published_at": stamp,
            "draft": False,
            "prerelease": False,
        },
        {"tag_name": "v6", "published_at": stamp, "draft": False, "prerelease": False},
        {
            "tag_name": "v7.0.0",
            "published_at": None,
            "draft": True,
            "prerelease": False,
        },
        {
            "tag_name": "v7.0.0-rc1",
            "published_at": stamp,
            "draft": False,
            "prerelease": True,
        },
        {
            "tag_name": "core@7.0.0",
            "published_at": stamp,
            "draft": False,
            "prerelease": False,
        },
    ]
    parsed = pv.parse_github(payload)
    assert [(release.text, release.version) for release in parsed] == [("v6.1.0", (6, 1, 0))]


def test_choose_runtime_python():
    assert pv.choose_runtime(PYTHON_CYCLES, date(2026, 12, 30), lts_only=False) == "3.13"


def test_choose_runtime_python_day_before_bugfix_phase_ends():
    assert pv.choose_runtime(PYTHON_CYCLES, date(2026, 9, 30), lts_only=False) == "3.12"


def test_choose_runtime_node_counts_lts_only():
    assert pv.choose_runtime(NODE_CYCLES, date(2026, 12, 30), lts_only=True) == "24"


def test_choose_runtime_ignores_end_of_life_lines():
    with pytest.raises(pv.PickError):
        pv.choose_runtime(PYTHON_CYCLES[-1:], date(2026, 12, 30), lts_only=False)


def test_resolve_mixes_sources(registry):
    registry["/pypi/ruff/json"] = pypi_payload({"0.16.10": 60, "0.17.8": 20})
    registry["/@biomejs%2Fbiome"] = npm_payload({"2.5.15": 60, "2.6.12": 20})
    undated = {"cycle": "3.16", "support": True, "eol": False, "lts": False}
    registry["/python.json"] = [undated, *PYTHON_CYCLES]
    picks = pv.resolve(["python", "pypi:ruff", "npm:@biomejs/biome"], NOW)
    assert {spec: pick.chosen for spec, pick in picks.items()} == {
        "python": "3.13",
        "pypi:ruff": "0.16.10",
        "npm:@biomejs/biome": "2.5.15",
    }
    assert picks["pypi:ruff"].current == "0.17.8"


def test_resolve_github_adds_commit_sha(monkeypatch):
    def run_gh(path, jq=None):
        if path.startswith("repos/actions/checkout/releases"):
            return json.dumps(
                [
                    {
                        "tag_name": tag,
                        "published_at": ago(days).isoformat(),
                        "draft": False,
                        "prerelease": False,
                    }
                    for tag, days in (("v7.0.1", 60), ("v6.1.0", 200))
                ]
            )
        assert (path, jq) == ("repos/actions/checkout/commits/v6.1.0", ".sha")
        return "d23441a\n"

    monkeypatch.setattr(pv, "run_gh", run_gh)
    pick = pv.resolve(["gh:actions/checkout"], NOW)["gh:actions/checkout"]
    assert (pick.chosen, pick.sha) == ("v6.1.0", "d23441a")


def test_resolve_names_the_failing_spec(registry):
    registry["/pypi/ruff/json"] = pypi_payload({"0.16.10": 60})
    with pytest.raises(pv.PickError, match="pypi:no-such-package"):
        pv.resolve(["pypi:ruff", "pypi:no-such-package"], NOW)


@pytest.mark.usefixtures("registry")
@pytest.mark.parametrize(
    "spec",
    ["ruff", "pip:ruff", "pypi:", "pypi:a/b", "gh:checkout", "pypi:ruff=latest", "pypi:ruff="],
)
def test_resolve_rejects_malformed_spec(spec):
    with pytest.raises(pv.PickError, match="spec"):
        pv.resolve([spec], NOW)


@pytest.mark.parametrize(
    ("spec", "chosen", "expected"),
    [
        ("pypi:ruff", "0.16.10", "ruff~=0.16.10"),
        ("pypi:two-part", "1.1", "two-part~=1.1.0"),
        ("npm:vite", "8.3.8", "vite@~8.3.8"),
        ("npm:@biomejs/biome", "2.5.15", "@biomejs/biome@~2.5.15"),
        ("npm:typescript=6", "6.0.3", "typescript@~6.0.3"),
    ],
)
def test_constraint_format(spec, chosen, expected):
    pick = pv.Pick(spec, chosen, chosen, "2026-10-01", "previous line", None)
    assert pick.constraint == expected


@pytest.fixture
def package_json(tmp_path, registry):
    registry["/react"] = npm_payload({"19.2.9": 60, "19.3.1": 20})
    registry["/typescript"] = npm_payload({"6.0.3": 90, "7.0.2": 60, "7.1.2": 20})
    path = tmp_path / "package.json"
    path.write_text(
        json.dumps(
            {
                "name": "frontend",
                "scripts": {"dev": "vite"},
                "dependencies": {"react": "^19.3.1", "local": "file:../local"},
                "devDependencies": {"typescript": "~7.0.2", "shared": "workspace:*"},
            },
            indent=2,
        )
        + "\n"
    )
    return path


def test_rewrite_package_json_pins_direct_dependencies(package_json):
    pv.rewrite_package_json(package_json, [], NOW)
    text = package_json.read_text()
    manifest = json.loads(text)
    assert manifest["dependencies"] == {"react": "~19.2.9", "local": "file:../local"}
    assert manifest["devDependencies"] == {
        "typescript": "~7.0.2",
        "shared": "workspace:*",
    }
    assert list(manifest) == ["name", "scripts", "dependencies", "devDependencies"]
    assert text.endswith("}\n")


def test_rewrite_package_json_applies_overrides(package_json):
    pv.rewrite_package_json(package_json, ["npm:typescript=6"], NOW)
    assert json.loads(package_json.read_text())["devDependencies"]["typescript"] == "~6.0.3"


def test_rewrite_package_json_untouched_on_error(package_json, registry):
    del registry["/typescript"]
    before = package_json.read_text()
    with pytest.raises(pv.PickError, match="npm:typescript"):
        pv.rewrite_package_json(package_json, [], NOW)
    assert package_json.read_text() == before


@pytest.mark.parametrize(
    ("output", "expected"),
    [("version", "0.16.10\n"), ("constraint", "ruff~=0.16.10\n")],
)
def test_main_prints_requested_format(registry, capsys, output, expected):
    registry["/pypi/ruff/json"] = pypi_payload({"0.16.10": 900, "0.17.8": 800})
    assert pv.main(["--format", output, "pypi:ruff"]) == 0
    assert capsys.readouterr().out == expected


def test_main_prints_json_by_default(registry, capsys):
    registry["/pypi/ruff/json"] = pypi_payload({"0.16.10": 900, "0.17.8": 800})
    assert pv.main(["pypi:ruff"]) == 0
    record = json.loads(capsys.readouterr().out)["pypi:ruff"]
    assert (record["current"], record["chosen"]) == ("0.17.8", "0.16.10")
    assert (record["reason"], record["sha"]) == ("previous line", None)


@pytest.mark.usefixtures("registry")
def test_main_returns_1_and_prints_reason_on_error(capsys):
    assert pv.main(["pypi:ruff"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "pypi:ruff" in captured.err
