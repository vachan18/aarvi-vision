"""Coverage summary, critical-path floor and threshold ratchet (#111).

The thresholds live in .coveragerc:

* ``[report] fail_under``         overall line + branch floor (pytest-cov enforces it)
* ``[aarvi:critical] fail_under`` floor for ``[aarvi:critical] paths`` (this script enforces it)

Both are a ratchet: they may go up, never down.

Usage:
    python scripts/coverage_gate.py report coverage.json [--config .coveragerc]
        Print a Markdown table of line, branch and combined coverage for the
        whole app and for the critical paths. Exit 1 if the critical paths are
        below their floor.

    python scripts/coverage_gate.py ratchet --base OLD_COVERAGERC [--config .coveragerc]
        Exit 1 if either fail_under in --config is lower than in OLD_COVERAGERC
        (the copy on main). A missing base file passes: there is nothing to
        compare against yet.

Exit code 2 means the input itself is unusable (missing or malformed file).
"""
from __future__ import annotations

import argparse
import configparser
import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / ".coveragerc"
CRITICAL_SECTION = "aarvi:critical"
DEFAULT_PRECISION = 1


class GateError(Exception):
    """The coverage data or configuration cannot be used."""


@dataclass(frozen=True)
class Totals:
    statements: int = 0
    covered_lines: int = 0
    branches: int = 0
    covered_branches: int = 0

    def __add__(self, other: Totals) -> Totals:
        return Totals(
            self.statements + other.statements,
            self.covered_lines + other.covered_lines,
            self.branches + other.branches,
            self.covered_branches + other.covered_branches,
        )

    @staticmethod
    def _percent(covered: int, total: int) -> float:
        # coverage.py reports an empty denominator as fully covered.
        return 100.0 * covered / total if total else 100.0

    @property
    def line_percent(self) -> float:
        return self._percent(self.covered_lines, self.statements)

    @property
    def branch_percent(self) -> float:
        return self._percent(self.covered_branches, self.branches)

    @property
    def combined_percent(self) -> float:
        # Same formula coverage.py uses for its TOTAL with branch coverage on.
        return self._percent(self.covered_lines + self.covered_branches, self.statements + self.branches)


@dataclass(frozen=True)
class Thresholds:
    overall: float | None
    critical: float | None
    critical_paths: tuple[str, ...]
    precision: int


# --- configuration -----------------------------------------------------------

