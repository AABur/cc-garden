---
name: new-js-project
description: >-
  Use when a new project needs a web frontend and the architecture is agreed but
  no frontend code exists yet — typically right after new-python-project set up
  the backend. Also on "new js project", "add a frontend", "scaffold the web UI",
  "set up React frontend". Skip for existing frontends, small static pages
  without a build step, or questions about JS in general.
---

# New JS Frontend

Vite, React, TypeScript, Tailwind CSS v4, shadcn/ui (Radix), Biome, Vitest, Playwright, and a typed
client generated from the FastAPI schema. `create-vite` and `shadcn` generate the code, templates
in `assets/` add the configuration, and `scripts/pick_versions.py` chooses every version.

Never write a version number from memory and never use `@latest`. The rule the script applies: not
the current release line, but the last patch of the previous one, at least 14 days old. Node is the
newest LTS whose active support is over.

`${CLAUDE_SKILL_DIR}` is this skill's directory. If it was not substituted, use the directory this
file is in. Run every command non-interactively: prompts hang.

## Step 1 — Prerequisites

```bash
node --version
npm --version            # 11.10 or newer, for min-release-age
python3 --version        # 3.9+, runs the scripts of this skill
gh auth status
python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --format version node
```

If something is missing, stop and show how to install it. The last command prints the Node version
the project will declare. A newer Node on the machine is fine; an older one is not. Say which one
is installed and do not change it.

## Step 2 — Placement

1. **`frontend/` inside the backend repository.** The default when `new-python-project` just ran.
   Work on a branch: `git switch -c feat/frontend`.
2. **A repository of its own.** Read `references/standalone-repo.md` first: it changes Steps 3, 6
   and 7.

Below, `<dir>` is `frontend` and `<slug>` is the project name.

## Step 3 — Generate

```bash
npm create -y "vite@$(python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --format version npm:create-vite)" \
  <dir> -- --template react-ts --no-interactive
cd <dir>
rm .oxlintrc.json README.md vite.config.ts src/App.tsx src/App.css src/index.css src/main.tsx src/assets/*
```

These are files `create-vite` has just written; the templates replace them.

```bash
npm pkg delete devDependencies.oxlint
npm pkg set "name=<slug>-frontend" \
  'dependencies.tailwindcss=*' 'dependencies[@tailwindcss/vite]=*' \
  'devDependencies[@biomejs/biome]=*' \
  'devDependencies.vitest=*' 'devDependencies[@vitest/coverage-v8]=*' 'devDependencies.jsdom=*' \
  'devDependencies[@testing-library/react]=*' 'devDependencies[@testing-library/jest-dom]=*' \
  'devDependencies[@playwright/test]=*' 'devDependencies[@hey-api/openapi-ts]=*' \
  "engines.node=>=<node>" \
  scripts.lint="biome check ." scripts.format="biome check --write ." \
  scripts.test="vitest run --coverage" scripts.test:e2e="playwright test" \
  scripts.generate-client="openapi-ts"
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/app" . slug=<slug>
printf '\ncoverage\ntest-results\nplaywright-report\n' >> .gitignore
```

Edit the TypeScript configs as text (they contain comments):

- `tsconfig.json`: add `"compilerOptions": { "paths": { "@/*": ["./src/*"] } },` as the first key.
- `tsconfig.app.json`: add `"paths": { "@/*": ["./src/*"] },` inside `compilerOptions`.
- `tsconfig.node.json`: set `"include": ["*.config.ts", "e2e"]`.

## Step 4 — Versions and shadcn/ui

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --package-json package.json \
  npm:typescript=6 npm:@types/node=<node>
npm install
npx -y "shadcn@$(python3 "${CLAUDE_SKILL_DIR}/scripts/pick_versions.py" --format version npm:shadcn)" \
  init -t vite -b radix -p nova -y --no-monorepo < /dev/null
