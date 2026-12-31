# cc-garden — Project Configuration

cc-garden is the development repository for Claude Code plugins and skills that are
published through the marketplace. The global `~/.claude/CLAUDE.md` rules apply; the
rules below are specific to this repo.

## Development vs Installation

- Keep development and installation strictly separate. Develop and publish plugins/skills
  in this repository, and install them onto a machine only through the proper marketplace
  mechanism — never mix the two.
- Never wire this dev repo into the live `~/.claude` install via symlinks or manual copies.
  The repository can move or change, so a manual link is a footgun, not a setup step.

## Repository layout

This repo IS the marketplace source (the dev repo referenced by the global
Scope Discipline rule). Edit plugins/skills here, never in `~/.claude/`.

- `.claude-plugin/marketplace.json` — marketplace manifest; every plugin must be
  registered here to be installable.
- `plugins/<name>/` — one directory per plugin, each containing:
  - `.claude-plugin/plugin.json` — plugin manifest (name, description, version)
  - `skills/<skill>/SKILL.md` — the skill(s) the plugin ships
  - `README.md` — user-facing plugin docs
- `README.md` (repo root) — the human-facing index of all plugins and their
  install commands. Keep its plugin table in sync when adding/removing a plugin.
- `tests/` — checks shared by the two project bootstrap plugins. Other tests sit next to
  the scripts they cover. Run the bootstrap ones from the repo root:
  `python3 -m pytest tests plugins/new-python-project`
- `docs/` — supporting design notes.

`new-python-project` and `new-js-project` each ship their own copy of
`scripts/pick_versions.py`, `scripts/render.py` and
`assets/github/branch-protection.json`, because a plugin is installed on its own.
Change both copies together; the tests fail when they differ.

## Adding a plugin or skill

1. Create `plugins/<name>/.claude-plugin/plugin.json` and `plugins/<name>/skills/<skill>/SKILL.md`.
2. Register the plugin in `.claude-plugin/marketplace.json`.
3. Add a row to the root `README.md` plugin table.
4. Validate by adding the marketplace and installing the plugin (see README),
   never by symlinking into `~/.claude`.
