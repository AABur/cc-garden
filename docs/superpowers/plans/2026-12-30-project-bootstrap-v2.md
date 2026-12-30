# Project bootstrap skills v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild `new-python-project` and `new-js-project` on official generators plus own reference files, with every version chosen by one tested rule.

**Architecture:** Each skill ships `assets/` (templates), `scripts/pick_versions.py` (the version rule) and `scripts/render.py` (copies templates and fills placeholders). Templates name the packages they need as placeholders, so version numbers never live in the skill. `SKILL.md` only orchestrates: generator, render, install, checks, GitHub.

**Tech Stack:** Python standard library for scripts, pytest for their tests, `uv`, `npm`, `gh`.

**Spec:** `docs/superpowers/specs/2026-12-30-project-bootstrap-v2-design.md`

## Global Constraints

- Project files are in English only. No account name, email or project name of the author in `SKILL.md`, references, assets or evals.
- Scripts use the standard library only and run on Python 3.9+ (`python3` of a stock macOS).
- `scripts/pick_versions.py` and `scripts/render.py` are byte-identical in both plugins.
- Never the current release line; minimum age 14 days; constraints `~=X.Y.Z` (Python), `~X.Y.Z` (npm).
- ruff: no `select`, `extend-select = ["D", "PT"]`, `convention = "google"`. mypy: defaults. wemake: `select = WPS`, defaults.
- Coverage threshold 80% in both stacks. Codecov: OIDC, `fail_ci_if_error: true`, informational statuses.
- `main`: pull request required with 0 approvals, required job `check` (and `frontend`), `enforce_admins: true`, no force pushes, no deletion.
- Repositories are created public, after the user has confirmed the summary that says so.
- Not part of this work, never commit with it: `CLAUDE.md`, `.gitignore`, `.pre-commit-config.yaml` in the repo root.
- Commits: conventional, first line under 50 characters, no attribution lines. No push without the user's request.

## Facts verified on 2026-12-30

- `uv init --bare --package --no-workspace` creates only `pyproject.toml`, so templates never overwrite generated files. Without `--no-workspace` it joins a parent project; inside a parent Git repository it does not run `git init`.
- `uv init --description` does not escape double quotes and writes invalid TOML. The skill sets the description itself.
- A relative `exclude-newer` is stored in `uv.lock` as a span (`P14D`), so `uv sync --locked` does not depend on the date. uv 0.13.16 accepts a lock file written by 0.11.28.
- The scaffold passes ruff, wemake and mypy with no ignores. mypy rejects two test files with the same name unless test directories are packages.
- wemake reports `WPS202` for a test module with more than 7 members (defaults, kept as decided).
- `npm exec` and `npm create` honour `min-release-age` (npm source).

## Review Focus

1. The target directory already has files: `render.py` reports them and writes nothing (Task 2).
2. The registry is unreachable or a package does not exist: exit code 1, the package is named, `package.json` stays untouched (Task 1).
3. The project name gives an invalid or shadowing package name (`2048`, `class`, `json`): `render.py` refuses it (Task 2).
4. The project directory is inside another Git repository or uv workspace: the project gets its own repository on `main` (Task 4 dry run).
5. The description contains quotes: generated files stay valid (Task 4 dry run).

## File Structure

```
plugins/new-python-project/
  LICENSE, README.md, .claude-plugin/plugin.json
  skills/new-python-project/
    SKILL.md
    assets/base/      dot-gitignore dot-flake8 dot-pre-commit-config.yaml dot-python-version
                      Makefile README.md CLAUDE.md codecov.yml pyproject.tools.toml
                      dot-github/workflows/ci.yml src/{{package}}/{__init__,version}.py
                      tests/{__init__,test_version}.py
    assets/cli/       src/{{package}}/cli.py tests/test_cli.py
    assets/docker/    Dockerfile dot-dockerignore
    assets/github/    branch-protection.json
    scripts/          pick_versions.py render.py test_pick_versions.py test_render.py
    evals/evals.json
plugins/new-js-project/
  LICENSE, README.md, .claude-plugin/plugin.json
  skills/new-js-project/
    SKILL.md
    references/standalone-repo.md
    assets/app/       dot-npmrc dot-node-version biome.json vite.config.ts openapi-ts.config.ts
                      playwright.config.ts e2e/smoke.spec.ts src/{App,App.test,main}.tsx
                      src/index.css src/test/setup.ts
    assets/repo/      dot-github/workflows/frontend.yml
    assets/fragments/ pre-commit-hook.yaml claude-md-section.md
    assets/standalone/ dot-pre-commit-config.yaml codecov.yml CLAUDE.md README.md
    assets/github/    branch-protection.json
    scripts/          pick_versions.py render.py
    evals/evals.json
tests/test_bootstrap_skills.py   cross-plugin checks
```

