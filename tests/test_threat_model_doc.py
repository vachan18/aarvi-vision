"""The security policy and threat model stay complete and linked ([N1] #116).

* Every STRIDE threat has a mitigation and a valid status.
* Every "Open" or "Partial" status that names a gap links the issue tracking it.
* Every accepted risk has a rationale in the accepted-risks table.
* In-document anchors used by SECURITY.md, the threat model and the README resolve.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
THREAT_MODEL = ROOT / "docs" / "threat-model.md"
SECURITY = ROOT / "SECURITY.md"
README = ROOT / "README.md"

ROW_ID = re.compile(r"^[STRIDE]\d+$")
ISSUE_LINK = re.compile(r"\[#\d+\]\(https://github\.com/vachan18/aarvi-vision/issues/\d+\)")


def _section(text: str, heading_prefix: str) -> str:
    start = text.index(f"\n## {heading_prefix}")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else None]


def _rows(section: str):
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and ROW_ID.match(cells[0]):
            yield cells


def _threats():
    return list(_rows(_section(THREAT_MODEL.read_text(encoding="utf-8"), "4. STRIDE threats")))


def _accepted_ids():
    section = _section(THREAT_MODEL.read_text(encoding="utf-8"), "5. Accepted risks")
    return {cells[0]: cells for cells in _rows(section)}


def test_every_stride_category_is_covered():
    letters = {cells[0][0] for cells in _threats()}
    assert letters == set("STRIDE")


def test_threat_ids_are_unique():
    ids = [cells[0] for cells in _threats()]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("cells", _threats(), ids=lambda c: c[0])
def test_threat_has_mitigation_and_valid_status(cells):
    assert len(cells) == 5, f"{cells[0]}: expected ID | Threat | Asset | Mitigation | Status"
    _, threat, asset, mitigation, status = cells
    assert threat and asset and mitigation, f"{cells[0]} has an empty cell"
    assert re.match(r"^(Mitigated|Partial|Open|Accepted risk)\b", status), f"{cells[0]}: bad status {status!r}"
    if status.startswith("Open"):
        assert ISSUE_LINK.search(status), f"{cells[0]}: an open threat must link its issue"
    if status.startswith("Accepted risk"):
        assert cells[0] in _accepted_ids(), f"{cells[0]}: accepted without a rationale in section 5"


def test_accepted_risks_all_refer_to_accepted_threats():
    accepted_rows = {cells[0] for cells in _threats() if cells[4].startswith("Accepted risk")}
    rationales = _accepted_ids()
    assert set(rationales) == accepted_rows
    for rid, cells in rationales.items():
        assert len(cells) == 3 and cells[1] and cells[2], f"{rid}: needs a rationale and a revisit trigger"


def _github_slug(heading: str) -> str:
    slug = heading.strip().lower()
    slug = re.sub(r"[^\w\- ]", "", slug)
    return slug.replace(" ", "-")


def _anchors(path: Path) -> set:
    return {
        _github_slug(m.group(1))
        for m in re.finditer(r"^#{1,6} (.+)$", path.read_text(encoding="utf-8"), flags=re.M)
    }


LINK = re.compile(r"\]\(([^)\s]*)#([^)\s]+)\)")


@pytest.mark.parametrize("doc", [SECURITY, THREAT_MODEL, README], ids=lambda p: p.name)
def test_section_anchors_resolve(doc):
    text = doc.read_text(encoding="utf-8")
    for target, anchor in LINK.findall(text):
        if target.startswith("http"):
            continue
        linked = (doc.parent / target).resolve() if target else doc
        if linked.suffix != ".md":
            continue
        assert anchor in _anchors(linked), f"{doc.name}: #{anchor} not found in {linked.name}"


def test_readme_deployment_links_the_hardening_checklist():
    deployment = _section(README.read_text(encoding="utf-8"), "12. Deployment")
    assert "docs/threat-model.md#6-production-hardening-checklist" in deployment


def test_security_policy_uses_private_reporting_only():
    text = SECURITY.read_text(encoding="utf-8")
    assert "/security/advisories/new" in text
    assert "Do not open a public issue" in text
    assert "@" not in re.sub(r"`[^`]*`", "", text), "no email addresses in the policy"
