"""[N3] Issue #118: agent-rule documents and the workflow skill they reference."""
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_doc_references as checker  # noqa: E402

SKILL_DIR = REPO_ROOT / ".claude" / "skills" / "aarvi-workflow"
SKILL_FILE = SKILL_DIR / "SKILL.md"
PR_TEMPLATE = REPO_ROOT / ".github" / "pull_request_template.md"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- the checker against the real repository ---------------------------------

def test_repository_agent_docs_have_no_broken_links(capsys):
    assert checker.main([]) == 0, capsys.readouterr().err


def test_default_files_include_every_agent_rule_document():
    for rel in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", ".github/copilot-instructions.md"):
        assert rel in checker.DEFAULT_FILES


def test_default_files_include_the_security_documents():
    for rel in ("SECURITY.md", "docs/threat-model.md"):
        assert rel in checker.DEFAULT_FILES


# --- the checker's behaviour --------------------------------------------------

def test_missing_link_target_fails_with_file_and_line(tmp_path, capsys):
    _write(tmp_path, "CLAUDE.md", "# Rules\n\nLoad [the skill](./.claude/skills/x/SKILL.md).\n")
    assert checker.main(["--root", str(tmp_path), "CLAUDE.md"]) == 1
    assert "CLAUDE.md:3 -> ./.claude/skills/x/SKILL.md" in capsys.readouterr().err


def test_existing_link_target_passes(tmp_path):
    _write(tmp_path, ".claude/skills/x/SKILL.md", "skill")
    _write(tmp_path, "CLAUDE.md", "Load [the skill](./.claude/skills/x/SKILL.md#start).\n")
    assert checker.main(["--root", str(tmp_path), "CLAUDE.md"]) == 0


def test_links_resolve_relative_to_the_document(tmp_path):
    _write(tmp_path, "CLAUDE.md", "root")
    _write(tmp_path, ".github/copilot.md", "[ok](../CLAUDE.md) [bad](CLAUDE.md)\n")
    problems = checker.find_broken_links(tmp_path, [".github/copilot.md"])
    assert problems == [".github/copilot.md:1 -> CLAUDE.md (not found)"]


def test_urls_anchors_and_code_are_ignored(tmp_path):
    _write(
        tmp_path,
        "CLAUDE.md",
        "[web](https://example.com/x.md) [mail](mailto:a@b.c) [top](#rules)\n"
        "`[inline](missing-inline.md)`\n"
        "```\n[fenced](missing-fenced.md)\n```\n",
    )
    assert checker.find_broken_links(tmp_path, ["CLAUDE.md"]) == []


def test_missing_document_is_reported(tmp_path):
    assert checker.find_broken_links(tmp_path, ["AGENTS.md"]) == ["AGENTS.md: document is missing"]


def test_link_escaping_the_repository_is_reported(tmp_path):
    root = tmp_path / "repo"
    _write(tmp_path, "outside.md", "x")
    _write(root, "CLAUDE.md", "[out](../outside.md)\n")
    assert checker.find_broken_links(root, ["CLAUDE.md"]) == [
        "CLAUDE.md:1 -> ../outside.md (outside the repository)"
    ]


# --- the workflow skill -------------------------------------------------------

def _frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def _lifecycle_stages() -> list[str]:
    """The stages CLAUDE.md says the workflow skill covers."""
    claude_md = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    match = re.search(r"It covers (.+?)\. Load it", claude_md)
    assert match, "CLAUDE.md no longer lists the stages the workflow skill covers"
    stages = []
    for part in match.group(1).split(", "):
        part = re.sub(r"^(and )?(the )?", "", part.strip())
        stages.append(part)
    return stages


def test_skill_frontmatter_is_valid():
    fields = _frontmatter(SKILL_FILE.read_text(encoding="utf-8"))
    assert fields.get("name") == SKILL_DIR.name
    assert len(fields.get("description", "")) > 40


def test_claude_md_lists_the_expected_stages():
    assert len(_lifecycle_stages()) >= 9


@pytest.mark.parametrize("stage", _lifecycle_stages())
def test_skill_has_a_section_for_each_lifecycle_stage(stage):
    headings = {
        line[3:].strip().lower()
        for line in SKILL_FILE.read_text(encoding="utf-8").splitlines()
        if line.startswith("## ")
    }
    assert stage.lower() in headings, f"SKILL.md has no '## {stage}' section"


# --- the PR template ----------------------------------------------------------

def test_pr_template_matches_the_workflow():
    text = PR_TEMPLATE.read_text(encoding="utf-8")
    for required in ("Closes #", "## Problem", "## Changes", "## Testing", "## Not yet tested"):
        assert required in text
    assert "aarvi-workflow/SKILL.md" in text
