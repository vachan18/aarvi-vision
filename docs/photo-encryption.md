# Encryption keys

One key protects every piece of biometric data AARVI stores, all with AES-256-GCM:

| Data | Where | Since |
|---|---|---|
| Face photos | `data/faces/` | #54, #75 |
| History face thumbnails | `recognition_logs.thumbnail_enc` | #81 |
| Face embeddings (face templates) | `face_embeddings.embedding` | #145 |
| Backup archives | `payload.enc` inside the exported ZIP | #205 |

Each kind of data uses its own subkey derived from that key, so one rotation covers all of them. This page explains where the key comes from, how to back it up, check it, rotate it and recover from losing it.

> **Back up the key.** Without it, no stored photo, thumbnail or face template can be decrypted and no backup can be restored. Recognition stops matching anyone, and everyone has to be enrolled again.

## Where the key comes from

The app checks these sources in order when it starts:

| Order | Source | When it is used |
|---|---|---|
| 1 | `ENCRYPTION_KEY` environment variable | If it is set. Any string works; a random value is recommended. |
| 2 | Startup fails | If `APP_ENV=production` (the default when `HOST` is not loopback) and `ENCRYPTION_KEY` is unset or shorter than 32 characters. See [Required settings](deployment.md#required-settings). |
| 3 | `DATA_DIR/.encryption_key` (default `data/.encryption_key`) | Otherwise. The file is generated once on first start, with permissions `0600`, and reused after that. If the file is missing but encrypted photos, thumbnails or embeddings already exist, startup fails instead of generating a new key that could not read them ([I6] #211). |

`SECRET_KEY` only signs sessions. Changing it, or leaving it unset so that it is random on every start, has no effect on photos.

Generate an `ENCRYPTION_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

The key file is git-ignored and docker-ignored, and the app refuses to create it inside `app/static/`. Backups exported from **Diagnostics** never contain the key; the manifest records only a non-secret `photo_key_id`.

## Deployments

- **Docker:** mount a volume on `/app/data` (`docker run -v aarvi-data:/app/data ...`). The photos and the generated key file then survive container restarts and image rebuilds. Existing installs that used the `iris-data` volume must keep that volume name, or they start with an empty data directory. Alternatively, set `ENCRYPTION_KEY` with `-e`.
- **Render and other hosts with ephemeral disks:** `render.yaml` sets `APP_ENV=production`; set `ENCRYPTION_KEY` (with `SECRET_KEY`, `API_KEY` and a hashed `ADMIN_PASSCODE`) as secret environment variables. Without a persistent disk the data is lost on every restart ([deployment.md](deployment.md)).
- **Restoring a backup on another machine:** give the target instance the same `ENCRYPTION_KEY`, or copy the source's `data/.encryption_key`, or set the source key as `ENCRYPTION_KEY_PREVIOUS`. Also import the source's erasure ledger ([disaster-recovery.md](disaster-recovery.md#4-restoring-onto-a-new-instance)). Backups are signed with a key derived from the photo key ([N1] #116), so a backup whose key the target does not have is refused with an error naming the key id it needs. Without that key its photos could not be decrypted anyway.
- **What a backup contains ([H13] #205):** a ZIP with two files. `manifest.json` holds no personal data: the format version, export time, key id, counts and the SHA-256 of each inner file. `payload.enc` is an encrypted ZIP holding the database (names, consent records, history, encrypted embeddings and thumbnails) and the encrypted photo files. The payload is bound to its manifest, so neither can be swapped or edited. Nobody without the key can read anything in a backup beyond the manifest. Still keep backups off the host: they can be restored by anyone who also holds the key.
- **Backup integrity:** the manifest carries an HMAC-SHA256 over itself, and every inner file is checked against its hash. An edited manifest, a payload that does not decrypt, a swapped or added photo, or an archive whose outer or inner layer expands past `BACKUP_MAX_UNCOMPRESSED_BYTES` (512 MB) or `BACKUP_MAX_ENTRIES` (20000) is refused. Backups in the older unencrypted format 2 still import; their embeddings are encrypted during the restore. Backups made before #116 are unsigned: outside production, import them only if you trust the file, with `allow_unsigned=true` (`curl -F backup=@old.zip -F allow_unsigned=true …/api/database/import` with an admin session). Production refuses them ([I6] #211). A restore never rolls back a "sign out everywhere": the newer session epoch is kept. It never brings back an erased person either (see [Erasure and restores](#erasure-and-restores)).

## Commands

Run these from the project root with the app **stopped**. A running server still holds the old key in memory and would keep writing photos with it.

| Command | What it does |
|---|---|
| `flask --app run keys status` | Lists photos, history thumbnails and embeddings by key (current, previous, unknown, legacy, plaintext), decrypting each one to prove it is readable. Exits 1 if anything cannot be decrypted. Safe while the app runs. |
| `flask --app run keys verify-backup-copy` | Checks that your escrowed copy of the key is the active key, without printing either. Give the copy on stdin (`… verify-backup-copy < key-copy.txt`) or in `AARVI_KEY_CANDIDATE`, never as an argument. Exits 1 on a mismatch. |
| `flask --app run photos reencrypt` | Re-encrypts every photo, thumbnail and embedding that uses an older format or key to the current key, and upgrades v2 photos and thumbnails to the record-bound v3 format. Safe to run repeatedly. Exits non-zero and lists any item it cannot decrypt. |
| `flask --app run ledger export PATH` / `ledger import PATH` | Writes or merges a signed copy of the erasure ledger, so a restore onto a new instance does not bring back erased people. An import also erases anyone in it who is still present. |
| `flask --app run photos rotate-key` (alias `flask --app run rotate-encryption-key`) | File-based key only: generates a new key, re-encrypts everything, then removes the old key. Refuses to start while anything is already unreadable. Back up the new key file afterwards. |
| `flask --app run history encrypt-thumbnails` | Encrypts history thumbnails left in plaintext by a version before #81. The app also does this on every start and after a backup restore, so it is rarely needed. Safe to run repeatedly. |
| `flask --app run embeddings encrypt` | Encrypts embeddings left in plaintext by a version before #145, then runs `VACUUM`. The app also does this on every start and after a backup restore. Safe to run repeatedly. |

The old key is kept while any photo, thumbnail or embedding cannot be decrypted.

### Rotating an `ENCRYPTION_KEY` set in the environment

1. Set `ENCRYPTION_KEY_PREVIOUS` to the current value and `ENCRYPTION_KEY` to a new value. `ENCRYPTION_KEY_PREVIOUS` takes several keys separated by commas, if an earlier rotation is still unfinished.
2. Restart. Old photos stay readable through the previous key.
3. Run `flask --app run photos reencrypt`.
4. Remove `ENCRYPTION_KEY_PREVIOUS` and restart.

Switching from the generated key file to `ENCRYPTION_KEY` needs no extra step. While the old key file exists it is used as a decrypt-only key, so run `photos reencrypt` once and then you can archive the file.

If a file-based rotation is interrupted, `data/.encryption_key.previous` keeps the remaining data readable. Run `photos reencrypt` to finish; it deletes the previous key file once every photo, thumbnail and embedding uses the new key. `keys status` shows how much is left.

## Recovery runbook ([H14] #206)

**Escrow the key.** Store the `ENCRYPTION_KEY` value, or the contents of `data/.encryption_key`, in a password manager or secret store, separate from your backups. After every rotation, store the new key and run `keys verify-backup-copy` against the copy to prove it is the right one.

**Check health.** `keys status` exits 0 only when every encrypted item opens with a configured key. Run it after a deploy, a restore or a rotation.

**Restore a backup made before a rotation.** A backup is encrypted under the key that was active when it was exported. After a rotation the target refuses it, naming the key id it needs. Set `ENCRYPTION_KEY_PREVIOUS` to the old key, either the old `ENCRYPTION_KEY` value or the old key file's contents (both forms are accepted). Then restart, import, run `photos reencrypt`, and remove `ENCRYPTION_KEY_PREVIOUS`.

**Some data is unreadable.** The startup log names the problem, and `keys status` counts it per store. Find the key that encrypted it in your escrow and set it as `ENCRYPTION_KEY_PREVIOUS`. Rotation refuses to run until this is fixed, so a second rotation cannot bury the only key that could open it.

**The key is lost.** Nothing encrypted under it can be recovered: that is the point of the encryption. Photos and thumbnails cannot be shown, those people are no longer recognised (their templates cannot be read), and backups made under that key cannot be restored. Recognition of everyone else keeps working. Re-enrol the affected people, then delete their old profiles.

## Erasure and restores

Deleting a person, withdrawing their consent (`POST /api/persons/<id>/consent/withdraw` or `flask --app run persons erase <id>`) and the retention purge all erase the same things in one transaction: the profile, photos, embeddings and every history row with its face thumbnail ([H15] #207). Deleted rows are overwritten in the database file (`secure_delete`). Each erasure adds a row to `erasure_ledger`: a SHA-256 fingerprint of the record's id and timestamps, the time and the reason, and no name.

A backup that was downloaded before an erasure still holds that person, encrypted. The app cannot reach a file outside its control. But restoring such a backup re-erases everyone in the live ledger, so the person does not come back. The import result reports how many people were erased again (`re_erased`).

A new instance has no ledger of its own. Export the ledger with each backup (`ledger export`) and import it before restoring; without it, the restore warns that later erasures may not have been applied ([I6] #211). Photo files are overwritten before they are deleted, but on SSDs and copy-on-write filesystems the old blocks may survive; they are still encrypted.

## Upgrading from the v1 format (before #75)

Earlier versions derived the photo key from `ENCRYPTION_KEY`, or failing that `SECRET_KEY`, with plain SHA-256. Those files (header `AERGCM1`) are still readable while that same secret is configured. To convert them to the current format:

```bash
flask --app run photos reencrypt
# If the old secret is no longer configured, pass it via the environment (keeps it out of shell history):
LEGACY_ENCRYPTION_SECRET='<old SECRET_KEY or ENCRYPTION_KEY>' flask --app run photos reencrypt
```

Photos encrypted under a `SECRET_KEY` that was never set (random on each start) cannot be recovered. Re-register those people.

On every start the app checks stored photos and embeddings. It logs an **error** with a fix hint if the configured key cannot decrypt them, and a **warning** that suggests `photos reencrypt` when some still use an older format or key.

## History thumbnails (#81)

Each recognition-history event can keep a small JPEG face crop. It is stored in `recognition_logs.thumbnail_enc` in the same v3 format as photos, bound to its history row, and served only by `GET /api/history/<id>/thumbnail`. History API responses carry a `thumbnail_url`, never the image data.

`HISTORY_THUMBNAILS` decides which events keep one:

| Value | Thumbnails kept for |
|---|---|
| `known_only` (default) | Registered people only. Unknown people's faces are not stored. |
| `all` | Every event, including unknown people. |
| `off` | No event. |

Versions before #81 stored thumbnails as plaintext `data:image/jpeg;base64,…` text in a `thumbnail` column. On the first start after upgrading, and after restoring an older backup, the app processes them in batches of 500: thumbnails the setting keeps are encrypted, the rest are deleted (the history row stays). It then drops the plaintext column and runs `VACUUM`, so the freed pages that held the old images are removed from the database file. `VACUUM` rewrites the whole file and needs free disk space about the size of the database. Backups exported afterwards contain only encrypted thumbnails.

## Format (v3)

```
"AERGCM3\0" (8 bytes) | key id (8) | nonce (12) | ciphertext + GCM tag (16)
```

The AES key and the key id are both derived from the secret with HKDF-SHA256, using different `info` labels. The associated data is the header and key id plus the record the data belongs to: `file=<stored file name>` for a photo, `log=<history id>` for a thumbnail ([I6] #211). A photo file copied over another person's, or a thumbnail moved to another history row, fails to decrypt instead of showing the wrong face.

The older v2 format (`AERGCM2\0`, same layout, header and key id only as associated data) is still read; `photos reencrypt` upgrades it, and `keys status` counts it as outdated. In production, data that is not encrypted at all is refused rather than served.

Embeddings (`AEREMB1\0`) and backup payloads (`AERBAK1\0`) use the same layout with their own header. Their AES key is an HMAC-SHA256 subkey of the photo key with a purpose label, so a blob made for one purpose cannot be opened as another. The associated data also binds each embedding to its row's `person_id` and `facial_image_id`, and each backup payload to its manifest.