Every asset ends with `.tmpl` (removed on render) so that pytest, Git and Claude Code do not treat templates as live files. `dot-` at the start of a path part becomes `.`. The two `references/conventions.md` files are replaced by assets.

---

### Task 0: Checkpoint

**Files:** existing uncommitted work in both plugins, `marketplace.json`, root `README.md`; spec and plan.

- [x] **Step 1:** Check the diff for secrets (`gitleaks dir` on both plugins and `docs/superpowers`). Expected: no leaks.
- [x] **Step 2:** Commit `docs: add project bootstrap v2 design and plan` (spec, plan).
- [x] **Step 3:** Commit `feat: add new-js-project plugin draft` (both plugins, marketplace entry, README row), by explicit paths.

### Task 1: The version rule

**Files:**
- Create: `plugins/new-python-project/skills/new-python-project/scripts/pick_versions.py`
- Test: `.../scripts/test_pick_versions.py`

**Interfaces — produces:**
- `Release(version: tuple[int, int, int], text: str, published: datetime)`, `Pick(spec, current, chosen, published, reason, sha)` with `Pick.constraint -> str`
- `choose(releases: list[Release], now: datetime, within: str = "") -> tuple[Release, str]`
- `parse_pypi(payload) / parse_npm(payload) / parse_github(payload) -> list[Release]`
- `choose_runtime(cycles: list[dict], today: date, lts_only: bool) -> str`
- `resolve(specs: list[str], now: datetime) -> dict[str, Pick]`; raises `PickError` naming the spec
- `rewrite_package_json(path: Path, overrides: list[str], now: datetime) -> dict[str, Pick]`
- Spec syntax: `python`, `node`, `pypi:NAME`, `npm:NAME`, `gh:OWNER/REPO`, each package optionally with `=MAJOR`, `=MAJOR.MINOR` or `=X.Y.Z`
- CLI: `pick_versions.py [--format json|constraint|version] [--package-json PATH] SPEC...`

Semantics of `=…`: restrict the releases to that prefix, then apply the rule. `npm:typescript=6` gives 6.0.3, `npm:@types/node=24` stays on 24. An exact `=X.Y.Z` also skips the age limit: this is the exception for a vulnerability fixed only in a fresh release.

- [x] **Step 1: Write the failing tests.** One test per branch, no network (`fetch_json` and `run_gh` are patched):

```python
@pytest.mark.parametrize(("releases", "expected", "reason"), [
    ({"1.2.0": 90, "1.2.3": 40, "1.3.0": 30}, "1.2.3", "previous line"),
    ({"0.168.1": 40, "0.169.1": 3, "0.170.5": 1}, "0.168.1", "previous line"),   # young line skipped
    ({"6.0.0": 300, "6.1.0": 200, "7.0.1": 60}, "6.1.0", "previous major"),
    ({"1.0.0": 60, "1.0.1": 30}, "1.0.1", "only line"),
    ({"4.2.4": 60, "4.3.5": 30, "3.9.9": 5}, "4.2.4", "previous line"),          # stays in the major
])
def test_choose_applies_rule(releases, expected, reason): ...

def test_choose_fails_when_everything_is_younger_than_14_days(): ...   # raises PickError
def test_choose_within_major_ignores_newer_majors(): ...               # {"6.0.3","7.0.2","7.1.2"}, "6" -> 6.0.3
def test_choose_exact_version_skips_age_limit(): ...                   # "1.3.1" published 1 day ago
def test_parse_pypi_skips_prereleases_and_yanked(): ...
def test_parse_npm_skips_deprecated(): ...
def test_parse_github_skips_drafts_and_prereleases_and_keeps_tag(): ...  # text == "v6.1.0"
def test_choose_runtime_python(): ...   # real cycles of 2026-12-30 -> "3.13"
def test_choose_runtime_node_counts_lts_only(): ...   # -> "24", never "25"
def test_resolve_github_adds_commit_sha(): ...
def test_resolve_names_the_failing_spec(): ...
def test_constraint_format(): ...       # "ruff~=0.16.10", "vite@~8.3.8", "@biomejs/biome@~2.5.15"
def test_rewrite_package_json_pins_direct_dependencies(): ...   # keeps "file:"/"workspace:" values, key order, trailing newline
def test_rewrite_package_json_applies_overrides(): ...          # npm:typescript=6
def test_rewrite_package_json_untouched_on_error(): ...
def test_main_returns_1_and_prints_reason_on_error(): ...
```

