# Deploying AARVI

This page covers running AARVI on a server: the Docker image, Render, storage, models and health checks. Before exposing it beyond `localhost`, also work through the [production hardening checklist](threat-model.md#6-production-hardening-checklist).

> **Production readiness is not met on the current Render service.** It runs on Render's free plan, which has no persistent disk. Every deploy or restart starts from an empty `data/` directory: enrolled people, photos, history and the erasure ledger are lost. The owner chose this knowingly ([#188](https://github.com/vachan18/aarvi-vision/issues/188), [#211](https://github.com/vachan18/aarvi-vision/issues/211)). Setting up the [outside copy](#outside-copy-supabase) keeps people across restarts. Until that or a disk is in place, treat the live site as a demo, and use the [backup routine for ephemeral hosts](disaster-recovery.md#ephemeral-hosts-render-free-plan) if its data matters.

## What runs

One image, built from the [`Dockerfile`](../Dockerfile), runs everywhere:

| Part | Detail |
|---|---|
| Frontend | The React app is built in a Node stage and served by Flask at `/app/`. `/` redirects there. |
| Server | Gunicorn with [`gunicorn.conf.py`](../gunicorn.conf.py): 1 worker, `GUNICORN_THREADS` threads (4), 120 s request timeout. One worker on purpose: rate limits, login lockouts and the recognition gallery live in process memory, and SQLite has one writer. |
| User | A non-root `appuser`. The code is owned by root and read-only; only `/app/data` is writable. |
| Models | The four ONNX models are committed in `models/`. The build runs `scripts/download_models.py --verify-only`, which fails the build if any file does not match its pinned SHA-256. |
| Start | Exec form (`CMD ["gunicorn", ...]`), so Gunicorn is PID 1 and receives `SIGTERM` directly. |

## Required settings

`APP_ENV=production` is set in the image. Production **refuses to start** unless all of these are set, and its error names each missing or weak one without printing values:

| Variable | Requirement |
|---|---|
| `SECRET_KEY` | 32+ characters |
| `ENCRYPTION_KEY` | 32+ characters. Escrow it: see [disaster-recovery.md](disaster-recovery.md#1-escrow-the-key) |
| `ADMIN_PASSCODE` | A Werkzeug hash (`flask --app run hash-passcode`) |
| `API_KEY` | 32+ characters. Without it every `/api` endpoint, including live recognition, is open ([#211](https://github.com/vachan18/aarvi-vision/issues/211)) |
| `FLASK_DEBUG` | `0` |

Generate random values with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

Optional deployment settings:

| Variable | Default | Meaning |
|---|---|---|
| `PERSISTENT_STORAGE` | `true` | Set `false` on hosts without a persistent disk. Production then logs a warning on every start that data is lost on restart. It does not stop the app. |
| `SNAPSHOT_DATABASE_URL` | unset | PostgreSQL address for an encrypted copy of everything. See [Outside copy](#outside-copy-supabase). |
| `SNAPSHOT_DATABASE_CA_CERT` | unset | PEM certificate of the database provider's own CA. Supabase needs it. |
| `GUNICORN_THREADS` | `4` | Worker threads. Keep `SSE_MAX_SUBSCRIBERS` below it. |
| `GUNICORN_GRACEFUL_TIMEOUT` | `25` | Seconds to finish in-flight requests after `SIGTERM`. Keep it below the platform's stop grace (Docker 10 s by default: use `docker stop -t 30`; Render 30 s). Open live-event streams are cut and browsers reconnect. |
| `TRUSTED_PROXY_COUNT` | `0` | Proxies in front of the app. Render behind Cloudflare: `2`. See [Client IP behind a proxy](#client-ip-behind-a-proxy). |

## Docker

```bash
docker build -t aarvi .
# prod.env holds SECRET_KEY, ENCRYPTION_KEY, ADMIN_PASSCODE and API_KEY
docker run -d -p 5000:5000 --env-file prod.env \
  -v aarvi-data:/app/data --name aarvi aarvi
docker stop -t 30 aarvi   # lets Gunicorn finish requests and stop the scheduler
```

Mount a named volume at `/app/data` (a host directory also works if the container's `appuser` can write to it). It holds the database, photos, the erasure ledger and pre-migration snapshots. Without a volume, removing the container removes the data.

The image has a `HEALTHCHECK` that calls `/api/health/ready` every 30 s; `docker ps` shows `healthy` once the app is ready.

## Render

[`render.yaml`](../render.yaml) describes the live service: `runtime: docker`, the free plan, the readiness probe and `PERSISTENT_STORAGE=false`. Secrets come from the env group `aarvi-production`, which must hold `SECRET_KEY`, `ENCRYPTION_KEY`, `ADMIN_PASSCODE` and `API_KEY`.

- **Add a new required secret before deploying the code that needs it.** A deploy that fails its startup checks never goes live, and Render keeps the previous one running, but a restart of that previous instance would then fail as well.
- **Health check path:** `/api/health/ready`. Render only routes traffic to a new deploy once it answers 200.
- **To make it production-ready:** move to a paid plan, add a disk mounted at `/app/data`, and remove `PERSISTENT_STORAGE=false`. Then run the restart check under [Verify a deployment](#verify-a-deployment).

## Outside copy (Supabase)

For a host without a persistent disk. AARVI keeps using its local database, and copies every change to an outside PostgreSQL database before it answers. An empty server restores that copy when it starts.

**Set up**

1. Create a free Supabase project. In **Connect**, copy the **Session pooler** address (port 5432) and put your database password in it. The direct address may need IPv6, which Render does not offer.
2. In **Database settings > SSL configuration**, download the certificate.
3. In Render, set `SNAPSHOT_DATABASE_URL` to the address and `SNAPSHOT_DATABASE_CA_CERT` to the certificate's full text. Treat the address as a password.
4. Keep `ENCRYPTION_KEY` unchanged and saved somewhere else. Without it the copy cannot be opened.
5. Deploy, then follow [Verify a deployment](#verify-a-deployment).

**How it behaves**

- Photos, names, face data and history are encrypted before they leave the server. The provider sees sizes, times and a signed list of random file names. The tables are in the schema `aarvi_private`, which Supabase's public API does not serve.
- Only new photos are sent. People changes are saved before the page says they are done. History is saved every 10 minutes and at shutdown, so a crash can lose up to 10 minutes of it.
- If a save fails, the page says the change is not yet backed up, and AARVI retries every minute.
- If the copy cannot be read at startup, AARVI refuses to start: an empty server would replace the copy. Supabase pauses free projects after about a week without use; resume the project in its dashboard, then restart AARVI.
- While a new version is being deployed, changes made on the old server are not saved, and the page says so.
- Use one database per server. A server that already has its own people refuses to take over another server's copy.
- The register pages and the consent record change to say that a copy is kept. People who agreed to the older text are not copied until they are registered again.
- Erasing a person removes them from the copy. The provider's own backups, if your plan has them, keep older versions for their retention time.

## Health endpoints

| Endpoint | Auth | Answers |
|---|---|---|
| `GET /api/health` | none | Liveness: the process is up. Name and version. |
| `GET /api/health/ready` | none | `200 {"status": "ready"}` when the database opens, `DATA_DIR` is writable and the face detection, recognition and PAD models load; otherwise `503 {"status": "not_ready"}`. It never says which check failed: read the logs. |

## Model integrity

`app/model_integrity.py` holds the immutable upstream revision and SHA-256 of each model. MiniFASNet is pinned to the upstream v1.0.0 release asset.

- **Build:** `scripts/download_models.py --verify-only` (Docker) fails on a mismatch; `--strict` (CI) also fails when a download fails.
- **Start:** in production, a model whose hash does not match stops the app with an error naming the file. A missing model is logged, and readiness stays `503` until it is fixed.

## Migrations

Schema migrations run on start. When migrations are pending on an existing database, the app first copies it to `DATA_DIR/pre-migration-v<version>-<time>.db` with SQLite's online backup, and keeps the last 2 copies. These copies hold the same data as the database (names in plaintext, biometrics encrypted), so they live in the same protected directory and are removed with the volume.

To roll back a failed upgrade: stop the app, deploy the previous image, and replace `app.db` with the newest snapshot.

## Verify a deployment

1. `curl -s https://<host>/api/health/ready` returns `{"status":"ready"}`.
2. `curl -s -o /dev/null -w '%{http_code}' https://<host>/api/persons` returns `401`: the API key and admin rules are active.
3. Sign in as the carer, enrol a test person, restart the service, and check the person is still there and recognised. On the free Render plan this needs the [outside copy](#outside-copy-supabase).
4. `flask --app run keys status` (in a shell on the host) exits 0.

## Client IP behind a proxy

HTTP rate limits, the admin-login lockout and the consent-record IP hash all use one resolver, `get_client_identifier()`. It never reads `X-Forwarded-For` itself, because a client can put anything in that header. Limits key IPv6 clients by their /64 network, because one host usually controls the whole block. The WebSocket server is not covered here: it uses its own socket peer address and never reads proxy headers.

- `TRUSTED_PROXY_COUNT=0` (default, local and Docker): the header is ignored, and the client IP is the socket address.
- `TRUSTED_PROXY_COUNT=N`: Werkzeug's `ProxyFix` takes the N-th address from the **right** of `X-Forwarded-For`, which is the one your outermost trusted proxy appended. Anything a client puts on the left is ignored. `X-Forwarded-Proto` is trusted for the same N hops; `X-Forwarded-Host` never is.

Set it to the exact number of proxies. Neither direction is safe:

- **Too high:** clients can choose their own IP again.
- **Too low:** every client shares the proxy's address. One attacker can then trigger the login lockout for everyone, the admin included.

`render.yaml` sets `2`. On Render, requests pass through Cloudflare, which appends the client IP, and then Render's proxy, which appends the Cloudflare edge IP. The header arrives as `client, cloudflare-edge`. This is based on community reports, not official Render documentation, so confirm it after deploying. Request logs show a pseudonym instead of the IP by default, so set `LOG_CLIENT_IP=raw` for the check. Send one request from a known IP, check the `remote_addr` in the request log, then set `LOG_CLIENT_IP` back to `hashed`:

- your IP: the count is correct
- a Cloudflare address (for example `104.x` or `172.64–71.x`): the count is too low
- a value you put in your own `X-Forwarded-For`: the count is too high

## Custom domain

AARVI is served at [vachaisoftware.indevs.in](https://vachaisoftware.indevs.in). To point a domain at Render, add a `CNAME` record to `<your-service>.onrender.com`, then add the domain under **Settings → Custom Domains** in Render.
