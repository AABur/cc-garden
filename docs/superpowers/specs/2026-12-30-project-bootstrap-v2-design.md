# Project bootstrap skills v2: design

Date: 2026-12-30
Plugins: `new-python-project` 0.2.0, `new-js-project` 0.1.0 (neither version is published yet)
Status: approved by the user on 2026-12-30

## Intent

Both skills set up new projects. The Python skill depends on `copier-astral`, a third-party
template with a single maintainer. It runs template code on the machine (`--trust`), it has
drifted from what the skill expects (prek instead of pre-commit, Zensical instead of MkDocs),
and the skill rewrites half of its output anyway. Neither skill has a rule for versions: both
install whatever is newest.

After this change a new project comes from official generators plus reference files kept in
the skill, and every version follows one written rule.

The skills are for the community, not only for their author. Everything must work on a free GitHub
account, and nothing in them may refer to a particular person, account or project.

## Goals

- No third-party templates and no remote code beyond official generators and package registries.
- One version rule for languages, libraries, tools, hooks and GitHub Actions.
- The same input gives the same project layout every time.
- Codecov works from the first pull request, without a token per repository.
- `main` is protected by GitHub itself, on the free plan.

## Non-goals

- Connecting Codecov to existing projects. This is stage 2, with its own spec (see the end).
- Fixing the open Dependabot alerts in existing projects.
- Managing tools installed on the machine (Homebrew `uv`, `node`, `gh`).

## Anti-goals

- A scaffold that is red on its first CI run.
- Version numbers copied into several files that then drift apart.
- Publishing something the user did not expect to be public.

## Decisions made by the user

1. Official generators plus own reference files in the skill (approach A below).
2. Never use the current release line. Use the previous stable line. A guideline, not a dogma.
3. Minimum release age of 14 days, transitive dependencies included.
4. Exception: if a vulnerability is fixed only in the current line, use the current line.
5. mypy, not ty, with its default settings (not `strict`).
6. Always included: uv, ruff, pytest with 80% coverage, mypy, hooks with gitleaks, CI, Codecov,
   Makefile, `CLAUDE.md`.
7. Asked at creation: Typer CLI, Docker.
8. Removed: gtm, git-cliff, Renovate, Semgrep, docs site, PyPI publishing.
9. Vulnerability alerts are left to Dependabot. They do not block CI.
10. Repositories are created public, and the skill says so beforehand. Making one private later
    is the user's own choice.
11. ruff with its default rules plus two additions: Google-style docstrings (`D`) and pure pytest
    (`PT`).
12. wemake-python-styleguide on top, with its default settings, as a separate lint command. Where
    it disagrees with ruff, wemake wins.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Official generators + reference files (chosen)** | Identical projects, no third-party code; we maintain the files |
| B. Instructions and documentation links only | Almost nothing to maintain; every project gets slightly different configs |
| C. Keep copier-astral, pinned to a tag | Least work; the dependency and the rewriting stay |

## Version rule

A release line is `major.minor`. For each direct dependency, hook and GitHub Action:

1. Ignore pre-releases, yanked and deprecated versions, and anything younger than 14 days.
2. Take the highest version of the current major that is not in the current line.
3. If the current major has no earlier line, take the highest version of the previous major.
4. If there is no previous major either, take the highest version that is old enough.
5. Apply the exceptions listed in the skill, each with its reason and the condition for removal.

Languages and runtimes use the newest line whose bug-fix phase is over, read from
`endoflife.date`. For Node, only LTS lines count. On 2026-12-30 this gives Python 3.13 and Node 24.

What the rule returned on 2026-12-30:

| Package | Current | Chosen |
|---|---|---|
| ruff | 0.17.8 | 0.16.10 |
| mypy | 2.5.0 | 2.4.1 |
| wemake-python-styleguide | 1.9.1 | 1.8.1 |
| pytest | 9.2.0 | 9.1.1 |
| pytest-cov | 7.1.0 | 7.0.0 |
| fastapi | 0.170.5 | 0.168.1 (0.169.1 is three days old) |
| react | 19.3.1 | 19.2.9 |
| vite | 8.4.6 | 8.3.8 |
| tailwindcss | 4.3.5 | 4.2.4 |
| vitest | 5.1.2 | 5.0.5 |
| typescript | 7.1.2 | 6.0.3 (exception: `@hey-api/openapi-ts` 0.99 crashes on 7) |
| actions/checkout | 7.0.1 | 6.1.0 (7 has no earlier line) |

