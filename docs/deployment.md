# Deploying AARVI

This page covers running AARVI on a server: the Docker image, Render, storage, models and health checks. Before exposing it beyond `localhost`, also work through the [production hardening checklist](threat-model.md#6-production-hardening-checklist).

> **Production readiness is not met on the current Render service.** It runs on Render's free plan, which has no persistent disk. Every deploy or restart starts from an empty `data/` directory: enrolled people, photos, history and the erasure ledger are lost. The owner chose this knowingly ([#188](https://github.com/vachan18/aarvi-vision/issues/188), [#211](https://github.com/vachan18/aarvi-vision/issues/211)). Until a disk is attached, treat the live site as a demo, and use the [backup routine for ephemeral hosts](disaster-recovery.md#ephemeral-hosts-render-free-plan) if its data matters.

## What runs

One image, built from the [`Dockerfile`](../Dockerfile), runs everywhere:

| Part | Detail |
|---|---|
| Frontend | The React app is built in a Node stage and served by Flask at `/app/`. `/` redirects there. |
| Server | Gunicorn with [`gunicorn.conf.py`](../gunicorn.conf.py): 1 worker, `GUNICORN_THREADS` threads (4), 120 s request timeout. One worker on purpose: rate limits, login lockouts and the recognition gallery live in process memory, and SQLite has one writer. |
| User | A non-root `appuser`. The code is owned by root and read-only; only `/app/data` is writable. |
| Models | The three ONNX models are committed in `models/`. The build runs `scripts/download_models.py --verify-only`, which fails the build if any file does not match its pinned SHA-256. |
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
| `GUNICORN_THREADS` | `4` | Worker threads. Keep `SSE_MAX_SUBSCRIBERS` below it. |
| `GUNICORN_GRACEFUL_TIMEOUT` | `25` | Seconds to finish in-flight requests after `SIGTERM`. Keep it below the platform's stop grace (Docker 10 s by default: use `docker stop -t 30`; Render 30 s). Open live-event streams are cut and browsers reconnect. |
| `TRUSTED_PROXY_COUNT` | `0` | Proxies in front of the app. Render behind Cloudflare: `2`. See the README, [Client IP behind a proxy](../README.md#client-ip-behind-a-proxy). |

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

## Health endpoints

| Endpoint | Auth | Answers |
|---|---|---|
| `GET /api/health` | none | Liveness: the process is up. Name and version. |
| `GET /api/health/ready` | none | `200 {"status": "ready"}` when the database opens, `DATA_DIR` is writable and the face models load; otherwise `503 {"status": "not_ready"}`. It never says which check failed: read the logs. |

## Model integrity

`app/model_integrity.py` holds the pinned OpenCV Zoo commit and the SHA-256 of each model.

- **Build:** `scripts/download_models.py --verify-only` (Docker) fails on a mismatch; `--strict` (CI) also fails when a download fails.
- **Start:** in production, a model whose hash does not match stops the app with an error naming the file. A missing model is logged, and readiness stays `503` until it is fixed.

## Migrations

Schema migrations run on start. When migrations are pending on an existing database, the app first copies it to `DATA_DIR/pre-migration-v<version>-<time>.db` with SQLite's online backup, and keeps the last 2 copies. These copies hold the same data as the database (names in plaintext, biometrics encrypted), so they live in the same protected directory and are removed with the volume.

To roll back a failed upgrade: stop the app, deploy the previous image, and replace `app.db` with the newest snapshot.

## Verify a deployment

1. `curl -s https://<host>/api/health/ready` returns `{"status":"ready"}`.
2. `curl -s -o /dev/null -w '%{http_code}' https://<host>/api/persons` returns `401`: the API key and admin rules are active.
3. Sign in as the carer, enrol a test person, restart the service, and check the person is still there and recognised. On the free Render plan this step fails by design: see the warning at the top.
4. `flask --app run keys status` (in a shell on the host) exits 0.
