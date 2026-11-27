"""테스트 결과(JUnit XML) 파서.

두 형식을 같은 코드로 읽는다.
- ctest `--output-junit`: testcase name/classname 이 "<라벨>.<스위트>.<케이스>" (gtest_discover_tests),
  status 속성 run/fail/notrun/disabled, 실패 시 <failure message=...>, 출력은 <system-out>.
- gtest `--gtest_output=xml`: classname=스위트, name=케이스, file/line 속성, result="skipped",
  실패 시 <failure message=...>본문</failure>.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import Config
from ..model import CodeLocation, TestCase, TestResult
from . import InputError

MAX_OUTPUT = 64 * 1024  # 실패 출력은 케이스당 이 길이까지만 보관 (HTML 크기 제한)


def parse_junit_files(files: dict[str, Path], cfg: Config) -> TestResult:
    result = TestResult()
    for label, path in files.items():
        result.cases.extend(parse_junit(path, label, cfg))
    return result


def parse_junit(path: Path, label: str, cfg: Config) -> list[TestCase]:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as e:
        raise InputError(f"{path.name}: JUnit XML 을 읽을 수 없습니다 ({e})") from e
    if root.tag not in ("testsuites", "testsuite"):
        raise InputError(f"{path.name}: JUnit XML 이 아닙니다 (루트 <{root.tag}>)")
    return [_case(tc, label, cfg) for tc in root.iter("testcase")]


def _case(tc: ET.Element, label: str, cfg: Config) -> TestCase:
    name = tc.get("name", "")
    classname = tc.get("classname", "")
    suite, case = _split_name(name, classname, label)

    failure = tc.find("failure")
    if failure is None:
        failure = tc.find("error")
    skipped = tc.find("skipped")
    status_attr = tc.get("status", "")

    if failure is not None or status_attr == "fail":
        status = "failed"
    elif skipped is not None or status_attr in ("notrun", "disabled") or tc.get("result") == "skipped":
        status = "skipped"
    else:
        status = "passed"

    message, output = "", ""
    if status == "failed":
        message = (failure.get("message", "") if failure is not None else "") or "Failed"
        parts = [failure.text.strip()] if failure is not None and failure.text and failure.text.strip() else []
        sysout = tc.findtext("system-out", "").strip()
        if sysout:
            parts.append(sysout)
        output = "\n\n".join(parts)
        if len(output) > MAX_OUTPUT:
            output = output[:MAX_OUTPUT] + "\n… (잘림)"
    elif status == "skipped":
        message = skipped.get("message", "") if skipped is not None else status_attr

    location = None
    if tc.get("file"):
        rel = cfg.normalize_path(tc.get("file"))
        location = CodeLocation(cfg.module_of(rel), rel, _int(tc.get("line")), f"{suite}.{case}")

    return TestCase(label=label, suite=suite, name=case, status=status,
                    time_s=_float(tc.get("time")), message=message.strip(), output=output,
                    location=location)


def _split_name(name: str, classname: str, label: str) -> tuple[str, str]:
    """(스위트, 케이스). gtest XML 은 classname 이 스위트, ctest 는 name 을 쪼갠다."""
    if classname and classname != name:
        return classname, name
    full = name
    if full.startswith(label + "."):
        full = full[len(label) + 1:]
    suite, dot, case = full.partition(".")
    return (suite, case) if dot else ("(ctest)", full)


def _float(v: str | None) -> float:
    try:
        return float(v) if v else 0.0
    except ValueError:
        return 0.0


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v else None
    except ValueError:
        return None
