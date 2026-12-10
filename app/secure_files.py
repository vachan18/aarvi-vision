"""Best-effort secure deletion of files that held biometric data or keys ([I6] #211).

``secure_remove`` overwrites a file with zeros, flushes it to disk and then
unlinks it, so a deleted photo, key file or temporary database copy is not left
whole in the freed blocks of a simple filesystem.

This is best effort, and the docs say so: SSD wear levelling, copy-on-write
filesystems (btrfs, ZFS, APFS), journals, snapshots and cloud volume backups
can all keep older copies. The real guarantee is that photos and embeddings are
encrypted, so a stray copy is unreadable without the key; rotating the key after
an erasure request makes old ciphertext permanently unreadable.
"""
import logging
import os

log = logging.getLogger(__name__)

_CHUNK = 64 * 1024


def secure_remove(path: str) -> bool:
    """Overwrite ``path`` with zeros, fsync, then delete it. Returns True if it is gone.

    Never raises for a missing file. If the overwrite fails, the file is still
    deleted; if deletion fails, the error is logged and False is returned.
    """
    if not path or not os.path.lexists(path):
        return True
    if os.path.isfile(path) and not os.path.islink(path):
        try:
            size = os.path.getsize(path)
            with open(path, "r+b", buffering=0) as f:
                remaining = size
                zeros = b"\0" * _CHUNK
                while remaining > 0:
                    step = min(remaining, _CHUNK)
                    f.write(zeros[:step])
                    remaining -= step
                f.flush()
                os.fsync(f.fileno())
        except OSError as exc:
            log.warning("Could not overwrite %s before deleting it: %s", os.path.basename(path), exc)
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError as exc:
        log.warning("Could not delete %s: %s", os.path.basename(path), exc)
        return False
