"""[M3] Issue #111: coverage summary, critical-path floor and threshold ratchet."""
import configparser
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import coverage_gate as gate  # noqa: E402

CONFIG = """
[run]
source = app
branch = True

[report]
fail_under = {overall}
precision = 1

[aarvi:critical]
paths =
    app/services/
    app/auth.py
fail_under = {critical}
"""


def _config(tmp_path: Path, overall="80", critical="85", name=".coveragerc") -> Path:
    path = tmp_path / name
    path.write_text(CONFIG.format(overall=overall, critical=critical), encoding="utf-8")
    return path


def _summary(statements, covered_lines, branches=0, covered_branches=0) -> dict:
    return {
        "summary": {
            "num_statements": statements,
            "covered_lines": covered_lines,
            "num_branches": branches,
            "covered_branches": covered_branches,
        }
    }


def _coverage_json(tmp_path: Path, files: dict) -> Path:
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps({"meta": {"format": 3}, "files": files}), encoding="utf-8")
    return path


# A Windows-style report: critical = auth + services = 90/100 lines, 10/20 branches.
FILES = {
    "app\\auth.py": _summary(40, 38, 10, 6),
    "app\\services\\person_service.py": _summary(60, 52, 10, 4),
    "app\\routes\\api.py": _summary(100, 100, 20, 20),
    "app\\servicesfoo.py": _summary(10, 0),  # prefix look-alike, not under app/services/
}


# --- totals -----------------------------------------------------------------

def test_combined_percent_matches_coverage_py_formula():
    totals = gate.Totals(statements=4758, covered_lines=4171, branches=1284, covered_branches=976)
    assert round(totals.line_percent, 1) == 87.7
    assert round(totals.branch_percent, 1) == 76.0
    assert round(totals.combined_percent, 1) == 85.2


def test_empty_totals_count_as_fully_covered():
    totals = gate.Totals()
    assert totals.line_percent == totals.branch_percent == totals.combined_percent == 100.0


def test_critical_paths_match_windows_separators_and_not_lookalikes(tmp_path):
    files = gate.load_file_totals(_coverage_json(tmp_path, FILES))
    critical, matched = gate.sum_totals(files, ("app/services/", "app/auth.py"))
    assert matched == 2
    assert critical == gate.Totals(statements=100, covered_lines=90, branches=20, covered_branches=10)


def test_rounding_follows_report_precision():
    assert not gate.below(84.96, 85, 1)  # shown as 85.0%, like coverage.py
    assert gate.below(84.94, 85, 1)
    assert not gate.below(10.0, None, 1)


# --- report -----------------------------------------------------------------

def test_report_prints_line_and_branch_columns_and_passes(tmp_path, capsys):
    code = gate.main(["report", str(_coverage_json(tmp_path, FILES)), "--config", str(_config(tmp_path, "50", "80"))])
    out = capsys.readouterr().out
    assert code == 0
    assert "| Scope | Lines | Branches | Combined | Floor | Status |" in out
    # critical: (90 + 10) / (100 + 20) = 83.3%
    assert "| 90.0% (90/100) | 50.0% (10/20) | 83.3% | 80.0% | ok |" in out


def test_report_fails_when_critical_paths_are_below_their_floor(tmp_path, capsys):
    code = gate.main(["report", str(_coverage_json(tmp_path, FILES)), "--config", str(_config(tmp_path, "50", "84"))])
    captured = capsys.readouterr()
    assert code == 1
    assert "BELOW FLOOR" in captured.out
    assert "below the floor 84.0%" in captured.err


def test_report_rejects_config_whose_paths_match_nothing(tmp_path, capsys):
    files = {"app\\routes\\api.py": _summary(10, 10)}
    code = gate.main(["report", str(_coverage_json(tmp_path, files)), "--config", str(_config(tmp_path))])
    assert code == 2
    assert "no measured file matches" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["not json", json.dumps({"files": {"a.py": {}}})])