```

`shadcn` adds its own dependencies with open ranges, so repeat the first two commands. `init` also
creates `src/components/ui/button.tsx`, which the start page uses. `cn` is the class-name package of
the shadcn authors, not a mistake.

Exceptions to the rule, each with the condition for removing it:

| Package | Held to | Until |
|---|---|---|
| `typescript` | 6 | `@hey-api/openapi-ts` works with TypeScript 7. It needs the compiler API that 7 dropped and fails with `reading 'AnyKeyword'` |
| `@types/node` | the Node version of the project | always |

If npm reports a peer conflict, hold the package to another line (`npm:<name>=<major.minor>` in the
command above). Never use `--force` or `--legacy-peer-deps`.

### Vulnerabilities

Run `npm audit`. Never run `npm audit fix --force`: it downgrades packages.

- In a direct dependency, fixed only in the current line: take that version
  (`npm:<name>=<X.Y.Z>`).
- In a transitive dependency: add the patched version of the same major to `overrides`
  (`npm pkg set 'overrides.<name>=^<X.Y.Z>'`), then `npm install`.
- The fix is younger than 14 days: leave it, unless the vulnerable code runs in the browser or
  production. In that case add `min-release-age-exclude[]=<name>` to `.npmrc`.

Tell the user what is still open and why. Dependabot keeps watching it.

## Step 5 — Verify

```bash
npm run format && npm run lint && npm test && npm run build
npx playwright install chromium && npm run test:e2e
```

Everything must pass; show the output.

With the backend running on port 8000 and at least one route under `/api`, also run
`npm run generate-client`. Otherwise tell the user to run it after the first API route exists.

## Step 6 — Project files

From the repository root:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/repo" . dir=<dir>
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/fragments" .fragments dir=<dir>
cat .fragments/pre-commit-hook.yaml >> .pre-commit-config.yaml
cat .fragments/claude-md-section.md >> CLAUDE.md
```

Insert `.fragments/readme-section.md` into `README.md` before `## License`, then delete
`.fragments`. Check the result: `uv run pre-commit run --all-files` and `make check`.

If the backend was not created by `new-python-project`, these files may look different: show the
user what you are going to add, and where.

## Step 7 — Pull request

```bash
git add -A
git commit -m "feat: add frontend scaffold"
git push -u origin feat/frontend
gh pr create --fill
gh api -X POST 'repos/{owner}/{repo}/branches/main/protection/required_status_checks/contexts' \
  -f 'contexts[]=frontend'
for _ in $(seq 20); do [ -n "$(gh pr checks 2>/dev/null)" ] && break; sleep 3; done
gh pr checks --watch
```

Leave `{owner}` and `{repo}` as they are: `gh` fills them in. The `gh api` call makes the `frontend`
job required for merging. The loop waits until GitHub has started the jobs; without it
`gh pr checks` fails right after the pull request is created. The Codecov comment arrives a minute
later than the jobs. Merging is up to the user.

Report the link, the result of the checks, open vulnerabilities and the version exceptions.

## Common problems

| Symptom | Cause and fix |
|---|---|
| `openapi-ts`: `reading 'AnyKeyword'` | TypeScript 7 is installed. Run the `pick_versions.py` command from Step 4 |
| `shadcn init` hangs | `-p nova -y --no-monorepo < /dev/null` is missing. `-p` takes nova, vega, maia, lyra, mira, luma, sera or rhea |
| shadcn: "No import alias found" | `paths` is missing in `tsconfig.json` or `tsconfig.app.json` |
| Biome: "Tailwind-specific syntax is disabled" | `css.parser.tailwindDirectives` in `biome.json` is not `true` |
| npm: no matching version | Every matching release is younger than 14 days. Take the version from `pick_versions.py` |
| `render.py`: already exists | A generated file was not removed in Step 3. If the file is the user's, ask |
| Tests that call the network fail with CORS errors | jsdom enforces CORS. Start the test file with `// @vitest-environment node` |
