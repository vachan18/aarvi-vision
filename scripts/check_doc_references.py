"""Fail if an agent-rule or security document links to a file that does not exist (#118, #116).

CLAUDE.md, AGENTS.md, GEMINI.md and the files they point to tell people and
agents which documents to load. SECURITY.md and the threat model tell
reporters and operators where the controls are documented. A broken link
there silently breaks that, so CI runs this check on every push and pull request.

Usage:
    python scripts/check_doc_references.py [--root DIR] [FILE ...]

FILE paths are relative to --root (default: the repository root). Without
FILE arguments the default agent-rule documents are checked. Exit code 0 when
every relative link resolves, 1 otherwise.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_FILES = (
    "CLAUDE.md",
    "AGENTS.md",
    "GEMINI.md",
    ".github/copilot-instructions.md",
    ".github/pull_request_template.md",
    ".claude/skills/aarvi-workflow/SKILL.md",
    "SECURITY.md",
    "docs/threat-model.md",
)

# [text](target) or [text](target "title"); also <target> in the parentheses.
_LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE_RE = re.compile(r"`[^`]*`")


def iter_local_links(text: str):
    """Yield (line_number, target) for each relative link outside code."""
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in _LINK_RE.finditer(_INLINE_CODE_RE.sub("", line)):
            target = match.group(1)
            if _SCHEME_RE.match(target) or target.startswith("#"):
                continue
            path = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if path:
                yield lineno, path


def find_broken_links(root: Path, files) -> list[str]:
    """Return one message per missing document or unresolved link."""
    root = root.resolve()
    problems: list[str] = []
    for rel in files:
        doc = root / rel
        if not doc.is_file():
            problems.append(f"{rel}: document is missing")
            continue
        text = doc.read_text(encoding="utf-8")
        for lineno, target in iter_local_links(text):
            base = root if target.startswith("/") else doc.parent
            resolved = (base / target.lstrip("/")).resolve()
            if not resolved.exists():
                problems.append(f"{rel}:{lineno} -> {target} (not found)")
            elif not resolved.is_relative_to(root):
                problems.append(f"{rel}:{lineno} -> {target} (outside the repository)")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("files", nargs="*", default=list(DEFAULT_FILES))
    args = parser.parse_args(argv)

    problems = find_broken_links(args.root, args.files)
    if problems:
        print("Broken references in agent-rule documents:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print(f"OK: all relative links resolve in {len(args.files)} documents.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
