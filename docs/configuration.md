# Configuration

Every setting has a safe default. Set them as environment variables or in a `.env` file (copy `.env.example`). The README lists the few you need for a local demo; this page lists all of them.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` on a loopback `HOST`, otherwise `production` | `production` refuses to start without the secrets listed in [Production mode](deployment.md#required-settings). Any value other than `development` or `production` stops the app. |
| `SECRET_KEY` | random per start (development only) | Flask session signing. Required in production, at least 32 characters. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address for `python run.py`. A non-loopback `HOST` (such as `0.0.0.0`) turns on production mode unless `APP_ENV` is set. |
| `FLASK_DEBUG` | `0` | `1` enables the debugger and auto-reload (development only). |
| `DATA_DIR`, `DATABASE_PATH`, `UPLOAD_DIR` | `data/`, `data/app.db`, `data/faces` | Where data is stored. |
| `MODELS_DIR` (+ `YUNET_MODEL_PATH`, `SFACE_MODEL_PATH`, `FER_MODEL_PATH`, `PAD_MODEL_PATH`) | `models/` | Detection, recognition, expression, and face anti-spoof model locations. |
| `RECOGNITION_COSINE_THRESHOLD` | `0.51` | Minimum similarity to name someone, calibrated for a 50-person gallery in [docs/testing-and-evaluation.md](testing-and-evaluation.md) §4. |
| `RECOGNITION_ADAPTIVE_THRESHOLD` | `1` | While the threshold is left at `0.51`, adjust it to the gallery size (0.44 at 10 people, 0.51 at 50, 0.57 at 200). Set `0`, or another threshold, to pin it. |
| `RECOGNITION_UNCERTAIN_LOWER` | `0.40` | Lower edge of the "uncertain" band. |
| `RECOGNITION_MIN_MARGIN` | `0.05` | How far the best person must beat the runner-up; closer is "uncertain" (look-alikes). |
| `RECOGNITION_MIN_FACE_PX` | `48` | Faces smaller than this (shorter side, px) are never named; they are reported as uncertain. `0` turns the check off. |
| `RECOGNITION_MIN_SHARPNESS` | `0` (off) | Minimum sharpness (Laplacian variance) of the face crop; blurrier faces are reported as uncertain. |
| `RECOGNITION_CONFIRM_FRAMES` / `RECOGNITION_CONFIRM_WINDOW` | `2` / `3` | Live mode confirms a name when it fills this many of the last frames of one face. |
| `RECOGNITION_TRACK_TTL_SECONDS` / `RECOGNITION_TRACK_COSINE` | `5` / `0.35` | How long an unseen face's track lives, and how alike two frames' faces must be to share a track. |
| `YUNET_SCORE_THRESHOLD` / `YUNET_NMS_THRESHOLD` | `0.6` / `0.3` | Face detector sensitivity. |
| `FER_CONFIDENCE_THRESHOLD` / `FER_MIN_FACE_SIZE` | `0.45` / `24` | Expression confidence and minimum face size (px). |
| `RECOGNITION_LOG_ENABLED` / `RECOGNITION_LOG_DEBOUNCE_SECONDS` | `1` / `60` | History logging and repeat suppression. |
| `HISTORY_THUMBNAILS` | `known_only` | Which history events keep an encrypted face thumbnail: `all`, `known_only` (unknown people's faces are not kept) or `off`. Any other value stops startup. |
| `MAX_IMAGE_SIZE_BYTES` | 10 MB | Upload size limit. |
| `BACKUP_MAX_UNCOMPRESSED_BYTES` / `BACKUP_MAX_ENTRIES` | 512 MB / `20000` | A backup import is refused if the ZIP would expand past these limits. |
| `API_KEY` | unset (open) | Requires `X-API-Key` or `Authorization: Bearer` on the API when set. Browsers sign in once with the admin passcode, or with the key when no passcode is set, and then use the session cookie (#236). Never accepted in the URL. |
| `ADMIN_PASSCODE` | unset | Passcode-protects admin actions (login via `/api/auth/login`). Required in production, as a Werkzeug password hash (`flask --app run hash-passcode`). |
| `ADMIN_SESSION_TTL_SECONDS` | `86400` | How long admin rights last after a passcode sign-in (minimum 60). See [Sessions](admin-access-policy.md#sessions). |
| `API_SESSION_TTL_SECONDS` | `2592000` | How long a browser can use the app after a passcode or API-key sign-in, 30 days by default (minimum 60). |
| `SESSION_COOKIE_SECURE` | on in production | Marks the session cookie `Secure`. Set `0` only for production served over plain HTTP. |
| `ADMIN_TOKEN_HEADER_ENABLED` | `0` | Lets scripts request a signed `X-Admin-Token` at login (`"issue_token": true`). Off: use the cookie jar. |
| `ENCRYPTION_KEY` | unset (key file in `data/`) | Photo encryption key (AES-256-GCM). If unset in development, one is generated in `data/.encryption_key`. Required in production, at least 32 characters. |
| `DATA_RETENTION_DAYS` | `0` (keep forever) | When above 0: new non-guest profiles expire after N days, and recognition history older than N days is deleted on every retention purge. Guests default to 30 days. |
| `RETENTION_SCHEDULER_ENABLED`, `RETENTION_PURGE_INTERVAL_SECONDS`, `RETENTION_SCHEDULER_INITIAL_DELAY_SECONDS` | `1`, `3600`, `30` | Automatic retention purge: every interval (minimum 60 s), expired profiles and old history are deleted. Only one process per database runs it. An admin can also run it with `POST /api/retention/purge` (`?dry_run=true` to preview). |
| `ALLOWED_ORIGINS` / `CORS_MAX_AGE` | empty / `86400` | CORS policy. Empty means same-origin only. List exact origins to allow them with credentials, or `*` for public access without credentials. Invalid values stop the app at startup. Browser writes (`POST`/`PUT`/`PATCH`/`DELETE`) from any other origin are rejected as cross-site requests; only exact origins listed here may make them ([admin access policy](admin-access-policy.md#cross-site-request-protection)). |
| `RATELIMIT_ENABLED`, `RATELIMIT_RECOGNIZE_PER_SEC`, `RATELIMIT_PEOPLE_PER_MIN` | `1`, `10`, `30` | Rate limits, counted per client IP. |
| `TRUSTED_PROXY_COUNT` | `0` | Reverse proxies in front of the app. `0` ignores `X-Forwarded-For`. See [Client IP behind a proxy](deployment.md#client-ip-behind-a-proxy). |
| `LOGIN_LOCKOUT_ENABLED`, `LOGIN_LOCKOUT_THRESHOLD`, `LOGIN_LOCKOUT_BASE_SECONDS`, `LOGIN_LOCKOUT_MAX_SECONDS` | `1`, `5`, `30`, `900` | After 5 failed admin logins in a row, that IP is locked out for 30 s, doubling per further failure, up to 15 min. |
| `LOGIN_GLOBAL_FAILURE_LIMIT`, `LOGIN_GLOBAL_WINDOW_SECONDS` | `100`, `600` | 100 failed logins from all IPs within 10 min pause every login (30 s, doubling on repeats). |
| `LOG_LEVEL` | `INFO` | Minimum log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). An unknown name falls back to `INFO`. |
| `LOG_FORMAT` | `json` | Each log record is written once, to stdout. `json` writes one JSON object per line; `text` writes one readable line, for local development. Both include the request's correlation id and redact face data. Any other value stops the app. |
| `LOG_CLIENT_IP` | `hashed` | Client address in JSON request logs: `hashed` (a pseudonym keyed with `SECRET_KEY`), `raw` (the IP, only while checking `TRUSTED_PROXY_COUNT`) or `off`. Any other value stops the app. |
| `HSTS_MAX_AGE` | `31536000` | `Strict-Transport-Security` max-age on HTTPS responses. `0` disables it. |
| `FRAME_QUEUE_MAX_SIZE` | `16` | Frames that may wait for a recognition worker (minimum 1). When the queue is full, `/api/recognize` and `/api/liveness/verify` answer `503` with `Retry-After` and `reason: recognition_busy`. |
| `SSE_MAX_SUBSCRIBERS` | `2` | Max open live-event streams; keep it below Gunicorn `--threads`. `0` disables the cap. |
| `SSE_STREAM_MAX_SECONDS` / `SSE_HEARTBEAT_SECONDS` / `SSE_RETRY_MS` | `300` / `15` / `5000` | Stream lifetime, keep-alive interval, browser reconnect delay. |
| `WS_ENABLED` / `WS_PORT` | `1` / `5001` | WebSocket settings. The WebSocket server is not started; recognition uses `POST /api/recognize`. |

## CLI commands

| Command | What it does |
|---|---|
| `python run.py` | Start AARVI for local use (`HOST`/`PORT` from the environment). |
| `flask --app run photos reencrypt` | Re-encrypt photos that use an older format or key with the current key. Safe to repeat. Pass an old secret with `LEGACY_ENCRYPTION_SECRET`. |
| `flask --app run photos rotate-key` | File-based key only: generate a new photo key and re-encrypt every photo. Stop the app first and back up the new key. |
| `flask --app run rotate-encryption-key` | Alias of `photos rotate-key`. |
| `python scripts/download_models.py` | Check the ONNX models and re-download any that are missing. |
| `python scripts/sse_load_test.py --base-url <url> --sse-clients 10` | Load-test live-event streams against a running deployment. |
| `python scripts/check_doc_references.py` | Check that links in the contributor and agent rules point to real files. |

Key handling is explained in [docs/photo-encryption.md](photo-encryption.md).