- [x] **Step 2:** Run `python3 -m pytest plugins/new-python-project -q`. Expected: collection error, module missing. Commit `test: add failing tests for version rule`.
- [x] **Step 3:** Implement. `ThreadPoolExecutor` for requests; `gh api repos/NAME/releases?per_page=100` and `gh api repos/NAME/commits/TAG --jq .sha`; `package.json` is written only after every spec has resolved.
- [x] **Step 4:** Tests pass; also under Python 3.9 (`uv run --no-project --python 3.9 --with pytest pytest …`). A live run for the specs in the design table returns the same versions. Commit `feat: add version rule script`.

### Task 2: Rendering templates

**Files:** Create `.../scripts/render.py`; test `.../scripts/test_render.py`.

**Interfaces:**
- Consumes: `resolve(specs, now)` from Task 1.
- Produces: CLI `render.py ASSETS_DIR TARGET_DIR KEY=VALUE...`; function `render(assets: Path, target: Path, values: dict[str, str], now: datetime) -> list[Path]`; raises `RenderError`.
- Placeholder `{{name}}` takes `KEY=VALUE`; `{{python}}`, `{{node}}`, `{{pypi:…}}`, `{{npm:…}}` take the chosen version; `{{gh:…}}` takes `SHA # TAG`. `${{ … }}` of GitHub Actions is left alone. Placeholders work in paths too.

- [x] **Step 1: Failing tests:** `test_render_fills_values_in_text_and_paths`, `test_render_strips_suffix_and_dot_prefix`, `test_render_keeps_github_expressions`, `test_render_resolves_versions_from_placeholders`, `test_render_refuses_to_overwrite_and_writes_nothing`, `test_render_lists_missing_values`, `test_render_rejects_bad_package_name` (`2048`, `class`, `json`, `My-App`), `test_render_keeps_makefile_tabs_and_trailing_newline`.
- [x] **Step 2:** Run, see them fail, commit `test: add failing tests for template rendering`.
- [x] **Step 3:** Implement: collect all output in memory, check for existing files, then write.
- [x] **Step 4:** Tests pass on 3.9 and on the current Python. Commit `feat: add template rendering script`.

### Task 3: Cross-plugin checks

**Files:** Create `tests/test_bootstrap_skills.py`.

- [x] **Step 1: Write the tests** (they fail until Tasks 4 and 5 are done):
  - `test_scripts_are_identical` for `pick_versions.py` and `render.py`;
  - `test_no_removed_tools`: `copier|gtm|semgrep|cliff|renovate|toptal` in no file of either plugin, nor in their marketplace entries;
  - `test_no_author_data`: no `AABur`, no email address in `skills/`;
  - `test_templates_hold_no_version_numbers`: no `\d+\.\d+\.\d+` in assets apart from `0.1.0`;
  - `test_assets_named_in_skill_exist`: every `assets/...` path in `SKILL.md` and `references/` exists;
  - `test_branch_protection_payload`: values from Global Constraints;
  - `test_every_action_is_a_version_placeholder`: each `uses:` ends with `@{{gh:<same repo>}}`.
- [x] **Step 2:** Commit `test: add checks for bootstrap skills`.

### Task 4: new-python-project

**Files:** assets, `SKILL.md`, `evals/evals.json`, `README.md`, `plugin.json`, `LICENSE`; delete `references/conventions.md`.

