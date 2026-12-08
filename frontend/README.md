# AARVI frontend (React + TypeScript)

The new AARVI interface, built page by page under epic #138. Flask serves the production build at **`/app/`** from the same origin as the API; the classic pages at `/` keep working until each page moves here. Decision record: [ADR 0002](../docs/adr/0002-react-frontend.md).

## Develop

Requires Node `^20.19` or `>=22.12` (CI and Docker use 26, the Active LTS).

```bash
# Terminal 1: the Flask app (API + classic pages), from the repository root
python run.py                      # http://127.0.0.1:5000

# Terminal 2: the React app with hot reload
cd frontend
npm ci
npm run dev                        # http://127.0.0.1:5173/app/  (proxies /api and /static to Flask)
```

Set `AARVI_BACKEND_URL` (see `.env.example`) if Flask runs elsewhere. To try the production build through Flask instead: `npm run build`, then open `http://127.0.0.1:5000/app/`.

## Scripts

| Command                           | What it does                                                                         |
| --------------------------------- | ------------------------------------------------------------------------------------ |
| `npm run typecheck`               | TypeScript, strict mode                                                              |
| `npm run lint`                    | ESLint (typescript-eslint strict, jsx-a11y strict, react-hooks), no warnings allowed |
| `npm run format` / `format:check` | Prettier (with Tailwind class sorting)                                               |
| `npm test`                        | Vitest unit and component tests, including axe checks                                |
| `npm run build`                   | Type check, then production build to `dist/`                                         |
| `npm run e2e`                     | Playwright against the real Flask app serving `dist/` (build first)                  |

End-to-end tests start Flask themselves with a throwaway `DATA_DIR` and a test admin passcode, so they never touch real people or photos. Locally, `PW_CHANNEL=chrome` uses your installed Chrome, and `AARVI_PYTHON` points at the Python with AARVI's requirements (for example `../.venv/Scripts/python.exe` on Windows).

## Structure

```text
src/
  app/            providers (query client, preferences, auth, toasts), router, AppShell layout
  components/     ui/ (Button, Badge, Panel, Dialog, form fields, ErrorSummary, ConfirmDialog), layout/, auth/
  features/       one folder per area (live-vision, people); pages that have not moved yet link to the classic page
  hooks/          shared hooks (useMediaQuery, useCamera, useDebouncedValue)
  lib/            preferences (shared with the classic pages), CSP nonce, cn()
  services/api/   typed fetch client, Zod schemas, endpoint functions (people.ts for People)
  services/events/ live server events: one /api/events stream per browser, shared by tabs (ADR 0001)
  services/voice/ spoken feedback: TTS engine interface (Web Speech today), priority queue, settings
  services/audio/ recognition chimes (Web Audio, panned by face position)
  styles/         Tailwind entry and tokens.css (Signature design tokens, #189)
e2e/              Playwright specs
```

## Rules for new code

- **Real data only.** Read from the existing Flask API; no fabricated responses or placeholder statistics. Add a Zod schema for every response you use.
- **Same storage keys** as the classic pages for any preference that both interfaces share (`src/lib/preferences.ts`).
- **Accessible by default.** Use the Radix-based primitives for dialogs and tooltips; give icon-only buttons a label (`IconButton` requires one); one `<h1>` per page (`PageHeader`); test with axe.
- **CSP.** No inline scripts or `style=""` attributes in markup. Libraries that inject `<style>` must use the nonce (`readCspNonce()`). Images may be `'self'` or `data:` only, so preview local photos with a data URL (`features/people/shared/dataUrl.ts`), not `URL.createObjectURL`.
- **Forms.** Use `TextField` / `CheckboxField` (label, hint and error wired to the input) and an `ErrorSummary` that links each problem to its field. Validate with React Hook Form and a Zod schema that matches the server's rules.
- **Tokens.** The React app has its own Signature tokens in `src/styles/tokens.css` (Day, Night, High contrast, Calm); the classic pages keep `app/static/css/aarvi.css` until O5. Keep text colours opaque hex: `tests/test_frontend_signature_tokens.py` checks every text/background pair for WCAG AA, the 14 px text floor and the 48 px control floor.
- **Icons and fonts.** Phosphor (`@phosphor-icons/react`, use the `…Icon` names; bold by default via `IconContext`), Lexend for headings (`font-heading`) and Atkinson Hyperlegible Next for text, all self-hosted.
- **Signature colours.** `src/lib/signatures.ts` stores each person's colour in this browser only (`aarvi_signatures`); `PersonAvatar` with a `personId` wears the ring.
