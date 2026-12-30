# cc-garden

Personal Claude Code plugin marketplace.

## Add as marketplace

```
/plugin marketplace add cc-garden github:AABur/cc-garden
```

## Available plugins

| Plugin | Description |
|--------|-------------|
| [new-python-project](plugins/new-python-project/) | Bootstrap a production-ready Python project end-to-end |
| [new-js-project](plugins/new-js-project/) | Scaffold a React + TypeScript frontend for a Python backend, with a typed API client from OpenAPI |
| [bazaraki-post-ad](plugins/bazaraki-post-ad/) | Automate posting classified ads on Bazaraki.com (Cyprus) |
| [retro](plugins/retro/) | Reconstruct decision history of the current project from local Claude Code sessions |
| [python-patterns](plugins/python-patterns/) | Apply Gang-of-Four and Python-specific design patterns — greenfield suggestions, refactoring, and code review |
| [lucky-break](plugins/lucky-break/) | Weekly luck-break ritual — analyze your last 7 days of conversations and suggest one pattern-breaking action |
| [burn-rate](plugins/burn-rate/) | Audit Claude Code token spend — deduplicated transcript analysis, causal event diagnostics, workload classification, and opportunity ranking with 2026 pricing |

## Install a plugin

```
/plugin install <plugin-name>@cc-garden
```

## Structure

```
cc-garden/
└── plugins/
    └── <plugin-name>/
        ├── .claude-plugin/
        │   └── plugin.json    # metadata
        ├── skills/            # skill definitions
        └── README.md
```
