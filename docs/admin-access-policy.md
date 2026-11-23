# Admin access policy

Applies when `ADMIN_PASSCODE` is set. Leave it unset for open local use, where every endpoint behaves as before and nothing is prompted. The server logs an open-mode warning at startup.

In production `ADMIN_PASSCODE` is **required** and must be a Werkzeug password hash; otherwise the app refuses to start ([H4] #78). Production means `APP_ENV=production`, which is the default when `HOST` is not loopback. Make a hash with:

```bash
python -c "import getpass; from werkzeug.security import generate_password_hash as h; print(h(getpass.getpass()))"
```

When the value is a hash, only the matching passcode logs in; the hash string itself is never accepted. A plaintext value is still accepted in development.

## Rule

Under `/api/*`:

1. **Every route that changes state** requires an admin session. That means any route accepting a method other than `GET`, `HEAD` or `OPTIONS`.
2. **Every bulk export** requires an admin session, even though it is a `GET`.
3. The only exceptions are the endpoints that must work without a session:

| Endpoint | Why it is exempt |
|---|---|
| `POST /api/auth/login` | Used to obtain a session |
| `POST /api/auth/logout` | Ends a session |
| `POST /api/recognize` | Live camera recognition must keep working for the person using it |

Without a session, a protected endpoint returns `403`:

```json
{"status": "error", "error": {"code": 403, "message": "Admin authorization required for this action. Please log in with the admin passcode."}}
```

## Protected endpoints

| Area | Endpoints |
|---|---|
| People | `POST /api/persons`, `PUT/DELETE /api/persons/<id>`, `POST /api/persons/<id>/image(s)`, `DELETE /api/persons/<id>/images/<id>`, `POST /api/persons/batch` (also `/api/people/batch`) |
| Backup | `GET /api/database/export`, `POST /api/database/import` |
| History | `DELETE /api/history`, `DELETE /api/history/<id>`, `GET /api/history/export` |
| Analytics | `GET /api/analytics/presence/export` |
| Unknown faces | `POST /api/suggestions/unknown/<id>/enroll`, `.../dismiss`, `POST /api/suggestions/unknown/clear` |
| Maintenance | `POST /api/diagnostics/recompute`, `/reindex-embeddings`, `/clear-cache`, `POST /api/retention/purge`, `GET/POST /api/benchmark` |

### Rate limits

These limits are counted per client, and only after the admin check passes, so rejected `403` calls don't use up the admin's quota:

- Backup export and import: 5 per minute
- History and presence CSV exports: 10 per minute
- Benchmark: 3 per minute

Going over a limit returns `429` with a `Retry-After` header.

### Login brute-force protection ([H5] #79)

`POST /api/auth/login` has three layers. Each one returns `429` with `Retry-After`:

1. **Rate limit:** 10 attempts per minute per client IP, counting every attempt.
2. **Per-IP lockout:** after `LOGIN_LOCKOUT_THRESHOLD` (5) failed logins in a row, that IP is locked out for `LOGIN_LOCKOUT_BASE_SECONDS` (30 s). Each further failure doubles the lockout, up to `LOGIN_LOCKOUT_MAX_SECONDS` (15 min). A successful login resets the count.
3. **Global pause:** when `LOGIN_GLOBAL_FAILURE_LIMIT` (100) failures from all IPs land within `LOGIN_GLOBAL_WINDOW_SECONDS` (10 min), every login is paused for 30 s, doubling on repeats. This slows down attacks spread across many IPs.

During a lockout the passcode is not checked at all, so even the correct passcode gets `429` until the lockout ends. An empty passcode (`400`) does not count as a failure.

Trade-off: the global pause can also lock out the real admin for a short time while an attack is running. That is the intended trade: a short delay for the admin in exchange for making online guessing impractical.

The client IP comes from `get_client_identifier()`. It reads `X-Forwarded-For` only for the proxy hops declared in `TRUSTED_PROXY_COUNT` (see the README section "Client IP behind a proxy"), so changing that header does not give an attacker a fresh bucket.

Limits are kept in memory per process. Production runs one Gunicorn worker, so this is correct. Running several workers would need shared storage.

## Signing in

- **Browser:** when an action gets a `403`, a passcode dialog opens (`app/static/js/admin_auth.js`). After a successful sign-in the action is retried automatically. Export links ask for the passcode before downloading. The session cookie (`admin_session`, HttpOnly) lasts 24 hours, or until `POST /api/auth/logout`.
- **Scripts:** `POST /api/auth/login` with `{"passcode": "..."}`. Then send the returned `token` as `X-Admin-Token: <token>`, or reuse the cookie.

## Cross-site request protection

Applies in **every** mode, with or without `ADMIN_PASSCODE` ([H10] #146). A `POST`, `PUT`, `PATCH` or `DELETE` to `/api/*` sent by a browser must come from AARVI's own address, or from an origin listed exactly in `ALLOWED_ORIGINS`. Otherwise it gets a `403`, before any authentication runs:

```json
{"status": "error", "error": {"code": 403, "reason": "csrf_failed", "message": "Cross-site request rejected. Use AARVI from its own address."}}
```

Why: the `SameSite=Lax` admin cookie is still sent by sibling subdomains, and in open mode no credential is needed at all, so without this check any web page could make a visitor's browser change or delete data in a local AARVI. `multipart/form-data` requests (such as `POST /api/persons` and `POST /api/database/import`) are sent cross-site without a CORS preflight, so CORS alone does not stop them.

How it decides, using headers a web page cannot forge:

- `Sec-Fetch-Site: same-origin` (or `none`): allowed.
- `Sec-Fetch-Site: same-site` or `cross-site`: allowed only if `Origin` is listed in `ALLOWED_ORIGINS`.
- No `Sec-Fetch-Site` (older browsers): `Origin` must match the request's host and port, or be listed in `ALLOWED_ORIGINS`. `Origin: null` is rejected.
- Neither header (curl, scripts, server-to-server): allowed. These are not browser requests, so they cannot be forged by a web page.

Behind a TLS-terminating proxy the check compares host and port only, so an `https` page still matches when Flask sees `http`. `ALLOWED_ORIGINS="*"` never allows cross-origin writes: it means public reads without credentials. The browser passcode dialog does not open for a `csrf_failed` response, since signing in cannot fix it.

`tests/test_csrf_origin_policy.py` sends a cross-site request to every state-changing `/api` route and fails if any is accepted.

## Adding a new endpoint

`tests/test_admin_route_policy.py` walks `app.url_map` and fails if any route breaks the rule. When you add a route:

- If it changes state, decorate it with `@admin_required`, placed directly under the route decorator and above any `@rate_limit`.
- If it is a bulk-export `GET`, decorate it with `@admin_required` **and** add its endpoint name to `ADMIN_GUARDED_GET_ENDPOINTS` in `app/auth.py`.
- If it genuinely must stay open, decorate it with `@admin_exempt` **and** add it to `ADMIN_EXEMPT_ENDPOINTS`. Both are required, so the exemption is a reviewed decision.
- Call it from the frontend with `AdminAuth.fetch(...)` rather than `fetch(...)`. For a download link, add the `data-admin-download` attribute.

## Not covered yet

Single-record reads stay open: `GET /api/persons/<id>/image(s)`, `GET /api/history`, `GET /api/history/<id>/thumbnail`, `GET /api/analytics/presence` and `GET /api/events`. Whether reads also need protection is tracked under epic #74.
