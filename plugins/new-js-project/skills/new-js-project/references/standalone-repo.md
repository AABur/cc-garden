# Frontend in a repository of its own

Read this when the user chose a separate repository in Step 2. Everything not mentioned here is done
as in `SKILL.md`, with `<dir>` = `.`.

## Before Step 3

Prerequisites: `pre-commit --version` as well (`uv tool install pre-commit` or
`pipx install pre-commit`).

Defaults: `<slug>` is `<backend slug>-web`, `<owner>` is the signed-in account
(`gh api user --jq .login`), license MIT. `gh repo view <owner>/<slug>` must fail. Show one summary
and create nothing before the answer:

```
Project:  <slug>
          <description>
License:  MIT
GitHub:   github.com/<owner>/<slug>, public
Codecov:  has to be connected to <owner> once: https://github.com/apps/codecov

Is everything right, and is Codecov connected?
```

This skill creates public repositories only, because GitHub protects `main` for free only in those.

## Instead of the first command of Step 3

`create-vite` needs an empty directory. Pass `./<slug>` as `<dir>` to it, then:

```bash
cd <slug>
git init -b main
```

The name in `package.json` is `<slug>`, without `-frontend`.

## Instead of Step 6

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/repo" . dir=.
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/standalone" . \
  slug=<slug> owner=<owner> 'description=<description>'
python3 "${CLAUDE_SKILL_DIR}/scripts/render.py" "${CLAUDE_SKILL_DIR}/assets/fragments" .fragments dir=.
cat .fragments/claude-md-section.md >> CLAUDE.md
rm -r .fragments
gh api licenses/mit --jq .body > LICENSE   # then fill in the year and `git config user.name`
npm pkg set license=MIT
printf '\n.env\n.env.*\n!.env.example\n' >> .gitignore
pre-commit install
git add -A
pre-commit run --all-files
```

## Instead of Step 7

```bash
git commit -m "feat: initial frontend setup"
gh repo create <owner>/<slug> --public --source=. --remote=origin --push --description '<description>'
sed 's/"check"/"frontend"/' "${CLAUDE_SKILL_DIR}/assets/github/branch-protection.json" |
  gh api -X PUT 'repos/{owner}/{repo}/branches/main/protection' --input -
gh api -X PUT 'repos/{owner}/{repo}/vulnerability-alerts'
gh api -X PUT 'repos/{owner}/{repo}/automated-security-fixes'
gh run watch --exit-status "$(gh run list --workflow frontend.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

Read the settings back and report them:

```bash
gh api 'repos/{owner}/{repo}/branches/main/protection' --jq '{checks: .required_status_checks.contexts,
  admins: .enforce_admins.enabled, force_push: .allow_force_pushes.enabled}'
```

`main` is now protected for the owner too: every change goes through a pull request with a green
`frontend` job. If only the Codecov step failed, have the user check the connection, then run
`gh run rerun --failed`.
