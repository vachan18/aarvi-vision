# Disaster recovery

What to keep, how to restore, and what cannot be recovered. Key commands are described in [photo-encryption.md](photo-encryption.md); deployment in [deployment.md](deployment.md).

## What you need to recover

| Item | Where it comes from | Keep it |
|---|---|---|
| `ENCRYPTION_KEY` | The host's secret store (or `data/.encryption_key` in development) | In a password manager, **separate from the backups**. Without it nothing can be restored. |
| Backup archive | **Download backup** on the Privacy settings page (or `GET /api/database/export` with an admin session) | Off the host. It is encrypted with the key ([H13] #205), but anyone holding both can restore it. |
| Erasure ledger | `flask --app run ledger export ledger.json` | Next to the backups, replaced after each export. It holds fingerprints only, no names. |
| Other secrets | `SECRET_KEY`, `ADMIN_PASSCODE` hash, `API_KEY` | In the secret store. They can be replaced; replacing them signs everyone out. |

## 1. Escrow the key

Store the key value when you create it and after every rotation. Prove the copy is right without printing anything:

```bash
flask --app run keys verify-backup-copy < key-copy.txt
```

## 2. Take backups

Export a backup on a schedule and after large changes (enrolling several people, erasing someone). Export the erasure ledger at the same time. A backup is a single ZIP: an unencrypted `manifest.json` with counts and hashes (no personal data) and an encrypted, authenticated `payload.enc`.

## 3. Restore

1. Give the target instance the key the backup was made with: the same `ENCRYPTION_KEY`, or the old key in `ENCRYPTION_KEY_PREVIOUS` (comma-separated if there are several).
2. Import the old instance's erasure ledger first: `flask --app run ledger import ledger.json`. Then use **Restore from a backup** on the Privacy settings page. With curl and an admin session you can send both at once: `curl -F backup=@aarvi-backup.zip -F ledger=@ledger.json …/api/database/import`.
3. Read the result. `re_erased` counts people the ledger erased again; a `warning` names photos, thumbnails or embeddings that could not be decrypted.
4. Run `flask --app run keys status`; it must exit 0. If you used `ENCRYPTION_KEY_PREVIOUS`, run `flask --app run photos reencrypt` and then remove it.

What the restore does, in order ([I6] #211):

- Refuses the archive before touching anything if the manifest's signature, a file hash or the payload's authentication fails, or if this instance does not hold the key it names. Unsigned (pre-#116) archives are refused in production.
- Unpacks into a private staging directory under `DATA_DIR`, upgrades the staged database, encrypts any plaintext data, and erases everyone in the live erasure ledger plus the supplied ledger file.
- Swaps the staged photos in with one directory rename, then copies the database in one SQLite transaction. If the database step fails, the photo rename is reversed. Live photos the backup does not reference are removed with the old directory.
- One restore runs at a time; a second gets an error.

If anything fails before the swap, live data is untouched and the staging directory is removed.

## 4. Restoring onto a new instance

A new instance has an empty erasure ledger, so it cannot know who was erased after the backup was made. Always import the old instance's ledger export first (`flask --app run ledger import ledger.json`, or the `ledger` field of the import request). Without one, the restore still runs but warns. A ledger file is signed with a key derived from the encryption key, so one from another key, or edited, is refused.

## Ephemeral hosts (Render free plan)

With the [outside copy](deployment.md#outside-copy-supabase) set up, people, photos, history and the erasure ledger come back on their own after a restart. Still export a backup now and then: the copy follows every change, including mistakes.

Without it, every deploy or restart starts empty ([deployment.md](deployment.md)). If the data matters:

1. Before each deploy: export a backup and the erasure ledger.
2. After the deploy is live: restore the backup with the ledger.

Anything enrolled or erased between the export and the restart is lost or, for erasures, missing from the ledger. That is why this setup does not meet production readiness without the outside copy.

## Lost or rotated keys

| Situation | What to do |
|---|---|
| A backup was made before a key rotation | Set the old key in `ENCRYPTION_KEY_PREVIOUS`, restore, `photos reencrypt`, remove it. |
| The key file vanished in development while data exists | The app refuses to start rather than create a new key that would orphan the data. Put the key file back, or set the escrowed key in `ENCRYPTION_KEY` (or `ENCRYPTION_KEY_PREVIOUS`). |
| The key is lost | Nothing encrypted under it can be recovered: photos, thumbnails, face templates and backups made with it. Re-enrol the affected people and delete their old profiles. |

## Database rollback after a failed upgrade

Pending migrations snapshot the database first (`DATA_DIR/pre-migration-v<version>-<time>.db`, last 2 kept). To roll back: stop the app, deploy the previous image, and replace `app.db` with the newest snapshot. The snapshot uses the same key as the live data.

## Test it

At least once a quarter, and after any change to backups or keys, restore the latest backup and ledger onto a separate instance with a temporary `DATA_DIR`, check `keys status` exits 0, and check that a person erased before the export is still absent.
