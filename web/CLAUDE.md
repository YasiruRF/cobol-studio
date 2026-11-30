# web/: Studio UI (Owner: Member 3)

@AGENTS.md

- **Next.js 16 has breaking changes vs your training data.** Read `node_modules/next/dist/docs/` before using any Next API (see the block above from Next.js).
- Types: import from `@/types/contracts` (generated; never edit; `make contracts` regenerates).
- Backend calls only through `src/lib/api.ts`. The dev server proxies `/api/*` → `http://127.0.0.1:8000`.
- Build against `src/lib/fixtures.ts` (contract examples) until endpoints exist. Never hardcode fake data elsewhere.
- Libraries already chosen: `@monaco-editor/react` (editor), `@xyflow/react` (graphs), Tailwind 4. Ask before adding UI libraries.
- Fields with defaults are optional in generated TS types. Use `?.` / `??`.
- AI output must show the **fact / interpretation** label and **unverified** badge, and link citations to editor lines / trace steps.
- Before pushing: `npm run typecheck && npm run lint && npm run build` (or `make check` from root).