def test_report_rejects_malformed_coverage_json(tmp_path, capsys, content):
    path = tmp_path / "coverage.json"
    path.write_text(content, encoding="utf-8")
    assert gate.main(["report", str(path), "--config", str(_config(tmp_path))]) == 2
    assert "coverage_gate:" in capsys.readouterr().err


# --- ratchet ----------------------------------------------------------------

@pytest.mark.parametrize(
    ("base", "head", "expected"),
    [
        (("80", "85"), ("80", "85"), 0),  # unchanged
        (("80", "85"), ("81", "86"), 0),  # raised
        (("80", "85"), ("79", "85"), 1),  # overall lowered
        (("80", "85"), ("80", "84.5"), 1),  # critical lowered
    ],
)
def test_ratchet_allows_raising_and_blocks_lowering(tmp_path, base, head, expected):
    base_path = _config(tmp_path, *base, name="base.coveragerc")
    head_path = _config(tmp_path, *head)
    assert gate.main(["ratchet", "--base", str(base_path), "--config", str(head_path)]) == expected


def test_ratchet_names_the_lowered_threshold(tmp_path, capsys):
    base_path = _config(tmp_path, "80", "85", name="base.coveragerc")
    gate.main(["ratchet", "--base", str(base_path), "--config", str(_config(tmp_path, "70", "85"))])
    assert "[report] fail_under lowered from 80 to 70" in capsys.readouterr().err


def test_ratchet_passes_when_main_has_no_config_yet(tmp_path):
    missing = tmp_path / "absent.coveragerc"
    assert gate.main(["ratchet", "--base", str(missing), "--config", str(_config(tmp_path))]) == 0


def test_ratchet_passes_when_base_has_no_thresholds(tmp_path):
    base = tmp_path / "base.coveragerc"
    base.write_text("[run]\nbranch = True\n", encoding="utf-8")
    assert gate.main(["ratchet", "--base", str(base), "--config", str(_config(tmp_path))]) == 0


@pytest.mark.parametrize(("overall", "critical"), [("eighty", "85"), ("80", "101")])
def test_ratchet_rejects_malformed_thresholds(tmp_path, capsys, overall, critical):
    base = _config(tmp_path, "80", "85", name="base.coveragerc")
    code = gate.main(["ratchet", "--base", str(base), "--config", str(_config(tmp_path, overall, critical))])
    assert code == 2
    assert "coverage_gate:" in capsys.readouterr().err


def test_ratchet_requires_both_thresholds_in_current_config(tmp_path):
    head = tmp_path / ".coveragerc"
    head.write_text("[report]\nfail_under = 80\n", encoding="utf-8")
    base = tmp_path / "absent.coveragerc"
    assert gate.main(["ratchet", "--base", str(base), "--config", str(head)]) == 2


# --- the repository's own configuration -------------------------------------

def test_repository_coveragerc_measures_app_with_branches_and_both_floors():
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(REPO_ROOT / ".coveragerc", encoding="utf-8")
    assert parser.get("run", "source").strip() == "app"
    assert parser.getboolean("run", "branch") is True

    thresholds = gate.load_thresholds(REPO_ROOT / ".coveragerc")
    assert thresholds.overall is not None and thresholds.overall > 0
    assert thresholds.critical is not None and thresholds.critical > 0
    assert set(thresholds.critical_paths) == {"app/services/", "app/auth.py"}
    for prefix in thresholds.critical_paths:
        assert (REPO_ROOT / prefix).exists(), prefix


def test_ci_runs_coverage_report_and_ratchet():
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--cov --cov-report=term --cov-report=json:coverage.json" in workflow
    assert "scripts/coverage_gate.py report coverage.json" in workflow
    assert "scripts/coverage_gate.py ratchet --base" in workflow
    assert "GITHUB_STEP_SUMMARY" in workflow


def test_dev_requirements_pin_coverage_tooling():
    lines = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("pytest-cov==") for line in lines)
    assert any(line.startswith("coverage==") for line in lines)
