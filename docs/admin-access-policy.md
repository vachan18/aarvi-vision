# Admin access policy

Applies when `ADMIN_PASSCODE` is set. Leave it unset for open local use, where every endpoint behaves as before and nothing is prompted. The server logs an open-mode warning at startup.

In production `ADMIN_PASSCODE` is **required** and must be a Werkzeug password hash; otherwise the app refuses to start ([H4] #78). Production means `APP_ENV=production`, which is the default when `HOST` is not loopback. Make a hash with:

```bash
flask --app run hash-passcode
```

It asks for the passcode twice without echoing it and prints only the hash. When the value is a hash, only the matching passcode logs in; the hash string itself is never accepted. A plaintext value is still accepted in development, but it is hashed in memory at startup (with a warning), so every check goes through the same hash comparison ([H6] #80).

## Rule

Under `/api/*`:

1. **Every route that changes state** requires an admin session. That means any route accepting a method other than `GET`, `HEAD` or `OPTIONS`.
2. **Every bulk export** requires an admin session, even though it is a `GET`.
3. **Every read that returns names, face photos, consent records or recognition history** requires an admin session ([I6] #211). The API key alone opens the API (live recognition, aggregate counts, health), not biometric data. Reads that only return counts (`/api/history/stats`, `/api/analytics/metrics`) stay open to API-key holders.
4. The only exceptions are the endpoints that must work without a session:

| Endpoint | Why it is exempt |
|---|---|
| `POST /api/auth/login` | Used to obtain a session |
| `POST /api/auth/logout` | Ends a session |
| `POST /api/auth/key` | API-key sign-in for browsers (see [Sessions](#sessions)) |
| `POST /api/auth/key/logout` | Ends API-key sessions |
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
| Biometric reads ([I6] #211) | `GET /api/persons`, `GET /api/persons/<id>`, `GET /api/persons/<id>/image`, `GET /api/persons/<id>/images`, `GET /api/persons/<id>/images/<id>`, `GET /api/persons/<id>/consent`, `GET /api/history`, `GET /api/history/<id>`, `GET /api/history/<id>/thumbnail`, `GET /api/analytics/presence` |
| Analytics | `GET /api/analytics/presence/export` |
| Unknown faces | `GET /api/suggestions/unknown` (it returns face crops of people who have not consented, [N1] #116), `POST /api/suggestions/unknown/<id>/enroll` (also requires `consent: true`, [H12] #162), `.../dismiss`, `POST /api/suggestions/unknown/clear` |
| Maintenance | `POST /api/diagnostics/recompute`, `/reindex-embeddings`, `/clear-cache`, `POST /api/retention/purge`, `GET/POST /api/benchmark` |

### Rate limits

These limits are counted per client, and only after the admin check passes, so rejected `403` calls don't use up the admin's quota:

- Backup export and import: 5 per minute
- History and presence CSV exports: 10 per minute
- Benchmark: 3 per minute

Going over a limit returns `429` with a `Retry-After` header.

### Login brute-force protection ([H5] #79)

`POST /api/auth/login` has three layers. Each one returns `429` with `Retry-After`. `POST /api/auth/key` (API-key sign-in) has the same three layers with its own per-IP count:

1. **Rate limit:** 10 attempts per minute per client IP, counting every attempt.
2. **Per-IP lockout:** after `LOGIN_LOCKOUT_THRESHOLD` (5) failed logins in a row, that IP is locked out for `LOGIN_LOCKOUT_BASE_SECONDS` (30 s). Each further failure doubles the lockout, up to `LOGIN_LOCKOUT_MAX_SECONDS` (15 min). A successful login resets the count.
3. **Global pause:** when `LOGIN_GLOBAL_FAILURE_LIMIT` (100) failures from all IPs land within `LOGIN_GLOBAL_WINDOW_SECONDS` (10 min), every login is paused for 30 s, doubling on repeats. This slows down attacks spread across many IPs.

During a lockout the passcode is not checked at all, so even the correct passcode gets `429` until the lockout ends. An empty passcode (`400`) does not count as a failure.

Trade-off: the global pause can also lock out the real admin for a short time while an attack is running. That is the intended trade: a short delay for the admin in exchange for making online guessing impractical.

The client IP comes from `get_client_identifier()`. It reads `X-Forwarded-For` only for the proxy hops declared in `TRUSTED_PROXY_COUNT` (see the README section "Client IP behind a proxy"), so changing that header does not give an attacker a fresh bucket.

Limits are kept in memory per process. Production runs one Gunicorn worker, so this is correct. Running several workers would need shared storage.

## Signing in

- **Browser:** when an action gets a `403`, a passcode dialog opens (`app/static/js/admin_auth.js`, and the React app's `AuthProvider`). After a successful sign-in the action is retried automatically. Export links ask for the passcode before downloading. The login response contains no token: the session is only in the HttpOnly cookie.
- **Scripts:** use a cookie jar: `curl -c jar -b jar -H 'Content-Type: application/json' -d '{"passcode":"..."}' https://host/api/auth/login`, then `curl -b jar ...`. To use a header instead, set `ADMIN_TOKEN_HEADER_ENABLED=1` and log in with `{"passcode": "...", "issue_token": true}`; the response then includes a signed `token` to send as `X-Admin-Token: <token>`. The token follows the same expiry and revocation rules as the cookie. Browsers never ask for it, and it is never returned unless both the flag and `issue_token` are set.

## Sessions

Applies from [H6] #80. Both sign-ins (admin passcode and API key) set one cookie, `aarvi_session`:

- **Signed, not stored:** it is Flask's session cookie, signed with `SECRET_KEY`. It survives a restart and works across several Gunicorn workers, as long as they share `SECRET_KEY` and the database. Without `SECRET_KEY` (development only), a random key is generated per process, so sessions end on restart.
- **Flags:** `HttpOnly` and `SameSite=Lax` always; `Secure` in production. Set `SESSION_COOKIE_SECURE=0` only when production is served over plain HTTP (for example on a trusted LAN), or the browser will not send the cookie back.
- **Lifetime:** admin rights last `ADMIN_SESSION_TTL_SECONDS` (default 86400, 24 hours). App access from a passcode or API-key sign-in lasts `API_SESSION_TTL_SECONDS` (default 2592000, 30 days) (#236). Both have a minimum of 60. Each expiry is inside the signed cookie, so a copied cookie stops working on time.
- **Logout means everywhere:** `POST /api/auth/logout` from a signed-in admin ends every admin session and token, on every device (it bumps the `admin` epoch in the `auth_state` table). `POST /api/auth/key/logout` does the same for API-key sessions. A logout request without a valid session only clears the caller's own cookie, so it cannot sign anyone else out.
- **Secret changes:** changing `ADMIN_PASSCODE` (including re-hashing the same passcode) ends every admin session; changing `API_KEY` ends every API-key session. Changing `SECRET_KEY` ends all of them.
- **From the server:** `flask --app run auth revoke-sessions [--scope admin|api|all]` ends sessions while the app keeps running.
- **API key:** when `API_KEY` is set, the API accepts `X-API-Key: <key>` or `Authorization: Bearer <key>`, or a session. When `ADMIN_PASSCODE` is set, browsers sign in with the passcode instead of the key (#236). `POST /api/auth/login` then grants both admin rights (24 hours) and API access (30 days), so after the admin grant lapses the app still works and only admin actions ask for the passcode again. Without a passcode, browsers ask for the key once (`POST /api/auth/key`). Either way the cookie also authenticates the live-event stream (`/api/events`). The key is never accepted from a query string (`?api_key=`) or from a script-readable cookie, because URLs end up in access logs, browser history and `Referer` headers.

Logs never contain credentials: the log filter masks `Authorization`, `X-API-Key`, `X-Admin-Token` and `Cookie` values, `api_key=`/`token=`/`passcode=` parameters, and the configured secret values themselves (`app/logging_config.py`, `SecretRedactionFilter`).

## Cross-site request protection

Applies in **every** mode, with or without `ADMIN_PASSCODE` ([H10] #146). A `POST`, `PUT`, `PATCH` or `DELETE` to `/api/*` sent by a browser must come from AARVI's own address, or from an origin listed exactly in `ALLOWED_ORIGINS`. Otherwise it gets a `403`, before any authentication runs:

```json
{"status": "error", "error": {"code": 403, "reason": "csrf_failed", "message": "Cross-site request rejected. Use AARVI from its own address."}}
```

Why: the `SameSite=Lax` session cookie is still sent by sibling subdomains, and in open mode no credential is needed at all, so without this check any web page could make a visitor's browser change or delete data in a local AARVI. `multipart/form-data` requests (such as `POST /api/persons` and `POST /api/database/import`) are sent cross-site without a CORS preflight, so CORS alone does not stop them.

How it decides, using headers a web page cannot forge:

- `Sec-Fetch-Site: same-origin` (or `none`): allowed.
- `Sec-Fetch-Site: same-site` or `cross-site`: allowed only if `Origin` is listed in `ALLOWED_ORIGINS`.
- No `Sec-Fetch-Site` (older browsers): `Origin` must match the request's host and port, or be listed in `ALLOWED_ORIGINS`. `Origin: null` is rejected.
- Neither header (curl, scripts, server-to-server): allowed. These are not browser requests, so they cannot be forged by a web page.

Behind a TLS-terminating proxy the check compares host and port only, so an `https` page still matches when Flask sees `http`. `ALLOWED_ORIGINS="*"` never allows cross-origin writes: it means public reads without credentials. The browser passcode dialog does not open for a `csrf_failed` response, since signing in cannot fix it.

`tests/test_csrf_origin_policy.py` sends a cross-site request to every state-changing `/api` route and fails if any is accepted.

## Audit trail

Admin actions are written to the `app.audit` logger ([N1] #116), one JSON record each, with `event_type: "admin_action"` and an `audit` object:

| Field | Meaning |
|---|---|
| `action` | The endpoint (for example `api.delete_person`), or `admin_login`, `admin_logout`, `api_key_login`, `revoke_sessions`, `rotate_photo_key` |
| `outcome` | `success`, `failure` (the request ran and returned 4xx/5xx), `denied` (no admin credential) or `locked_out` |
| `status_code`, `credential`, `target` | The HTTP status; `session`, `token` or `open_mode`; the URL ids, such as `{"person_id": 7}` |
| `method`, `path` | The request line |

What gets a record: every state-changing `@admin_required` call, every refused one, every bulk download (a response with `Content-Disposition: attachment`), every sign-in attempt and sign-out, and the `auth revoke-sessions` and `photos rotate-key` commands. Refused **reads** are not recorded, because kiosks poll some admin-only reads. Records carry ids only: never names, passcodes, keys or face data. The retention purge writes its own `retention_purge` record.

Records go to stdout with the other logs, so keep them in an access-controlled log sink for as long as you need them ([hardening checklist](threat-model.md#6-production-hardening-checklist)).

## Adding a new endpoint

`tests/test_admin_route_policy.py` walks `app.url_map` and fails if any route breaks the rule. When you add a route:

- If it changes state, decorate it with `@admin_required`, placed directly under the route decorator and above any `@rate_limit`.
- If it is a bulk-export `GET`, or returns names, photos, consent records or history, decorate it with `@admin_required` **and** add its endpoint name to `ADMIN_GUARDED_GET_ENDPOINTS` in `app/auth.py`.
- If it genuinely must stay open, decorate it with `@admin_exempt` **and** add it to `ADMIN_EXEMPT_ENDPOINTS`. Both are required, so the exemption is a reviewed decision.
- Call it from the frontend with `AdminAuth.fetch(...)` rather than `fetch(...)`. For a download link, add the `data-admin-download` attribute.

## Not covered yet

Reads of people, photos, consent, history, thumbnails and presence need admin since [I6] #211. What stays on the API key alone: `POST /api/recognize` (a kiosk must recognise without a carer signed in), `GET /api/events` (live events carry person ids, never names), and aggregate counts such as `GET /api/history/stats`.
