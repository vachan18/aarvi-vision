# Security policy

AARVI stores biometric data: face photos, face embeddings, history thumbnails and consent records. We take reports about it seriously and handle them privately.

## Supported versions

AARVI has no numbered releases yet. Only the latest `main` branch and the live deployment built from it get security fixes. If you run an older checkout, update to `main` before reporting, and say which commit you tested.

| Version | Supported |
|---|---|
| `main` (latest commit) | Yes |
| Older commits or forks | No |

## Reporting a vulnerability

**Do not open a public issue, pull request or discussion for a vulnerability.**

Report it privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability** ([direct link](https://github.com/vachan18/aarvi-vision/security/advisories/new)). Only the maintainer can see the report.

Please include:

- what an attacker can do, and what they need first (network access, an API key, an admin session, access to the server's disk);
- steps to reproduce against a local instance, the commit you tested and your configuration (`APP_ENV`, whether `API_KEY` and `ADMIN_PASSCODE` are set);
- the affected files or endpoints, if you know them;
- any proof of concept. Use made-up faces or public test images, never real people's photos.

## What to expect

AARVI is maintained by one developer as an academic project, so these are targets, not guarantees:

| Step | Target |
|---|---|
| Acknowledge the report | 3 business days |
| Confirm or decline it, with a severity | 7 days |
| Fix a critical or high issue on `main` | 30 days |
| Fix a medium or low issue | Next planned security work |

We will keep you updated in the private advisory, credit you in it if you wish, and publish the advisory after the fix is on `main` and deployed. Please do not disclose the issue before then. If we cannot fix it within 90 days, we will agree a disclosure date with you.

## Scope

In scope:

- the Flask app and its API (`app/`), the classic web UI and the React app (`frontend/`);
- the handling of biometric data: photos, embeddings, thumbnails, consent records, backups and logs;
- the deployment files in this repository (`Dockerfile`, `render.yaml`, `Procfile`, `.github/workflows/`).

Out of scope:

- vulnerabilities in the hosting provider, Cloudflare or third-party dependencies themselves (report those upstream; tell us if AARVI uses them unsafely);
- findings that need `APP_ENV=development`, `FLASK_DEBUG=1` or open mode (no `ADMIN_PASSCODE`) on a public host, since production refuses to start like that;
- face spoofing with a photo or a screen: AARVI has no liveness check yet. This is a known, documented risk ([#94](https://github.com/vachan18/aarvi-vision/issues/94));
- volumetric denial of service, social engineering, and physical access to the server.

## Data protection

What AARVI stores about people, and how it is protected. Details and commands are in the linked pages.

- **Encryption at rest.** Face photos, history face thumbnails, face embeddings and backup archives are encrypted with AES-256-GCM under one key (`ENCRYPTION_KEY`), with a separate HKDF/HMAC subkey per purpose. Each ciphertext is bound to its record: a photo to its file name, a thumbnail to its history row, an embedding to its person and photo, a backup payload to its signed manifest. A ciphertext moved to another record fails to decrypt ([I6] #211). In production, unencrypted data is never served. See [docs/photo-encryption.md](docs/photo-encryption.md).
- **Not encrypted.** The SQLite database itself is not: names, consent records and history timestamps are plaintext on the server's disk. Protect the disk and the host.
- **Keys.** Production refuses to start without `ENCRYPTION_KEY`, `SECRET_KEY`, a hashed `ADMIN_PASSCODE` and `API_KEY`. Rotation keeps older keys decrypt-only (`ENCRYPTION_KEY_PREVIOUS`, comma-separated) until everything is re-encrypted. A missing key file is never silently replaced while encrypted data exists.
- **Access.** Names, photos, consent records and recognition history are readable only with an admin session; the API key alone allows live recognition ([docs/admin-access-policy.md](docs/admin-access-policy.md)).
- **Erasure.** Deleting a person or withdrawing consent removes the profile, photos, embeddings and history in one transaction. SQLite `secure_delete` overwrites freed database pages, and photo files are overwritten before they are unlinked. On SSDs and copy-on-write or journaling filesystems an overwrite does not guarantee the old blocks are gone; the encryption is what protects those remnants. A signed erasure ledger stops a restore from bringing an erased person back ([docs/disaster-recovery.md](docs/disaster-recovery.md)).
- **Backups.** Encrypted and signed; verified before anything is changed, restored in one staged swap, and unsigned archives are refused in production.
- **Deployment.** Model files are checked against pinned SHA-256s at build and start. See [docs/deployment.md](docs/deployment.md), including the current limit: the live Render service has no persistent disk, so it does not meet production readiness.

## Safe harbour

Test only against your own local instance (see the README's [Installation](README.md#6-installation)). Do not test against the live deployment, and never access, change or keep other people's data. If you follow this policy in good faith, we will not take action against you.

## More detail

- [docs/threat-model.md](docs/threat-model.md): assets, trust boundaries, STRIDE threats with their mitigations or accepted risks, and the production hardening checklist.
- [docs/admin-access-policy.md](docs/admin-access-policy.md): which endpoints need admin, sessions, rate limits and the audit trail.
- [docs/photo-encryption.md](docs/photo-encryption.md): encryption keys, backups and key rotation.
- [docs/disaster-recovery.md](docs/disaster-recovery.md): key escrow, backups, the erasure ledger and the restore runbook.
- [docs/deployment.md](docs/deployment.md): the Docker image, Render, health checks and model integrity.
