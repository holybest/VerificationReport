"""입력 파일 → 파싱 → 요약까지 리포트 객체를 만든다. 한 도구가 실패해도 나머지는 계속한다."""

from __future__ import annotations

from .aggregate import summarize
from .config import Config
from .model import BuildInfo, InputFiles, Report
from .parsers import InputError
from .parsers.cppcheck import parse_cppcheck
from .parsers.junit import parse_junit_files
from .parsers.lizard import parse_lizard
from .parsers.llvmcov import parse_coverage


def build_report(inputs: InputFiles, cfg: Config, build: BuildInfo) -> Report:
    report = Report(build=build, inputs=inputs)

    if inputs.junit:
        try:
            report.tests = parse_junit_files(inputs.junit, cfg)
        except InputError as e:
            report.load_errors["gtest"] = str(e)
    if inputs.cppcheck:
        try:
            report.cppcheck = parse_cppcheck(inputs.cppcheck, cfg)
        except InputError as e:
            report.load_errors["cppcheck"] = str(e)
    if inputs.lizard:
        try:
            report.lizard = parse_lizard(inputs.lizard, cfg)
        except InputError as e:
            report.load_errors["lizard"] = str(e)
    if inputs.coverage:  # Lizard 다음: 함수 이름 매핑에 Lizard 줄 범위를 쓴다
        try:
            report.coverage = parse_coverage(inputs.coverage, cfg, report.lizard)
        except InputError as e:
            report.load_errors["coverage"] = str(e)

    report.summaries = summarize(report)
    return report