How it is applied:

- `scripts/pick_versions.py` implements the rule for PyPI, npm and GitHub releases. Standard
  library only; GitHub is queried through `gh`. For Actions it also returns the commit SHA.
  Each plugin installs on its own, so each ships a copy; a test checks that the copies are identical.
- Constraints allow patches only: `~=X.Y.Z` in `pyproject.toml`, `~X.Y.Z` in `package.json`.
- Transitive dependencies are covered by the package managers: `exclude-newer = "14 days"` in
  `[tool.uv]` and `min-release-age=14` in `.npmrc`.
- Reference files hold placeholders, never version numbers.
- npm peer conflicts are solved by choosing another line, never with `--force` or
  `--legacy-peer-deps`.

## new-python-project

1. **Prerequisites:** `uv`, `gh auth status`. `copier` and `gtm` are gone, and gitleaks is
   installed by its hook at the chosen version.
2. **Project info:** name, description, license, CLI yes/no, Docker yes/no. Only ask what the
   design discussion has not settled.
3. **Generate:** `uv init --bare --package --no-workspace --author-from none` with the chosen Python.
4. **Apply reference files** from `assets/` with `scripts/render.py`, which fills placeholders,
   takes versions from the rule and never overwrites a file: tool sections for `pyproject.toml`, `.gitignore`
   (kept in the skill instead of fetched from Toptal), `.pre-commit-config.yaml`, `Makefile`,
   `ci.yml`, the flake8 configuration, a smoke test, `CLAUDE.md`, and the optional CLI and
   Dockerfile.
5. **Install:** `uv sync`, `pre-commit install`, then `make check` must pass.
6. **GitHub:** public repository, first push, protection of `main`, Dependabot alerts and security
   updates switched on.
7. **Checklist:** first CI run is green, the Codecov report arrived, start a feature branch.

Tooling details:

- ruff: no `select`, so its default rules apply; `extend-select = ["D", "PT"]` with
  `convention = "google"`. Tests are exempt from `D`.
- mypy: no options beyond the paths to check.
- wemake: `select = WPS` in the flake8 configuration, everything else default. Its documentation
  states that it is fully compatible with ruff rules and formatting. Tests are exempt from
  `WPS202`, `WPS211` and `WPS226`, as in wemake's own repository; otherwise a test module with
  eight tests would already fail (agreed on 2026-12-30).
- Commands: `make lint` (ruff), `make wps` (`flake8 .`), `make typecheck`, `make test`, and
  `make check` for all of them.
- Hooks run ruff, wemake and mypy through `uv run`, so `uv.lock` is their only source of versions.
- CI: one job named `check` on Python 3.13 with lint, format check, wemake, types and tests, then
  the Codecov upload. No path filters: a required job that is skipped would block pull requests.
- Codecov: `use_oidc: true` with `id-token: write`, and `fail_ci_if_error: true`. In `tg-stihiru`
  this flag is `false`, which hid the fact that every upload was rejected. The 80% gate stays in
  pytest; Codecov statuses are informational, so there is only one gate.

### Protecting main

The current Step 6 does not protect anything:

- The skill creates private repositories, and GitHub offers branch protection for those only on
  paid plans.
- The command passes `null` and `false` with `-f`, which sends them as strings.
- It sets `enforce_admins` to `false`. By default protection does not apply to administrators, and
  the owner of a personal repository is one.

New behaviour, sent as a JSON body right after the first push:

- changes reach `main` only through a pull request, with zero required approvals, so a single
  developer can work alone;
- the CI job `check` must pass;
- the rules apply to the owner as well (`enforce_admins: true`);
- force pushes and deletion are not allowed.

The skill then reads the settings back and reports what is active. If the repository is made
private on a free plan later, the protection stops working; the README says so.

## Account and personal data

Nothing about the account is stored in the skill or asked as a separate question.

- **Commands need no account name.** `gh repo create <slug>` uses the signed-in account, and
  `gh api` fills in `{owner}/{repo}` from the current repository.
- **Files that need it** (README badges, project URLs) take it from `gh api user`.
- **One line to confirm.** The project summary the skill shows before generating anything has the
  line `GitHub: github.com/<account>/<slug>, public`. The user can change the owner there, for
  example to an organization. Nothing is published before the user has answered that summary.
