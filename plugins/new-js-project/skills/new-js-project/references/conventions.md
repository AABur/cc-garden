# Frontend section for the project CLAUDE.md

Append this to the project `CLAUDE.md`. Replace `<FRONTEND_DIR>` with `frontend`
(or `.` for a standalone repo).

```markdown
## Frontend (<FRONTEND_DIR>/)

Stack: Vite + React + TypeScript, Tailwind CSS v4, shadcn/ui, Biome, Vitest, Playwright.

### Rules
- TypeScript only; no `any` without a comment explaining why.
- Components: function components; one component per file in `src/components/`.
- UI primitives come from shadcn (`npx shadcn@latest add <name> -y`); do not edit
  `src/components/ui/` by hand beyond theming.
- API calls go through the generated client in `src/client/` only. Never hand-write
  fetch calls to the backend; never edit `src/client/` — run `npm run generate-client`.
- Tests: `*.test.tsx` next to the component; Testing Library queries by role/label,
  not by class or test id where avoidable.
- Lint/format: Biome only (no ESLint, no Prettier).

### Commands
```bash
npm run dev              # dev server on :5173, /api proxied to :8000
npm run generate-client  # regenerate API client (backend must be running)
npm run format           # biome check --write
npm run lint             # biome check
npm test                 # vitest
npm run test:e2e         # playwright
npm run build            # tsc -b && vite build
```

### Verification
Before committing: `npm run lint && npm test && npm run build` — show the output.
```
