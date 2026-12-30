# new-python-project

![version](https://img.shields.io/badge/version-0.2.0-blue)
![license](https://img.shields.io/badge/license-MIT-green)

A Claude Code skill that takes a new Python project from an empty directory to a public GitHub
repository with working checks, coverage reports and a protected `main`.

No third-party project template is involved. `uv init` generates the package, and the rest comes
from template files in this plugin.

## What you get

| Part | Details |
|------|---------|
| [uv](https://docs.astral.sh/uv/) | Package, environment, lock file |
| [ruff](https://docs.astral.sh/ruff/) | Default rules plus Google-style docstrings (`D`) and pure pytest (`PT`) |
| [mypy](https://mypy.readthedocs.io) | Default settings |
| [wemake-python-styleguide](https://wemake-python-styleguide.readthedocs.io) | Default settings, as `make wps`. Tests are exempt from three rules, as in wemake's own repository |
| [pytest](https://docs.pytest.org) | Fails below 80% coverage |
| [pre-commit](https://pre-commit.com) | [gitleaks](https://github.com/gitleaks/gitleaks) and all linters on every commit |
| GitHub Actions | One job, `check`. Actions are pinned by commit |
| [Codecov](https://about.codecov.io) | Uploads through OIDC, no token to store |
| GitHub | Protected `main`, Dependabot alerts and security updates |
| `CLAUDE.md`, `README.md`, `Makefile` | Project rules and commands |

A [Typer](https://typer.tiangolo.com) CLI and a Dockerfile are optional.

## Versions

A fresh release is where new bugs and compromised packages show up first, so the skill does not
install it:

- a package gets the last patch of the previous release line. If the newest is 0.17.8, that is the
  last 0.16.x;
- nothing younger than 14 days is installed, transitive dependencies included;
- Python is the newest version whose bug-fix phase is over;
- if a vulnerability is fixed only in the current line, the skill takes that line and says so.

You can ask the script directly:

```console
$ python3 skills/new-python-project/scripts/pick_versions.py --format constraint pypi:ruff
ruff~=0.16.10
```

It reads PyPI, npm, GitHub releases (through `gh`) and [endoflife.date](https://endoflife.date),
and needs only the standard library.

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.9 or newer
- [GitHub CLI](https://cli.github.com), signed in (`gh auth login`)
- [Codecov](https://github.com/apps/codecov) connected to your GitHub account, once. The free plan
  is enough. Codecov needs it to report in pull requests. A failed upload is not hidden: it makes
  CI red

## Install

```
/plugin marketplace add AABur/cc-garden
/plugin install new-python-project@cc-garden
```

## Usage

The skill starts by itself when a project begins from zero and its design is agreed. You can also
ask: **"new python project"**, **"scaffold a python app"**, **"let's start coding"**.

It shows one summary with everything it is about to create, including the GitHub owner and name,
and waits for your answer. The account comes from `gh`; your email is not written to
`pyproject.toml`.

If the project needs a web UI, [new-js-project](../new-js-project/) runs next and adds `frontend/`.

## Good to know

- **The repository is public.** GitHub protects branches for free only in public repositories. You
  can make yours private later; on a free plan the protection then stops working.
- **`main` is protected from you as well.** Every change goes through a pull request with a green
  `check` job. No approval is needed, so you can work alone.
- **wemake is strict.** Its defaults allow, for example, 7 functions and classes per module and 5
  local variables per function.

## Development

```bash
python3 -m pytest plugins/new-python-project tests   # from the repository root, no network
```

`scripts/pick_versions.py`, `scripts/render.py` and `assets/github/branch-protection.json` are also
shipped with `new-js-project`. A test checks that the copies are identical.

## License

[MIT](LICENSE)
