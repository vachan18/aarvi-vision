# Face Photo Encryption Key

Stored face photos in `data/faces/` and the face thumbnails in recognition history are encrypted at rest with AES-256-GCM. This page explains where the key comes from, how to back it up, and how to rotate it.

> **Back up the key.** Without it, no stored face photo can be decrypted. Embeddings in the database still work for recognition, but the photos cannot be viewed and *Recompute embeddings* cannot use them.

## Where the key comes from

The app checks these sources in order when it starts:

| Order | Source | When it is used |
|---|---|---|
| 1 | `ENCRYPTION_KEY` environment variable | If it is set. Any string works; a random value is recommended. |
| 2 | Startup fails | If `APP_ENV=production` (the default when `HOST` is not loopback) and `ENCRYPTION_KEY` is unset or shorter than 32 characters. See [Production mode](../README.md#production-mode). |
| 3 | `DATA_DIR/.encryption_key` (default `data/.encryption_key`) | Otherwise. The file is generated once on first start, with permissions `0600`, and reused after that. |

`SECRET_KEY` only signs sessions. Changing it, or leaving it unset so that it is random on every start, has no effect on photos.

Generate an `ENCRYPTION_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

The key file is git-ignored and docker-ignored, and the app refuses to create it inside `app/static/`. Backups exported from **Diagnostics** never contain the key; the manifest records only a non-secret `photo_key_id`.

## Deployments

- **Docker:** mount a volume on `/app/data` (`docker run -v aarvi-data:/app/data ...`). The photos and the generated key file then survive container restarts and image rebuilds. Existing installs that used the `iris-data` volume must keep that volume name, or they start with an empty data directory. Alternatively, set `ENCRYPTION_KEY` with `-e`.
- **Render and other hosts with ephemeral disks:** `render.yaml` sets `APP_ENV=production`; set `ENCRYPTION_KEY` (with `SECRET_KEY` and a hashed `ADMIN_PASSCODE`) as secret environment variables, and keep data on the persistent disk the blueprint attaches (`DATA_DIR=/var/data`, #185). The key itself stays in the environment, not on the disk.
- **Restoring a backup on another machine:** give the target instance the same `ENCRYPTION_KEY`, or copy the source's `data/.encryption_key`, or set the source key as `ENCRYPTION_KEY_PREVIOUS`. Backups are signed with a key derived from the photo key ([N1] #116), so a backup whose key the target does not have is refused with an error naming the key id it needs. Without that key its photos could not be decrypted anyway.
- **Backup integrity:** the manifest lists the SHA-256 of every file and carries an HMAC-SHA256 over itself. An edited database, a swapped or added photo, or an archive that expands past `BACKUP_MAX_UNCOMPRESSED_BYTES` (512 MB) or `BACKUP_MAX_ENTRIES` (20000) is refused. Backups made before #116 are unsigned: import them only if you trust the file, with `allow_unsigned=true` (`curl -F backup=@old.zip -F allow_unsigned=true …/api/database/import` with an admin session). A restore never rolls back a "sign out everywhere": the newer session epoch is kept. The archive itself is **not encrypted**, and embeddings inside it are plaintext (#145), so store backups encrypted and off-host.

## Commands

Run these from the project root with the app **stopped**. A running server still holds the old key in memory and would keep writing photos with it.

| Command | What it does |
|---|---|
| `flask --app run photos reencrypt` | Re-encrypts every photo that uses an older format or key to the current key. Safe to run repeatedly. Exits non-zero and lists any photo it cannot decrypt. |
| `flask --app run photos rotate-key` (alias `flask --app run rotate-encryption-key`) | File-based key only: generates a new key, re-encrypts every photo, then removes the old key. Back up the new key file afterwards. |
| `flask --app run history encrypt-thumbnails` | Encrypts history thumbnails left in plaintext by a version before #81. The app also does this on every start and after a backup restore, so it is rarely needed. Safe to run repeatedly. |

`photos reencrypt` and `photos rotate-key` also re-encrypt history thumbnails. The old key is kept while any photo or thumbnail cannot be decrypted.

### Rotating an `ENCRYPTION_KEY` set in the environment

1. Set `ENCRYPTION_KEY_PREVIOUS` to the current value and `ENCRYPTION_KEY` to a new value.
2. Restart. Old photos stay readable through the previous key.
3. Run `flask --app run photos reencrypt`.
4. Remove `ENCRYPTION_KEY_PREVIOUS` and restart.

Switching from the generated key file to `ENCRYPTION_KEY` needs no extra step. While the old key file exists it is used as a decrypt-only key, so run `photos reencrypt` once and then you can archive the file.

If a file-based rotation is interrupted, `data/.encryption_key.previous` keeps the remaining photos readable. Run `photos reencrypt` to finish; it deletes the previous key file once every photo uses the new key.

## Upgrading from the v1 format (before #75)

Earlier versions derived the photo key from `ENCRYPTION_KEY`, or failing that `SECRET_KEY`, with plain SHA-256. Those files (header `AERGCM1`) are still readable while that same secret is configured. To convert them to the current format:

```bash
flask --app run photos reencrypt
# If the old secret is no longer configured, pass it via the environment (keeps it out of shell history):
LEGACY_ENCRYPTION_SECRET='<old SECRET_KEY or ENCRYPTION_KEY>' flask --app run photos reencrypt
```

Photos encrypted under a `SECRET_KEY` that was never set (random on each start) cannot be recovered. Re-register those people.

On every start the app checks stored photos. It logs an **error** with a fix hint if the configured key cannot decrypt them, and a **warning** that suggests `photos reencrypt` when some photos still use an older format or key.

## History thumbnails (#81)

Each recognition-history event can keep a small JPEG face crop. It is stored in `recognition_logs.thumbnail_enc` in the same v2 format as photos, and served only by `GET /api/history/<id>/thumbnail`. History API responses carry a `thumbnail_url`, never the image data.

`HISTORY_THUMBNAILS` decides which events keep one:

| Value | Thumbnails kept for |
|---|---|
| `known_only` (default) | Registered people only. Unknown people's faces are not stored. |
| `all` | Every event, including unknown people. |
| `off` | No event. |

Versions before #81 stored thumbnails as plaintext `data:image/jpeg;base64,…` text in a `thumbnail` column. On the first start after upgrading, and after restoring an older backup, the app processes them in batches of 500: thumbnails the setting keeps are encrypted, the rest are deleted (the history row stays). It then drops the plaintext column and runs `VACUUM`, so the freed pages that held the old images are removed from the database file. `VACUUM` rewrites the whole file and needs free disk space about the size of the database. Backups exported afterwards contain only encrypted thumbnails.

## Format (v2)

```
"AERGCM2\0" (8 bytes) | key id (8) | nonce (12) | ciphertext + GCM tag (16)
```

The AES key and the key id are both derived from the secret with HKDF-SHA256, using different `info` labels. The header and key id are authenticated as associated data.