- **Author:** the name comes from `git config user.name`. The email is left out of
  `pyproject.toml`, because `uv init` would otherwise publish it.
- **Not signed in:** the skill stops at the prerequisites and shows `gh auth login`.

## new-js-project

The steps stay as they are. Changes:

- `create-vite` and `shadcn` run at the version the rule picks, not `@latest`.
- Transitive vulnerabilities are fixed with `overrides` within the same major, never with
  `npm audit fix --force`. What stays open is reported to the user.
- After generation, versions in `package.json` are rewritten by the rule before `npm install`,
  and checked again after `shadcn init`, which adds its own dependencies.
- `.npmrc` with `min-release-age=14` is written before the first install.
- Config files move from code blocks in `SKILL.md` to `assets/`.
- The project declares Node 24 in `engines`, `.node-version` and CI. The machine has Node 26; the
  skill reports the difference and does not change the installed version.
- New: a frontend CI job named `frontend`, added to the required checks (lint, tests with coverage, build) with a Codecov upload under the
  `frontend` flag, and a Biome hook. Coverage threshold is 80%, excluding `src/components/ui`,
  `src/client` and `src/main.tsx`.
- References to `full-stack-fastapi-template` are removed. It was a model, never a dependency.

## Calls made by the author, open to correction

- Coverage threshold of 80% for the frontend as well.
- A Codecov failure makes CI red instead of being hidden.
- A single Python version in CI, no matrix.
- The flake8 configuration lives in its own file, since flake8 does not read `pyproject.toml`.
- Both plugins get an MIT `LICENSE`, as `burn-rate`, `lucky-break` and `python-patterns` have.
- Both plugins ship in one pull request from `feat/new-js-project`.

## Known costs and risks

- Reference files are ours to maintain.
- Small libraries rarely patch old lines, so decision 4 will be used from time to time.
- The 14-day limit can block a fresh security fix, including one proposed by Dependabot. The way
  out is a per-package exemption: `exclude-newer-package` in uv, `min-release-age-exclude` in npm.
- Codecov must be connected to the GitHub account once, by the user, before the first run. The
  free plan covers one user and unlimited uploads from public repositories. The skill asks for
  this before the first push, because a failed upload makes CI red.
- wemake is strict by design. Its defaults (for example 5 local variables per function and 7
  members per module) will force changes in ordinary code.

## To verify during implementation

Settled on 2026-12-30:

- `uv.lock` stores the 14-day limit as a span, so `uv sync --locked` does not depend on the date.
- `npm create` and `npx` respect the release-age limit.
- The scaffold passes ruff, wemake and mypy without any ignores.
- Playwright e2e, the standalone repository up to the GitHub steps, and `openapi-ts` against a live
  FastAPI server work.

Settled on a temporary public repository, also on 2026-12-30:

- CI is green for both jobs. Codecov accepted the uploads through OIDC and shows both flags, with
  the right file paths.
- GitHub rejected a direct push to `main` by the owner. A pull request with green `check` and
  `frontend` jobs can be merged without an approval.
- The Docker image builds and runs as an unprivileged user.
- `gh run list` must be filtered by workflow, because Dependabot starts runs of its own, and
  `gh pr checks` fails until the jobs have started. Both skills account for that.

Still open: a Codecov upload from a pull request opened by Dependabot.

## Acceptance criteria

1. `grep -riE "copier|gtm|semgrep|cliff|renovate|toptal"` finds nothing in either plugin or in
   its marketplace entry.
2. `pick_versions.py` has unit tests that run without network access and cover every branch of
   the rule.
3. A dry run in a temporary directory builds a backend with a frontend. `make check` and
   `npm run lint && npm test && npm run build` pass, and every direct dependency matches the rule.
4. A run on a throwaway public repository gives green CI and a visible Codecov report, and GitHub
   rejects a direct push to `main` by the owner. It needs the user's permission, since it creates
   a repository.
5. No account name, email or project name of the author is left in `SKILL.md`, references or assets.
6. `claude plugin validate` passes; evals, both plugin READMEs, manifests and the root README match
   the new behaviour.

## Stage 2: Codecov in existing projects

Separate spec, after the reference CI has worked in stage 1. Eleven existing projects are on
GitHub: five already have CI, six need CI first. One pull request per project. Two more projects
have no GitHub remote and are out of reach. Project names are left out because this repository
is public.
