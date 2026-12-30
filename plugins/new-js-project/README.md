# new-js-project

![version](https://img.shields.io/badge/version-0.1.0-blue)
![stack](https://img.shields.io/badge/stack-Vite%20%7C%20React%20%7C%20TypeScript-646CFF)

A Claude Code skill that scaffolds a web frontend for a Python (FastAPI) backend.
It is the companion of [new-python-project](../new-python-project/): the backend is
bootstrapped first, then this skill adds the web UI.

The stack mirrors the frontend of
[fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template),
without its database, Docker, and auth layers.

## What it does

1. **Prerequisites** — checks `node`, `npm`, `gh`
2. **Placement** — `frontend/` inside the backend repo (default) or a standalone repo
3. **Scaffold** — `create-vite` with the `react-ts` template, non-interactive
4. **Configure** — Tailwind v4 plugin, `@/` path alias, Vitest + jsdom, Biome (oxlint removed), `/api` proxy to `:8000`
5. **UI kit** — shadcn/ui (Radix) initialized non-interactively
6. **API client** — `@hey-api/openapi-ts` generates a typed client from `http://localhost:8000/openapi.json`
7. **Smoke test** — one Vitest + Testing Library test
8. **Verify** — `format`, `lint`, `test`, `build` must all pass
9. **Docs and Git** — frontend section appended to `CLAUDE.md`, feature branch + PR

## Stack

| Tool | Purpose |
|------|---------|
| [Vite](https://vite.dev) | Dev server and bundler |
| [React](https://react.dev) + [TypeScript](https://www.typescriptlang.org) | UI |
| [Tailwind CSS v4](https://tailwindcss.com) | Styling |
| [shadcn/ui](https://ui.shadcn.com) | Component primitives (Radix) |
| [Biome](https://biomejs.dev) | Linter + formatter |
| [Vitest](https://vitest.dev) + [Testing Library](https://testing-library.com) | Unit tests |
| [Playwright](https://playwright.dev) | End-to-end tests |
| [@hey-api/openapi-ts](https://heyapi.dev) | Typed API client from OpenAPI |

## Known constraints

- **TypeScript is pinned to `~6.0`.** `create-vite` installs TypeScript 7, whose native
  compiler has no JS API; `@hey-api/openapi-ts` 0.99 needs that API and crashes.
  Lift the pin once openapi-ts supports TypeScript 7.
- All commands were verified on 2026-12-01 (Vite 8, Biome 2.6, Vitest 5, shadcn 4.23).

## Install

```
/plugin install new-js-project@cc-garden
```

## Usage

Runs automatically when a new project needs a web UI and the architecture is agreed.
You can also ask directly: **"add a frontend"**, **"scaffold the web UI"**,
**"new js project"**.

Typical flow for a new project:

1. Discuss architecture with Claude.
2. `new-python-project` bootstraps the backend.
3. `new-js-project` adds `frontend/`.
