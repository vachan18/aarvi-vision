# Threat model: biometric data in AARVI

| | |
|---|---|
| Method | STRIDE per trust boundary |
| Reviewed against | `main` at `3f9c401` plus the current liveness-gate changes |
| Last reviewed | 2026-11-24 |
| Owner | Maintainer (`vachan18`) |

Update this document in the same pull request whenever you change a data flow, a store of personal data, an authentication rule or a security control. Each threat row says how it is handled today. "Open" rows link the issue that will fix them. To report a vulnerability, see [SECURITY.md](../SECURITY.md).

## 1. System and data flows

AARVI is a single Flask process (Gunicorn, 1 worker, 4 threads). The browser sends camera frames to it, and it detects, recognises and announces faces. All face processing happens on the server you run. No frame, embedding or name is sent to a third party, unless the optional [outside copy](deployment.md#outside-copy-supabase) is on: then an encrypted copy is kept with a database provider that does not get the key.

```mermaid
flowchart LR
  subgraph B["Browser (untrusted)"]
    CAM["Camera frames"]
    UI["Classic UI / React /app"]
  end
  subgraph EDGE["Edge (operator-controlled)"]
    PX["TLS proxy<br/>(Cloudflare + Render)"]
  end
  subgraph S["AARVI server (trusted)"]
    API["Flask /api/*<br/>auth, CSRF, rate limits"]
    PAGES["Server-rendered pages"]
    LIVE["Liveness challenge verifier<br/>MiniFASNet PAD + motion checks"]
    REC["Recognition pipeline<br/>(ONNX models)"]
    UNK["Unknown-face clusters<br/>(memory, 15 min)"]
    SSE["Live events (SSE)"]
    SCHED["Retention scheduler"]
    LOG["Structured logs + audit"]
  end
  subgraph D["Server disk"]
    DB[("SQLite data/app.db<br/>people, embeddings, consent,<br/>history, auth_state")]
    FACES[("data/faces/<br/>AES-256-GCM photos")]
    KEY[("ENCRYPTION_KEY or<br/>data/.encryption_key")]
  end
  MODELS["Pinned model releases<br/>(build time)"]
  FONTS["Google Fonts<br/>(classic UI only)"]
  SINK["Host log sink"]
  BK["Backup ZIP<br/>(admin download)"]

  CAM -- "1: challenge and recognition frames" --> PX
  UI -- "1: API calls, session cookie" --> PX
  PX -- "2: X-Forwarded-For/Proto" --> API
  PX --> PAGES
  API --> LIVE --> REC --> UNK
  REC --> DB
  API --> DB
  API --> FACES
  KEY -.-> FACES
  API --> SSE --> PX
  SCHED --> DB
  SCHED --> FACES
  API --> LOG -- "3" --> SINK
  API -- "4" --> BK
  MODELS -- "5: pinned SHA-256" --> LIVE
  MODELS -- "5: pinned SHA-256" --> REC
  UI -. "6" .-> FONTS
```

Trust boundaries:

1. **Browser to edge.** Everything from the browser is untrusted: frames, form fields, uploaded photos, ZIP archives and headers.
2. **Edge to app.** The proxy terminates TLS and appends to `X-Forwarded-For`. The app trusts exactly `TRUSTED_PROXY_COUNT` hops ([Client IP behind a proxy](deployment.md#client-ip-behind-a-proxy)).
3. **App to host log sink.** Logs leave the app's control. They must not hold face data, names, secrets or raw IPs.
4. **App to backup file.** Once downloaded, a backup is outside the app's control until it is imported again.
5. **Build to model suppliers.** Model weights decide liveness and identity outcomes. OpenCV Zoo weights and the MiniFASNet v1.0.0 release asset are pinned by immutable source and SHA-256. No model is downloaded at runtime.
6. **Browser to Google Fonts.** The classic UI loads its font from Google, which sees the viewer's IP. The React app self-hosts its fonts.

## 2. Assets

| Asset | Where it lives | Protection today | Sensitivity |
|---|---|---|---|
| Face photos | `data/faces/<uuid>.<ext>` | AES-256-GCM at rest ([photo-encryption.md](photo-encryption.md)); EXIF/GPS and other metadata stripped on upload; served only via the API with `no-store` | Biometric, special category |
| Face embeddings (SFace, 128 floats) | `face_embeddings` table | AES-256-GCM, bound to their row; plaintext rows from older versions encrypted and the file compacted on start (#145); tagged with the model version | Biometric template |
| History thumbnails | `recognition_logs.thumbnail_enc` | AES-256-GCM (#81); `HISTORY_THUMBNAILS=known_only` keeps none for unknown people | Biometric |
| Unknown-face crops | Process memory, 15 minutes | Never written to disk; admin-only API (#116) | Biometric of people who never consented |
| Liveness challenge state | Process memory, max 512 streams; challenge expires in 40 s, to leave time for a slow upload, proof in 8 s unless a passing frame renews it (at most 60 s) | One-use challenge, bound to a 128-bit random stream id (a shorter id is also bound to the client address); stores only transient face embeddings and proof metadata | Biometric template, short-lived |
| Liveness challenge frames | Request memory / bounded frame queue | Not persisted or logged; size, dimensions, and frame count are bounded | Biometric |
| Consent records | `persons.consent_*`, `client_ip_hash` | Policy text hash, version, timestamp, keyed IP hash | Legal evidence |
| Names and recognition history | `persons`, `recognition_logs` | API key (optional) and admin for exports; ids only in events and audit logs | Personal data |
| Session cookie and `SECRET_KEY` | Browser cookie / environment | Signed, HttpOnly, SameSite=Lax, Secure in production; revocable epochs | Grants access |
| `ENCRYPTION_KEY` | Environment or `data/.encryption_key` (0600) | Required in production; never in backups or the image; `keys status` and `keys verify-backup-copy` check it (#206) | Unlocks every photo, thumbnail, embedding and backup; signs backups |
| `SNAPSHOT_DATABASE_URL` | Environment | Never logged or shown in errors | Lets its holder delete or replace the encrypted copy |
| `API_KEY`, `ADMIN_PASSCODE` hash | Environment | Constant-time compare; Werkzeug hash only in production; redacted from logs | Grants access |
| Backup ZIPs | Admin's download folder | Database and photos encrypted as one payload bound to an HMAC-signed manifest that holds no personal data (#205) | Contains all of the above except the key |
| Outside copy (optional, `SNAPSHOT_DATABASE_URL`) | Schema `aarvi_private` in an outside PostgreSQL | Photos as stored (AES-256-GCM); database sealed under a subkey of the photo key; HMAC-signed manifest; TLS with certificate and host name checks; only the newest server may write | Contains all of the above except the key. The provider can delete it or return an older version, which is not detected |
| Erasure ledger | `erasure_ledger` table | One fingerprint per erased person (hash of id and timestamps), no name (#207) | Low: proves an erasure, identifies no one |
| Logs | stdout, then the host's sink | Face data, vectors and credentials redacted; client IP pseudonymised (`LOG_CLIENT_IP=hashed`) | Operational, low after redaction |
| ONNX model weights | `models/` | Pinned upstream revisions and SHA-256; MiniFASNet V2 SE from `facenox/face-antispoof-onnx` v1.0.0 | Integrity of liveness and every match |

## 3. Actors

| Actor | Can do |
|---|---|
| Anonymous network user | Reach every route. If `API_KEY` is unset, use the recognition and read API. |
| API-key holder (a kiosk or a family member's phone) | Recognise faces, read people, history and live events. |
| Admin | Everything: enrol, delete, export, import, restore and purge. |
| Host operator or anyone with disk access | Read the database, the key file (if no env key), the logs and the environment. |
| Malicious contributor or supply chain | Change code, dependencies or model weights before they reach the server. |

## 4. STRIDE threats

Status values: **Mitigated**; **Partial** (some exposure remains, described in the row); **Open #N** (tracked by that issue); **Accepted risk** (rationale in [section 5](#5-accepted-risks)).

| ID | Threat | Asset or boundary | Mitigation | Status |
|---|---|---|---|---|
| S1 | An attacker forges or replays an admin session | Session cookie | Flask-signed cookie with expiry, scope epoch and a fingerprint of the passcode; logout bumps the epoch everywhere; HttpOnly, SameSite=Lax, Secure in production (#80) | Mitigated |
| S2 | Guessing the admin passcode or API key | Admin, API key | 10 attempts/min per IP, exponential per-IP lockout and a global pause (#79); Werkzeug hash required in production (#78) | Mitigated |
| S3 | Rate limits and lockout are per process and reset on restart | Admin | Run one worker (README "Single process") | Accepted risk |
| S4 | Spoofing the client IP with `X-Forwarded-For` to dodge limits or frame others | Boundary 2 | Header ignored unless `TRUSTED_PROXY_COUNT` > 0, then only the declared hops are trusted (#79) | Mitigated |
| S5 | Presenting a printed photo or screen to be recognised as someone | Recognition | Identity requires a short-lived server proof: randomized one-use head-turn/smile challenge, 8–24-frame PAD sequence, face continuity, and PAD recheck on each recognition frame. Up to 20% of challenge frames may be skipped as unusable; frames with several faces are skipped, never resolved to one of them. A passing frame renews the proof for at most 60 s, a deliberate trade of a longer window for fewer repeated challenges; any failed frame ends it. Missing proof and failed liveness return no identity or history. Regression coverage: `tests/test_liveness_api.py`, `tests/test_liveness_service.py`. The optional client blink count is not trusted. | Partial: PAD thresholds and motion heuristics have not been evaluated on representative AARVI data; a matching prerecorded response may pass. AARVI announces names but does not open doors or grant access. |
| T1 | Cross-site request makes an admin's browser change data | `/api/*` writes | Origin / `Sec-Fetch-Site` check on unsafe methods (#146); SameSite=Lax cookie | Mitigated |
| T2 | An edited backup adds people, swaps photos or rolls back session revocations | Boundary 4 | Manifest HMAC keyed from the photo key, SHA-256 of every file, unsigned backups refused unless `allow_unsigned=true` and always in production; restore keeps the newer `auth_state` epoch (#116, #211) | Mitigated |
| T3 | Path traversal from a ZIP (backup or batch) writes outside `data/faces` | Server disk | Zip-slip checks on every member; batch paths normalised (`_is_safe_zip_path`) | Mitigated |
| T4 | A tampered model file matches the wrong person or classifies a spoof as live | Boundary 5 | `app/model_integrity.py` pins each model's immutable source and SHA-256; a mismatch fails the Docker build and stops a production start (#116, #211) | Mitigated |
| T8 | A prerecorded sequence is replayed to satisfy a randomized challenge | Browser-to-edge frames | Server chooses a one-use action, expires challenge/proof, binds proof to client and stream, verifies action change, PAD and SFace continuity; sequence replay and spoof tests cover static/repeated frames | Partial: targeted but matching prerecorded responses remain possible; no AARVI replay acceptance rate has been measured |
| T7 | Someone with disk or database access swaps encrypted photos or thumbnails between people | Photos, thumbnails | v3 format binds each ciphertext to its file name or history row in the GCM associated data, so a moved ciphertext fails to decrypt (#211) | Mitigated |
| T5 | A malicious upload exploits the image decoder | Photos | Extension allow-list, Pillow `verify()`, JPEG/PNG/WEBP only, size and dimension limits, for single and batch uploads (#116); Dependabot and pip-audit keep Pillow and OpenCV current | Mitigated |
| T6 | A malicious dependency or workflow change | Supply chain | Dependabot, `pip-audit`, `bandit` in CI; only a human merges to `main` | Partial: `main` has no required status checks yet ([#114](https://github.com/vachan18/aarvi-vision/issues/114)) |
| R1 | An admin denies deleting, exporting or restoring data | Admin actions | `app.audit` "admin_action" record for every sign-in, sign-out, state change, refused write and bulk download, with outcome and target ids (#116); retention purge audited (#82) | Partial: audit records go to stdout, so their retention depends on the host's log sink (see checklist) |
| R2 | A person is enrolled without consent | Consent records | `POST /api/persons`, batch enrolment (#116) and enrolment from an unknown-face suggestion (#162) require consent and store policy hash, version, time and keyed IP hash | Mitigated |
| I1 | Database or backup theft reveals face templates | Embeddings | Embeddings are AES-256-GCM encrypted and bound to their row (#145); backups are encrypted as a whole (#205) | Mitigated |
| I16 | Data of a deleted person, or one who withdrew consent, survives | Photos, embeddings, history thumbnails, names | One erase path for delete, withdrawal and the retention purge removes history thumbnails too; `secure_delete` on every connection; photo files overwritten before unlinking; a restore re-erases everyone in the erasure ledger (#207), and a signed ledger export carries it to a new instance (#211). A backup file already downloaded still holds them, encrypted; SSD and copy-on-write remnants stay encrypted | Mitigated |
| I2 | Database theft reveals face thumbnails | Thumbnails | AES-256-GCM, plaintext column removed and file compacted (#81) | Mitigated |
| I3 | `/person/<id>` page shows a profile and history without the API key | Names, history | `/person/<id>` applies the `API_KEY` check and returns 401 before reading anything; the other pages are shells that load data through the protected API (#147) | Mitigated |
| I4 | An API-key holder reads face crops of people who never consented | Unknown-face crops | `GET /api/suggestions/unknown` is admin-only; the React app polls it only for admins (#116) | Mitigated |
| I5 | Names reach every live-event client and the logs | Names | `person_created` events and the retention alert carry ids only; batch logs name no one (#116) | Mitigated |
| I6 | Raw client IPs pile up in the host's logs | Logs | `LOG_CLIENT_IP=hashed` (default) logs a `SECRET_KEY`-keyed pseudonym; `raw` only while checking the proxy count (#116) | Mitigated |
| I7 | Face data, vectors or credentials leak into logs | Logs | `BiometricRedactionFilter` and `SecretRedactionFilter` on every record (#80, #90) | Mitigated |
| I8 | Photo metadata reveals where and with which phone a photo was taken | Photos | EXIF/GPS, XMP, comments and PNG text removed before storage (#116) | Mitigated |
| I9 | Version details help an attacker pick exploits | `/api/health`, `/api/diagnostics` | Python version removed from health; runtime versions only for admins (#116) | Mitigated |
| I10 | Anyone can use `/api/recognize` to look up a face when `API_KEY` is unset | Names | `API_KEY` locks the whole API; production refuses to start without it (#211) | Mitigated |
| I11 | API-key holders can read single records (photos, history, thumbnails, presence, events) without admin | Names, photos | Names, photos, consent, history, thumbnails and presence need an admin session (#211). The live-event stream (person ids, no names) and recognition results stay on the API key; see [admin-access-policy.md](admin-access-policy.md#not-covered-yet) | Accepted risk |
| I12 | Traffic is downgraded to HTTP and sniffed | Boundary 1 | TLS at the proxy; `Strict-Transport-Security` on HTTPS responses (#116); `Secure` cookie | Mitigated |
| I13 | Secrets are baked into the Docker image | `ENCRYPTION_KEY`, `.env` | `.dockerignore` excludes the key file, `.env*` and key material (#116); secrets are passed at runtime | Mitigated |
| I14 | The key file is readable by other local users on Windows | `ENCRYPTION_KEY` | `chmod 0600` works on Linux and in Docker; on Windows use `ENCRYPTION_KEY` instead of the file | Accepted risk |
| I15 | Google Fonts sees the IP of classic-UI viewers | Boundary 6 | The React app self-hosts fonts; the classic UI is being replaced (#138) | Accepted risk |
| I17 | The master key is a plain environment variable: anyone who can read the service's environment or memory has it, and rotating it needs a redeploy | `ENCRYPTION_KEY` | Held only as a host secret (Render env group), never in the image, the repository or backups (I13, #206); `flask --app run keys status` verifies it; rotation: new key in `ENCRYPTION_KEY`, old one in `ENCRYPTION_KEY_PREVIOUS`, then `flask --app run photos reencrypt` | Accepted risk |
| D1 | Flooding recognition or enrolment exhausts CPU | Recognition | Per-IP limits: `/recognize` 10/s, people 30/min; a bounded frame queue (`FRAME_QUEUE_MAX_SIZE`) drops the oldest frames | Partial: a full queue still accepts work instead of answering 503 ([#148](https://github.com/vachan18/aarvi-vision/issues/148)) |
| D6 | Flooding multi-frame liveness verification exhausts CPU | Liveness endpoints | Rate-limited routes; 8–24 frames per request; image byte/pixel caps and 640 px resize; bounded verification work and model lock | Partial: each accepted frame runs CPU inference; per-process limits do not protect multiple instances or a distributed flood |
| D2 | A backup ZIP bomb fills memory or disk | Backup import | 50 MB upload cap on the import and batch routes only, 10 MB everywhere else (#211); refused if it expands past `BACKUP_MAX_UNCOMPRESSED_BYTES` (512 MB) or has more than `BACKUP_MAX_ENTRIES` files (#116) | Mitigated |
| D3 | Live-event streams hold every server thread | SSE | `SSE_MAX_SUBSCRIBERS` (2) and a 300 s stream lifetime (#84) | Mitigated |
| D4 | Batch upload and unknown-face enrolment have no rate limit | Admin routes | Admin-only, 50 MB cap on batch archives | Accepted risk |
| D5 | A restart or deploy loses every enrolled person, photo, history row and the erasure ledger | `data/` on the live service | `PERSISTENT_STORAGE=false` logs a warning on every start; [disaster-recovery.md](disaster-recovery.md#ephemeral-hosts-render-free-plan) gives the export-and-restore routine; the optional [outside copy](deployment.md#outside-copy-supabase) restores everything on start | Accepted risk: production readiness not met until `SNAPSHOT_DATABASE_URL` is set |
| E1 | Open mode (no `ADMIN_PASSCODE`) makes every caller an admin | All writes | Production refuses to start without a hashed passcode (#78); open mode logs a warning | Mitigated |
| E2 | A new route forgets `@admin_required` | All writes | `tests/test_admin_route_policy.py` fails on any unsafe `/api` route without it (#76) | Mitigated |
| E3 | CORS lets another site act with the admin's cookie | Session | CORS off by default; `*` never with credentials (#77) | Mitigated |
| E4 | Injected script runs in AARVI's origin | Browser | Nonce-based CSP, `frame-ancestors 'none'`, `nosniff`, DENY framing | Partial: `connect-src` still allows any `ws:`/`wss:` host for the unused WebSocket pipeline ([#88](https://github.com/vachan18/aarvi-vision/issues/88)) |
| E5 | SQL injection | Database | Parameterised queries everywhere; dynamic clauses built only from fixed strings | Mitigated |

## 5. Accepted risks

Each accepted risk names who accepted it (the maintainer, as part of #116) and when to revisit it.

| ID | Why it is accepted | Revisit when |
|---|---|---|
| S3 | AARVI runs as one Gunicorn worker by design (in-memory frame queue and caches), so per-process limits are complete for the supported deployment. The global login pause also limits a restart-based reset. | More than one worker or instance is supported. |
| I11 | A kiosk needs live recognition and the event stream to announce visitors. Everything that lists names or shows faces needs an admin session (#211); what remains carries person ids or a single recognition result. | Untrusted devices get API keys, or per-user accounts are added. |
| I14 | Windows is a development platform here. Production runs in Linux containers, where the file is 0600, and production requires `ENCRYPTION_KEY` in the environment anyway. | Windows becomes a supported production host. |
| I15 | Affects only the legacy classic UI, which the React app is replacing (#138). Google sees an IP and a font request, not face data. | The classic UI stays after the React migration. |
| I17 | One instance on a free plan, with the host's secret store as the only key store. A KMS (#217) would add an outside dependency, cost and a network call at startup, and protect only against someone who can already read the service's environment, which on this host means the owner's account. Closed as won't-do on 2026-12-12. | More than one instance, a paid or self-managed host, or a requirement for key rotation without a redeploy. |
| D4 | Both routes need an admin session, and their inputs are size-capped. An admin flooding their own server is outside the threat model. | Non-admin roles can reach these routes. |
| D5 | The owner keeps the live service on Render's free plan, which has no disk (#188, #211). The live site is a demo until a disk is attached or the outside copy is set up. | Real people are enrolled on the live service. |

## 6. Production hardening checklist

Go through this before exposing AARVI beyond `localhost`, and again after any infrastructure change. Variables are described in [configuration.md](configuration.md).

**Secrets and mode**

- [ ] `APP_ENV=production` (the default when `HOST` is not loopback). The app refuses to start without the next four.
- [ ] `SECRET_KEY`: random, at least 32 characters (`python -c "import secrets; print(secrets.token_hex(32))"`).
- [ ] `ENCRYPTION_KEY`: random, at least 32 characters, set in the environment rather than relying on the key file.
- [ ] `ADMIN_PASSCODE`: a Werkzeug hash from `flask --app run hash-passcode`, never the plaintext.
- [ ] `API_KEY`: random, at least 32 characters. Without it, anyone can use face lookup (I10).
- [ ] `FLASK_DEBUG=0`.
- [ ] Secrets live only in the host's secret store or an env file outside the repository and the image.

**Transport and network**

- [ ] HTTPS only, with HTTP redirected to HTTPS at the proxy. Browsers also block the camera on plain HTTP.
- [ ] `TRUSTED_PROXY_COUNT` equals the real number of proxies. Verify it with `LOG_CLIENT_IP=raw` as described in [Client IP behind a proxy](deployment.md#client-ip-behind-a-proxy), then set `LOG_CLIENT_IP` back to `hashed`.
- [ ] `HSTS_MAX_AGE` left at its default (one year) once HTTPS works on the domain.
- [ ] `ALLOWED_ORIGINS` empty unless another site must call the API.

**Data and backups**

- [ ] `DATA_DIR` on a persistent disk or volume (Render needs a paid plan and a disk), and `PERSISTENT_STORAGE` not set to `false`. Restart once and check an enrolled person is still there ([deployment.md](deployment.md#verify-a-deployment)).
- [ ] **Back up `ENCRYPTION_KEY` separately from the data backups**, for example in a password manager. Without it, every photo, thumbnail and embedding is unreadable and no backup can be restored ([photo-encryption.md](photo-encryption.md)).
- [ ] Regular backups (**Export backup** on Manage people, or **Download backup** on Diagnostics), stored off the host. They are encrypted with the instance key (#205), so anyone holding both a backup and the key can restore it.
- [ ] An erasure-ledger export (`flask --app run ledger export`) kept with each backup.
- [ ] A test restore on a separate instance at least once, with the same key and the ledger, and `flask --app run keys status` exiting 0 afterwards ([disaster-recovery.md](disaster-recovery.md#test-it)).
- [ ] `flask --app run keys verify-backup-copy` confirms the escrowed key copy after every rotation ([photo-encryption.md](photo-encryption.md#recovery-runbook-h14-206)).
- [ ] `DATA_RETENTION_DAYS` and `HISTORY_THUMBNAILS` chosen on purpose and written down for the people enrolled.

**Logs and monitoring**

- [ ] Logs go to an access-controlled sink with a retention limit. Audit records (`event_type: admin_action`, `retention_purge`) are kept as long as you need evidence of admin actions.
- [ ] `LOG_CLIENT_IP=hashed` (the default) outside proxy checks.

**Operations**

- [ ] Models installed with `python scripts/download_models.py`, which checks the pinned SHA-256s; production checks them again at start.
- [ ] The platform health check points at `/api/health/ready`.
- [ ] Dependabot alerts, `pip-audit` and `bandit` green before each deploy.
- [ ] When an admin leaves, or a device with the API key is lost: change the passcode or key, or run `flask --app run auth revoke-sessions`.
- [ ] Private vulnerability reporting stays enabled for the repository ([SECURITY.md](../SECURITY.md)).
