"""Copy template files into a project and fill in their placeholders.

Usage:
    render.py ASSETS_DIR TARGET_DIR [KEY=VALUE...]

Only files ending in `.tmpl` are templates; the suffix is removed, and a path part
starting with `dot-` gets a leading dot. `{{key}}` takes KEY=VALUE, in paths as well.
`{{python}}`, `{{node}}`, `{{pypi:NAME}}`, `{{npm:NAME}}` take the version chosen by
pick_versions.py, and `{{gh:OWNER/REPO}}` takes `COMMIT_SHA # TAG`. GitHub expressions
like `${{ github.ref }}` are left alone. Existing files are never overwritten: if one is
in the way, nothing is written at all.
"""

from __future__ import annotations

import argparse
import keyword
import pkgutil
import re
import sys
import sysconfig
from datetime import datetime, timezone
from pathlib import Path

import pick_versions as pv

SUFFIX = ".tmpl"
PLACEHOLDER = re.compile(r"(?<!\$)\{\{([^{}\s]+)\}\}")


class RenderError(Exception):
    """The templates cannot be rendered."""


def _check_package_name(name: str) -> None:
    stdlib = {module.name for module in pkgutil.iter_modules([sysconfig.get_path("stdlib")])}
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or keyword.iskeyword(name):
        raise RenderError(f"package name {name!r} is not a lowercase Python identifier")
    if name in stdlib or name in sys.builtin_module_names:
        raise RenderError(f"package name {name!r} hides a standard library module")


def _output_path(template: Path) -> str:
    parts = [f".{part[4:]}" if part.startswith("dot-") else part for part in template.parts]
    return "/".join(parts)[: -len(SUFFIX)]


def _with_versions(names: set[str], values: dict[str, str], now: datetime) -> dict[str, str]:
    specs = sorted(name for name in names if name in pv.RUNTIMES or ":" in name)
    missing = sorted(names - values.keys() - set(specs))
    if missing:
        raise RenderError("no value for: " + ", ".join(missing))
    picks = pv.resolve(specs, now) if specs else {}
    versions = {
        spec: f"{pick.sha} # {pick.chosen}" if pick.sha else pick.chosen
        for spec, pick in picks.items()
    }
    return {**values, **versions}


def render(assets: Path, target: Path, values: dict[str, str], now: datetime) -> list[Path]:
    """Render every template under `assets` into `target` and return the new files."""
    if "package" in values:
        _check_package_name(values["package"])
    templates = {
        _output_path(path.relative_to(assets)): path.read_text(encoding="utf-8")
        for path in sorted(assets.rglob("*" + SUFFIX))
    }
    if not templates:
        raise RenderError(f"no templates in {assets}")
    names = {
        name for item in templates.items() for text in item for name in PLACEHOLDER.findall(text)
    }
    filled = _with_versions(names, values, now)

    def fill(text: str) -> str:
        return PLACEHOLDER.sub(lambda match: filled[match[1]], text)

    output = {target / fill(name): fill(text) for name, text in templates.items()}
    existing = [str(path) for path in output if path.exists()]
    if existing:
        raise RenderError("already exists: " + ", ".join(existing))
    for path, text in output.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return list(output)


def _key_value(text: str) -> tuple[str, str]:
    key, separator, value = text.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError(f"{text!r} is not KEY=VALUE")
    return key, value


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("assets", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("values", nargs="*", type=_key_value, metavar="KEY=VALUE")
    options = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    try:
        written = render(options.assets, options.target, dict(options.values), now)
    except (RenderError, pv.PickError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