- [x] **Step 1: Assets.** Fixed content:
  - `pyproject.tools.toml`: `[project.urls]`, `[dependency-groups] dev` (ruff, mypy, wemake-python-styleguide, pytest, pytest-cov, pre-commit as `~={{pypi:…}}`), `[tool.uv] exclude-newer = "14 days"`, ruff, mypy (`files = ["src", "tests"]`), pytest (`--cov=src --cov-report=term-missing --cov-report=xml --cov-fail-under=80`).
  - `dot-flake8`: `select = WPS`, `extend-exclude = .venv`.
  - `Makefile`: `install lint format wps typecheck test check`.
  - `ci.yml`: job `check`, no path filters, `setup-uv` with `version: {{pypi:uv}}`, `uv sync --locked`, `make check`, Codecov upload with flag `python`. OIDC is unavailable to pull requests from forks, so `use_oidc` is false for them and Codecov accepts those uploads without a token.
  - hooks: gitleaks by commit SHA; ruff, ruff format, flake8 and mypy as local hooks through `uv run --locked`.
  - `CLAUDE.md`: rules from the old conventions file, test directories are packages, the version rule for new dependencies with the exact commands.
- [x] **Step 2: `SKILL.md`** with the seven steps of the design. Prerequisites: `uv`, `gh auth status`, repository name is free. gitleaks is installed by the hook at the chosen version, so the binary is no longer a prerequisite. One summary with the `GitHub: github.com/<owner>/<slug>, public` line and the Codecov connection, then one question. After `uv sync`, `uv audit`; the vulnerability exception is described there.
- [x] **Step 3: Dry run without GitHub** in the scratchpad, inside a parent Git repository with its own `pyproject.toml`, with a description containing quotes, once plain and once with CLI and Docker. Expected: `make check` and `pre-commit run --all-files` pass; every direct dependency equals the output of `pick_versions.py`; a commit with a fake key is rejected.
- [x] **Step 4:** Evals, README (public repository, protection depends on it, Codecov connection), `plugin.json` description, MIT `LICENSE`.
- [x] **Step 5:** Commit in logical parts: assets, skill, docs.

### Task 5: new-js-project

**Files:** assets, `SKILL.md`, `references/standalone-repo.md`, evals, README, `plugin.json`, `LICENSE`, copies of both scripts; delete `references/conventions.md`.

- [x] **Step 1: Dry run by hand** in the scratchpad next to the backend from Task 4, to fix the exact order: `npm create vite@<version>`, delete the generated files that templates replace, render `assets/app`, `pick_versions.py --package-json package.json npm:typescript=6 npm:@types/node=24`, install, `shadcn init` and `add button`, rewrite versions again, install, format, lint, test, build.
- [x] **Step 2: Assets** from the working result: `vite.config.ts` with v8 coverage at 80% (excluding `src/components/ui`, `src/client`, `src/main.tsx`), Biome schema from `node_modules`, workflow with one job `frontend` and Codecov flag `frontend`, Biome hook fragment.
- [x] **Step 3: `SKILL.md`** and `references/standalone-repo.md`; the required check `frontend` is added to the protection of `main` when the pull request is opened.
- [x] **Step 4: Verify** what 2026-12-01 left open: Playwright e2e, `openapi-ts` against a live FastAPI server, the standalone branch up to the GitHub step. Expected: `npm run lint && npm test && npm run build` and `npm run test:e2e` pass.
- [x] **Step 5:** Evals, README, `plugin.json`, `LICENSE`. Tests of Task 3 pass. Commit in logical parts.

### Task 6: Marketplace and wrap-up

- [x] **Step 1:** Update `marketplace.json` descriptions and the root `README.md` rows; sync the design doc with what was learned.
- [x] **Step 2:** Run all three test files, `claude plugin validate` for the marketplace and both plugins, `gitleaks dir`. Expected: all pass. Commit.
- [ ] **Step 3:** Whole-branch review (see superpowers:requesting-code-review), fix findings.
- [x] **Step 4:** Delete `docs/handoff-2026-12-01-project-bootstrap.md` (agreed with the user). Still needed from it after the merge: install both plugins from the marketplace, delete the local copies in `~/.claude/skills/`, check that `~/.claude/CLAUDE.md` names the skills correctly, then start a real project in an empty directory and see that both skills run in the right order.

### Task 7: Live run (only with the user's permission)

- [x] **Step 1:** Ask for permission to create a temporary public repository, and for Codecov to be connected to the account.
- [x] **Step 2:** Run both skills for real. Expected: CI is green, the Codecov report has both flags, a direct push to `main` by the owner is rejected, a pull request with green checks can be merged.
- [ ] **Step 3:** Ask before deleting the repository.
