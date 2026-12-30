"""Checks that hold across the two project bootstrap plugins."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = {
    name: ROOT / "plugins" / name / "skills" / name
    for name in ("new-python-project", "new-js-project")
}
REMOVED_TOOLS = re.compile(r"copier|\bgtm\b|semgrep|cliff|renovate|toptal", re.IGNORECASE)
PLACEHOLDER = re.compile(r"(?<!\$)\{\{([^{}\s]+)\}\}")
SKILLS = pytest.mark.parametrize("skill", PLUGINS.values(), ids=PLUGINS)


def text_files(folder):
    return [
        path
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.name != ".DS_Store" and "__pycache__" not in path.parts
    ]


def templates(skill):
    return sorted((skill / "assets").rglob("*.tmpl"))


@pytest.mark.parametrize("name", ["pick_versions.py", "render.py"])
def test_scripts_are_identical(name):
    first, second = (skill / "scripts" / name for skill in PLUGINS.values())
    assert first.read_bytes() == second.read_bytes()


def test_branch_protection_is_identical():
    first, second = (skill / "assets/github/branch-protection.json" for skill in PLUGINS.values())
    assert first.read_bytes() == second.read_bytes()


@SKILLS
def test_no_removed_tools(skill):
    plugin = skill.parent.parent
    found = {
        str(path.relative_to(ROOT)): REMOVED_TOOLS.findall(path.read_text())
        for path in text_files(plugin)
        if REMOVED_TOOLS.search(path.read_text())
    }
    assert found == {}


def test_no_removed_tools_in_marketplace():
    manifest = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    entries = [entry for entry in manifest["plugins"] if entry["name"] in PLUGINS]
    assert len(entries) == len(PLUGINS)
    assert not REMOVED_TOOLS.search(json.dumps(entries))


@SKILLS
def test_no_author_data(skill):
    private = re.compile(r"aabur|burchenko|[\w.]+@[\w-]+\.(?:com|ru|org)", re.IGNORECASE)
    found = {
        str(path.relative_to(ROOT)): private.findall(path.read_text())
        for path in text_files(skill)
        if private.search(path.read_text())
    }
    assert found == {}


@SKILLS
def test_templates_hold_no_version_numbers(skill):
    assert templates(skill)
    found = {
        str(path.relative_to(ROOT)): re.findall(r"\b\d+\.\d+\.\d+\b", path.read_text())
        for path in templates(skill)
    }
    assert {name: versions for name, versions in found.items() if versions} == {}


@SKILLS
def test_every_asset_is_a_template(skill):
    plain = [path.name for path in text_files(skill / "assets") if path.suffix != ".tmpl"]
    assert plain == ["branch-protection.json"]


@SKILLS
def test_assets_named_in_docs_exist(skill):
    docs = [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]
    named = {
        name.rstrip("/.")
        for doc in docs
        for name in re.findall(r"\b((?:assets|scripts|references)/[\w./{}-]*)", doc.read_text())
    }
    assert named
    assert [name for name in sorted(named) if not (skill / name).exists()] == []


@SKILLS
def test_every_action_is_a_version_placeholder(skill):
    uses = [
        line.split("uses:")[1].strip()
        for path in templates(skill)
        for line in path.read_text().splitlines()
        if "uses:" in line
    ]
    assert uses
    for action in uses:
        name, _, version = action.partition("@")
        assert version == "{{gh:" + name + "}}"


@SKILLS
def test_every_value_is_documented_in_the_skill(skill):
    """A template must not need a KEY=VALUE that no document passes to render.py."""
    docs = [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]
    passed = {key for doc in docs for key in re.findall(r"\b([a-z_]+)=", doc.read_text())}
    needed = {
        name
        for path in templates(skill)
        for name in PLACEHOLDER.findall(str(path) + path.read_text())
        if ":" not in name and name not in {"python", "node"}
    }
    assert needed - passed == set()


def test_branch_protection_payload():
    path = PLUGINS["new-python-project"] / "assets/github/branch-protection.json"
    assert json.loads(path.read_text()) == {
        "required_status_checks": {"strict": False, "contexts": ["check"]},
        "enforce_admins": True,
        "required_pull_request_reviews": {"required_approving_review_count": 0},
        "restrictions": None,
        "allow_force_pushes": False,
        "allow_deletions": False,
    }


@SKILLS
def test_evals_and_manifest_are_valid(skill):
    evals = json.loads((skill / "evals/evals.json").read_text())
    manifest = json.loads((skill.parent.parent / ".claude-plugin/plugin.json").read_text())
    assert evals["skill_name"] == manifest["name"] == skill.name
    assert (skill.parent.parent / "LICENSE").is_file()


@SKILLS
def test_run_lookup_names_the_workflow(skill):
    """Dependabot starts runs of its own, so the latest run is not always the CI run."""
    docs = [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]
    lookups = [
        line for doc in docs for line in doc.read_text().splitlines() if "gh run list" in line
    ]
    assert lookups
    assert [line for line in lookups if "--workflow" not in line] == []


def test_checks_are_watched_only_after_they_exist():
    """`gh pr checks` fails while GitHub has not started the jobs yet."""
    lines = (PLUGINS["new-js-project"] / "SKILL.md").read_text().splitlines()
    before = lines[lines.index("gh pr checks --watch") - 1]
    assert before.startswith("for ") and "gh pr checks" in before
