# ADR 0002: React + TypeScript frontend, served by Flask from the same origin

- **Status:** Accepted
- **Date:** 2026-11-22
- **Issues:** epic #138 (O. React + TypeScript Frontend Migration), first phase #140 (O1)

## Context

The interface is Flask/Jinja templates plus about 30 hand-wired vanilla-JS files with no build step. `recognition.js` alone is about 1,300 lines; every page re-implements fetch, error handling and focus management; and markup is tested by string matching. Changing the assistive UI safely has become slow.

The backend is not the problem: the Flask API is already JSON throughout, with one error envelope (`{"status": "error", "error": {"code", "message"}}`), and the OpenCV YuNet / SFace / FER pipeline, the AES-GCM photo encryption and the SSE design (ADR 0001) all work. Constraints:

- The camera pipeline and the privacy design must not change.
- AARVI is local-first: one process, one Docker image, usable without internet.
- Security already depends on same-origin behaviour: the session cookie (`aarvi_session`, `SameSite=Lax`; named `admin_session` before #80), the CSRF origin check (#146) and a per-request nonce CSP with no `unsafe-inline`.

## Decision

**Build a React + TypeScript app in `frontend/` with Vite, and let Flask serve the production build at `/app/*` from the same origin.** Migrate one area at a time (strangler pattern): during the migration the classic pages keep working, and a page moves to React only when its replacement is verified (phases O2–O4), after which O5 switches the page routes and removes the templates.

How it is served (`app/routes/frontend.py`):

- `/app` and deep links such as `/app/history` return `index.html` with the request's CSP nonce written into `<meta name="csp-nonce">`; missing files under `/app/assets/` are a `404`, never HTML.
- Content-hashed files under `/app/assets/` are cached for a year (`immutable`); `index.html` is `no-store`.
- The CSP gained the nonce in `style-src` as well as `script-src`, because Radix's scroll lock injects a `<style>` element (it reads the nonce through `get-nonce`). Inline `style=""` attributes remain blocked. Zod runs in `jitless` mode so it never probes `new Function`.
- In development, `npm run dev` serves the app on port 5173 and proxies `/api` and `/static` to Flask.

Shared state with the classic pages: the React app reads and writes the same `localStorage` keys (`theme-preference`, `ai_person_*`) and the same `data-*` attributes, so preferences carry across both interfaces. Since the Signature redesign (#189, S1 #190) the React app has its own design tokens, contrast-tested by `tests/test_frontend_signature_tokens.py`; the classic pages keep the `aarvi.css` palette until O5 removes them. Day is the React default; a saved theme choice still applies to both interfaces.

## Stack and why

| Need | Choice | Why |
|---|---|---|
| Build | Vite 8 | Fast builds, code splitting, a dev proxy for Flask |
| UI | React 19 + TypeScript 6 (strict, `noUncheckedIndexedAccess`) | Typed components; TypeScript 6.0, not 7, because typescript-eslint supports `<6.1` |
| Routing | React Router 8 (data router, lazy routes) | Pages load on demand |
| Server state | TanStack Query 5 + native `fetch` | Caching, retries and invalidation; `fetch` is enough, so no axios |
| Validation | Zod 4 at the API boundary | Components only see data of the declared shape |
| Forms | React Hook Form + Zod resolver | Accessible validation without re-renders; loaded on demand |
| Styling | Tailwind CSS 4 mapped to AARVI tokens | One token source; utilities like `bg-surface`, `text-text-2` |
| Primitives | Radix (Dialog, Tooltip, VisuallyHidden), shadcn-style local components | Focus traps, Escape, scroll lock and ARIA done correctly; components live in the repo |
| Motion | Motion for React | Toast enter and exit; honours the OS setting and AARVI's own "Reduce motion". Content is never faded in, so it is readable at once |
| Icons, fonts | Phosphor; Lexend and Atkinson Hyperlegible Next (self-hosted via Fontsource) | Signature design (#189): a legible type pair for low vision; no font CDN, works offline |
| Tests | Vitest, Testing Library, jest-axe; Playwright + axe-core | Unit and behaviour tests, plus real-browser tests against Flask |
| Quality | ESLint 9 (typescript-eslint strict, jsx-a11y strict, react-hooks), Prettier | ESLint 9, not 10, because eslint-plugin-jsx-a11y supports up to 9 |

**Not adopted:** axios (fetch suffices), Redux/Zustand (Context + TanStack Query cover the state), GSAP/Three.js (no feature needs them), a second component library, a WebSocket library (SSE stays, ADR 0001), and browser-side face recognition (the OpenCV pipeline stays on the server; see #96 for the separate on-device spike).

## Consequences

- **Positive:** typed API contracts, one fetch client with a single admin-prompt and retry policy, accessible primitives, behavioural tests that run in CI, and a deploy that cannot serve stale hashed assets.
- **Build step:** the Docker image builds the app in a Node stage; the runtime image contains only `frontend/dist`. Local runs of `python run.py` show a clear `503` at `/app` until `npm run build` has run; the classic pages are unaffected.
- **Two interfaces during the migration:** shared preference keys keep them consistent; since #190 they look different on purpose (the classic pages are retired in O5, not restyled).
- **Bundle:** about 230 KB gzipped on first load (React, Router, Motion, Zod, TanStack Query), split into cacheable framework chunks; pages and the sign-in form load on demand.
