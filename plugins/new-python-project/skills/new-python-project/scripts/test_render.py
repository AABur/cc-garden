"""Tests for template rendering. No test touches the network."""

from datetime import datetime, timezone

import pytest

import pick_versions as pv
import render

NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)
VALUES = {"slug": "widget-parser", "package": "widget_parser"}


@pytest.fixture
def assets(tmp_path):
    """Return a function that adds a template and gives back the assets directory."""
    root = tmp_path / "assets"

    def add(name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return root

    return add


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "project"
    path.mkdir()
    return path


@pytest.fixture
def versions(monkeypatch):
    """Replace the registries with fixed picks and record what was asked for."""
    asked = []
    known = {
        "python": ("3.13", None),
        "pypi:ruff": ("0.16.10", None),
        "gh:actions/checkout": ("v6.1.0", "d23441a"),
    }

    def resolve(specs, now):
        asked.extend(specs)
        return {
            spec: pv.Pick(spec, "9.9.9", known[spec][0], None, "previous line", known[spec][1])
            for spec in specs
        }

    monkeypatch.setattr(pv, "resolve", resolve)
    return asked


def test_render_fills_values_in_text_and_paths(assets, target, versions):
    root = assets("src/{{package}}/version.py.tmpl", 'NAME = "{{slug}}"\n')
    written = render.render(root, target, VALUES, NOW)
    assert written == [target / "src/widget_parser/version.py"]
    assert written[0].read_text() == 'NAME = "widget-parser"\n'
    assert versions == []


def test_render_strips_suffix_and_dot_prefix(assets, target):
    assets("dot-gitignore.tmpl", ".venv\n")
    root = assets("dot-github/workflows/ci.yml.tmpl", "name: CI\n")
    render.render(root, target, VALUES, NOW)
    assert (target / ".gitignore").is_file()
    assert (target / ".github/workflows/ci.yml").is_file()


def test_render_ignores_files_that_are_not_templates(assets, target):
    assets(".DS_Store", "junk")
    root = assets("Makefile.tmpl", "check:\n\ttrue\n")
    assert render.render(root, target, VALUES, NOW) == [target / "Makefile"]


def test_render_keeps_github_expressions(assets, target):
    root = assets("ci.yml.tmpl", "if: ${{ github.actor }} {{slug}}\n")
    render.render(root, target, VALUES, NOW)
    assert (target / "ci.yml").read_text() == "if: ${{ github.actor }} widget-parser\n"


def test_render_resolves_versions_from_placeholders(assets, target, versions):
    assets("a.toml.tmpl", '"ruff~={{pypi:ruff}}"\n')
    root = assets(
        "b.yml.tmpl", "{{python}} actions/checkout@{{gh:actions/checkout}} {{pypi:ruff}}\n"
    )
    render.render(root, target, VALUES, NOW)
    assert (target / "a.toml").read_text() == '"ruff~=0.16.10"\n'
    assert (target / "b.yml").read_text() == "3.13 actions/checkout@d23441a # v6.1.0 0.16.10\n"
    assert sorted(versions) == ["gh:actions/checkout", "pypi:ruff", "python"]


def test_render_does_not_expand_placeholders_inside_values(assets, target, versions):
    root = assets("README.md.tmpl", "{{slug}}\n")
    render.render(root, target, {"slug": "a {{pypi:ruff}} \\1 b"}, NOW)
    assert (target / "README.md").read_text() == "a {{pypi:ruff}} \\1 b\n"
    assert versions == []


def test_render_refuses_to_overwrite_and_writes_nothing(assets, target):
    assets("Makefile.tmpl", "new\n")
    root = assets("README.md.tmpl", "new\n")
    (target / "README.md").write_text("mine\n")
    with pytest.raises(render.RenderError, match="README.md"):
        render.render(root, target, VALUES, NOW)
    assert (target / "README.md").read_text() == "mine\n"
    assert not (target / "Makefile").exists()


def test_render_lists_missing_values(assets, target):
    root = assets("a.tmpl", "{{owner}} {{slug}} {{year}}\n")
    with pytest.raises(render.RenderError, match="owner, year"):
        render.render(root, target, VALUES, NOW)
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("name", ["2048", "class", "json", "My-App", "my app", ""])
def test_render_rejects_bad_package_name(assets, target, name):
    root = assets("a.tmpl", "text\n")
    with pytest.raises(render.RenderError, match="package"):
        render.render(root, target, {"package": name}, NOW)


def test_render_fails_without_templates(tmp_path, target):
    with pytest.raises(render.RenderError, match="no templates"):
        render.render(tmp_path / "missing", target, VALUES, NOW)


def test_main_writes_files_and_lists_them(assets, target, capsys):
    root = assets("Makefile.tmpl", "check:\n\techo {{slug}}\n")
    assert render.main([str(root), str(target), "slug=a=b"]) == 0
    assert (target / "Makefile").read_text() == "check:\n\techo a=b\n"
    assert "Makefile" in capsys.readouterr().out


def test_main_returns_1_on_error(assets, target, monkeypatch, capsys):
    def resolve(specs, now):
        raise pv.PickError("pypi:ruff: unreachable")

    monkeypatch.setattr(pv, "resolve", resolve)
    root = assets("a.tmpl", "{{pypi:ruff}}\n")
    assert render.main([str(root), str(target)]) == 1
    assert "pypi:ruff" in capsys.readouterr().err
    assert list(target.iterdir()) == []
