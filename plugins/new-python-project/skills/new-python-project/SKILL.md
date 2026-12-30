---
name: new-python-project
description: >-
  Use when a new project starts from zero and the architecture discussion is
  done but no code exists yet (empty directory or no repo) — Python is the
  default backend language, so this runs for every new project unless another
  language was explicitly chosen. Also on "new python project", "start a
  project", "scaffold a python app", "let's start coding" right after a design
  discussion. Skip when working in an existing project, adding a feature, or
  asking general Python questions. Covers: uv, ruff, mypy,
  wemake-python-styleguide, pytest with coverage, hooks with gitleaks, GitHub
  Actions, Codecov, a public GitHub repo with a protected main branch, and the
  project CLAUDE.md.
---

# New Python Project

`uv init` generates the package, templates in `assets/` add the tooling, and
`scripts/pick_versions.py` chooses every version. Follow the steps in order.

Never write a version number from memory. The rule the script applies: not the current release
line, but the last patch of the previous one, at least 14 days old. Python itself is the newest
version whose bug-fix phase is over.

`${CLAUDE_SKILL_DIR}` is this skill's directory. If it was not substituted, use the directory
this file is in.

## Step 1 — Prerequisites

```bash
uv --version
python3 --version        # 3.9+, runs the scripts of this skill
gh auth status
gh api user --jq .login  # default owner of the repository
git config user.name     # author name
```

If something is missing, stop and show the fix: [uv](https://docs.astral.sh/uv/getting-started/installation/),
[gh](https://cli.github.com), then `gh auth login`.

## Step 2 — One summary, one answer

Take what the design discussion has settled; propose defaults for the rest:

- `slug`: the project name in lowercase with hyphens. Directory and repository name.
- `package`: the slug with underscores. It must not be a keyword or a standard library module.
- `description`: one sentence.
- License: MIT. CLI (Typer): no, unless the design has one. Docker: no.
- `owner`: the signed-in account.

Check that the name is free: `gh repo view <owner>/<slug>` must fail. Then show the summary and wait:

```
Project:  <slug> (package <package>)
          <description>
CLI:      no      Docker: no      License: MIT
GitHub:   github.com/<owner>/<slug>, public
Codecov:  has to be connected to <owner> once: https://github.com/apps/codecov

Is everything right, and is Codecov connected?
```

If Codecov is limited to selected repositories, the new one has to be added there.

The user can change any line, for example the owner to an organization. Create nothing before the
answer.

This skill creates **public** repositories only, because GitHub protects `main` for free only in
those. If the user wants a private one, say so and let them decide: they can switch the repository
to private later, and on a free plan the protection stops working then.

## Step 3 — Generate

Work in the current directory if it is empty, otherwise in `./<slug>`.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --format version python
uv init --bare --package --no-workspace --author-from none --python <python> --name <slug> <dir>
cd <dir>
git init -b main
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/base" . \
  slug=<slug> package=<package> owner=<owner> 'description=<description>'
```

- `--author-from none` keeps the email address out of the public `pyproject.toml`.
- Run `git init` even inside another repository: the project needs its own.
- `render.py` writes nothing if a file is in the way. Ask the user what to do with that file.

Optional parts:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/cli" . slug=<slug> package=<package>
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/docker" . package=<package>
```

## Step 4 — Complete pyproject.toml

Append the rendered tool sections:

```bash
cat pyproject.*.toml >> pyproject.toml && rm pyproject.*.toml
```

Then edit `pyproject.toml`:

- under `version` in `[project]`, with quotes in the values escaped:

  ```toml
  description = "<description>"
  readme = "README.md"
  license = "MIT"
  license-files = ["LICENSE"]
  authors = [{ name = "<git user.name>" }]
  ```

- in `[build-system]`, replace the `requires` value with the output of
  `pick_versions.py --format constraint pypi:uv-build`. `uv init` puts the current line there.

License text, with year and author filled in where the license has them:

```bash
gh api licenses/mit --jq .body > LICENSE
```

With a CLI, add Typer and a usage example to `README.md`:

```bash
uv add "$(python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --format constraint pypi:typer)"
```

## Step 5 — Install and verify

```bash
uv sync
uv audit
uv run pre-commit install
git add -A
make check
uv run pre-commit run --all-files
```

Everything must pass; show the output. Fix the code, do not loosen the rules.

If `uv audit` reports a vulnerability in a direct dependency and only the current line has the
fix, take that version: `pick_versions.py --format constraint 'pypi:<name>=<X.Y.Z>'`. If it is
younger than 14 days, also add `<name> = false` to `[tool.uv.exclude-newer-package]`. Tell the user.

## Step 6 — GitHub

```bash
git commit -m "feat: initial project setup"
gh repo create <owner>/<slug> --public --source=. --remote=origin --push --description '<description>'

gh api -X PUT 'repos/{owner}/{repo}/branches/main/protection' \
  --input "${CLAUDE_SKILL_DIR}/assets/github/branch-protection.json"
gh api -X PUT 'repos/{owner}/{repo}/vulnerability-alerts'
gh api -X PUT 'repos/{owner}/{repo}/automated-security-fixes'
```

Leave `{owner}` and `{repo}` as they are: `gh` fills them in from the remote. This first push is the
only direct push to `main`.

Read the settings back and compare with `assets/github/branch-protection.json`:

```bash
gh api 'repos/{owner}/{repo}/branches/main/protection' --jq '{checks: .required_status_checks.contexts,
  approvals: .required_pull_request_reviews.required_approving_review_count,
  admins: .enforce_admins.enabled, force_push: .allow_force_pushes.enabled}'
```

Wait for the first run: `gh run watch --exit-status "$(gh run list --workflow ci.yml --limit 1 --json databaseId --jq '.[0].databaseId')"`.
If the list is still empty, repeat after a few seconds. If only the Codecov step failed, have the
user check the connection, then `gh run rerun --failed`.

## Step 7 — Report

Say what was created, with links, and what was actually verified:

```
https://github.com/<owner>/<slug> (public)

  main       protected, for the owner too: pull request with a green `check` job
  CI         <result of the first run>
  Codecov    https://codecov.io/gh/<owner>/<slug>: <coverage>
  Versions   <packages that follow an exception, with the reason; otherwise "all by the rule">

Next: git switch -c feat/<name>
```

If the project has a web UI, continue with the `new-js-project` skill.

## Common problems

| Symptom | Cause and fix |
|---|---|
| `render.py`: already exists | The directory is not empty. Do not delete anything without asking |
| `render.py`: package name is not allowed | Choose another `package`; the slug can stay |
| `uv sync` finds no version of a package | Every matching release is younger than 14 days. Take the version from `pick_versions.py` |
| mypy: Duplicate module named | A directory under `tests/` has no `__init__.py` |
| Protection returns 403 "Upgrade to GitHub Pro" | The repository is private. Protection is free for public ones |
| Push to `main` rejected | This is the protection working. Use a branch and a pull request |
