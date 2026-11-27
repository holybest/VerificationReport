"""보고서 디렉터리에서 도구별 입력 파일을 찾는다.

기본 배치는 ClaudeClang CI(`build/reports/`)를 따른다.
    <label>/junit.xml                  ctest --output-junit (gtest 케이스 단위)
    coverage/<label>/summary.json      llvm-cov export -summary-only
    coverage/<label>/coverage.lcov     llvm-cov export -format=lcov
    cppcheck.xml                       cppcheck --xml
    lizard.csv | lizard.xml | lizard-issues.json   (앞의 것일수록 정보가 많다)
"""

from __future__ import annotations

from pathlib import Path

from .model import CoverageInput, InputFiles

LIZARD_CANDIDATES = ("lizard.csv", "lizard.xml", "lizard-issues.json")


def discover(reports_dir: Path) -> InputFiles:
    found = InputFiles()
    if not reports_dir.is_dir():
        return found

    for junit in sorted(reports_dir.glob("*/junit.xml")):
        found.junit[junit.parent.name] = junit

    cov_root = reports_dir / "coverage"
    if cov_root.is_dir():
        for d in sorted(p for p in cov_root.iterdir() if p.is_dir()):
            ci = CoverageInput(
                summary=_existing(d / "summary.json"),
                lcov=_existing(d / "coverage.lcov"),
            )
            if ci.summary or ci.lcov:
                found.coverage[d.name] = ci

    found.cppcheck = _existing(reports_dir / "cppcheck.xml")
    found.lizard = next((p for n in LIZARD_CANDIDATES if (p := reports_dir / n).is_file()), None)
    return found


def _existing(p: Path) -> Path | None:
    return p if p.is_file() else None
