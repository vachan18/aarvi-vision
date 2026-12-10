"""Download and unpack Labeled Faces in the Wild (LFW) for the recognition evaluation.

    python scripts/eval/fetch_lfw.py [--dest data/eval]

The archive is checked against a pinned SHA-256 before it is unpacked, and it
lands under ``data/eval/`` which git ignores: face images are never committed.
LFW is a research dataset of public figures (University of Massachusetts,
Amherst); see docs/testing-and-evaluation.md §7 for the citation and terms.
Never run this in CI.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import tarfile
import urllib.request
from pathlib import Path

# The same archive scikit-learn's fetch_lfw downloads, with the same checksum.
LFW_URL = "https://ndownloader.figshare.com/files/5976018"
LFW_SHA256 = "055f7d9c632d7370e6fb4afc7468d40f970c34a80d4c6f50ffec63f5a8d536c0"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", default="data/eval", type=Path)
    args = parser.parse_args(argv)

    archive = args.dest / "downloads" / "lfw.tgz"
    target = args.dest / "lfw"
    archive.parent.mkdir(parents=True, exist_ok=True)

    if not archive.exists():
        print(f"Downloading LFW (~180 MB) to {archive} ...")
        # The URL is the hardcoded https:// constant above, so no file:// or custom scheme
        # can reach urlopen (bandit B310); the checksum below verifies the bytes.
        if not LFW_URL.startswith("https://"):
            raise ValueError(f"Refusing a non-https download URL: {LFW_URL}")
        request = urllib.request.Request(LFW_URL, headers={"User-Agent": "aarvi-eval"})
        partial = archive.with_suffix(".part")
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:  # nosec B310
            while chunk := response.read(1 << 20):
                out.write(chunk)
        partial.replace(archive)

    actual = sha256_of(archive)
    if actual != LFW_SHA256:
        print(f"Checksum mismatch for {archive}: {actual}. Delete it and retry.", file=sys.stderr)
        return 1

    if (target / "George_W_Bush").is_dir():
        print(f"LFW already unpacked at {target}")
        return 0
    print(f"Unpacking to {target} ...")
    with tarfile.open(archive) as tar:
        tar.extractall(args.dest, filter="data")  # the archive's top folder is lfw/
    print(f"Done: {sum(1 for _ in target.glob('*/*.jpg'))} images")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