def _read_config(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as handle:
            parser.read_file(handle)
    except FileNotFoundError as exc:
        raise GateError(f"{path}: file not found") from exc
    except configparser.Error as exc:
        raise GateError(f"{path}: not a valid config file ({exc})") from exc
    return parser


def _optional_float(parser: configparser.ConfigParser, section: str, key: str, path: Path) -> float | None:
    if not parser.has_option(section, key):
        return None
    raw = parser.get(section, key).strip()
    try:
        value = float(raw)
    except ValueError as exc:
        raise GateError(f"{path}: [{section}] {key} = {raw!r} is not a number") from exc
    if not 0 <= value <= 100:
        raise GateError(f"{path}: [{section}] {key} = {raw} is outside 0-100")
    return value


def load_thresholds(path: Path) -> Thresholds:
    parser = _read_config(path)
    precision = DEFAULT_PRECISION
    if parser.has_option("report", "precision"):
        try:
            precision = int(parser.get("report", "precision"))
        except ValueError as exc:
            raise GateError(f"{path}: [report] precision is not an integer") from exc
    paths = tuple(parser.get(CRITICAL_SECTION, "paths", fallback="").split())
    return Thresholds(
        overall=_optional_float(parser, "report", "fail_under", path),
        critical=_optional_float(parser, CRITICAL_SECTION, "fail_under", path),
        critical_paths=tuple(_normalise(p) for p in paths),
        precision=precision,
    )


# --- coverage data ------------------------------------------------------------

def _normalise(path: str) -> str:
    return path.replace("\\", "/")


def _totals_from_summary(summary: dict) -> Totals:
    return Totals(
        statements=int(summary["num_statements"]),
        covered_lines=int(summary["covered_lines"]),
        branches=int(summary.get("num_branches", 0)),
        covered_branches=int(summary.get("covered_branches", 0)),
    )


def load_file_totals(path: Path) -> dict[str, Totals]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError(f"{path}: file not found") from exc
    except json.JSONDecodeError as exc:
        raise GateError(f"{path}: not valid JSON ({exc})") from exc
    try:
        return {_normalise(name): _totals_from_summary(entry["summary"]) for name, entry in data["files"].items()}
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise GateError(f"{path}: not a coverage.py JSON report (missing {exc})") from exc


def sum_totals(files: dict[str, Totals], prefixes: tuple[str, ...] | None = None) -> tuple[Totals, int]:
    """Sum the files whose path starts with one of ``prefixes`` (all files when None)."""
    total = Totals()
    count = 0
    for name, totals in files.items():
        if prefixes is None or name.startswith(prefixes):
            total += totals
            count += 1
    return total, count


def below(percent: float, threshold: float | None, precision: int) -> bool:
    # Mirrors coverage.py: the percentage is rounded to the report precision first.
    return threshold is not None and round(percent, precision) < threshold


# --- commands -----------------------------------------------------------------

def _fmt(value: float, precision: int) -> str:
    return f"{value:.{precision}f}%"


def _row(scope: str, totals: Totals, threshold: float | None, precision: int) -> str:
    if threshold is None:
        status = "no floor"
    elif below(totals.combined_percent, threshold, precision):
        status = "BELOW FLOOR"
    else:
        status = "ok"
    floor = "—" if threshold is None else _fmt(threshold, precision)
    return (
        f"| {scope} "
        f"| {_fmt(totals.line_percent, precision)} ({totals.covered_lines}/{totals.statements}) "
        f"| {_fmt(totals.branch_percent, precision)} ({totals.covered_branches}/{totals.branches}) "
        f"| {_fmt(totals.combined_percent, precision)} | {floor} | {status} |"
    )


def cmd_report(coverage_json: Path, config: Path) -> int:
    thresholds = load_thresholds(config)
    if not thresholds.critical_paths:
        raise GateError(f"{config}: [{CRITICAL_SECTION}] paths is empty")
    files = load_file_totals(coverage_json)
    overall, _ = sum_totals(files)
    critical, matched = sum_totals(files, thresholds.critical_paths)
    if matched == 0:
        raise GateError(f"no measured file matches [{CRITICAL_SECTION}] paths {list(thresholds.critical_paths)}")

    p = thresholds.precision
    print("### Python coverage (line + branch)")
    print()
    print("| Scope | Lines | Branches | Combined | Floor | Status |")
    print("|---|---|---|---|---|---|")
    print(_row("Overall (`app/`)", overall, thresholds.overall, p))
    scope = ", ".join(f"`{path}`" for path in thresholds.critical_paths)
    print(_row(f"Critical ({scope})", critical, thresholds.critical, p))
    print()
    print("Floors come from `.coveragerc` and only go up. See `docs/testing-and-evaluation.md`.")

    if below(critical.combined_percent, thresholds.critical, p):
        print(
            f"Critical-path coverage {_fmt(critical.combined_percent, p)} is below the floor "
            f"{_fmt(thresholds.critical, p)}.",
            file=sys.stderr,
        )
        return 1
    return 0


def cmd_ratchet(base: Path, config: Path) -> int:
    current = load_thresholds(config)
    if current.overall is None or current.critical is None:
        raise GateError(f"{config}: both [report] fail_under and [{CRITICAL_SECTION}] fail_under must be set")
    if not base.is_file():
        print(f"No base config at {base}; nothing to compare against.")
        return 0
    previous = load_thresholds(base)

    lowered = []
    for label, old, new in (
        ("[report] fail_under", previous.overall, current.overall),
        (f"[{CRITICAL_SECTION}] fail_under", previous.critical, current.critical),
    ):
        if old is not None and new < old:
            lowered.append(f"{label} lowered from {old:g} to {new:g}")
        else:
            print(f"{label}: {'unset' if old is None else f'{old:g}'} -> {new:g} ok")

    if lowered:
        for message in lowered:
            print(f"Coverage threshold {message}. Thresholds only go up; lowering one needs the owner's decision.",
                  file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    report = sub.add_parser("report", help="print the coverage summary and enforce the critical-path floor")
    report.add_argument("coverage_json", type=Path)
    report.add_argument("--config", type=Path, default=DEFAULT_CONFIG)

    ratchet = sub.add_parser("ratchet", help="fail if a threshold is lower than in the base config")
    ratchet.add_argument("--base", type=Path, required=True)
    ratchet.add_argument("--config", type=Path, default=DEFAULT_CONFIG)

    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            return cmd_report(args.coverage_json, args.config)
        return cmd_ratchet(args.base, args.config)
    except GateError as exc:
        print(f"coverage_gate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
