"""Cppcheck XML(version 2) 파서.

ClaudeClang 의 cppcheck.xml 은 게이트가 이미 판정 대상(src/, include/)으로 걸러 둔 결과이므로
여기서는 다시 거르지 않는다. 지적의 첫 번째 <location> 을 대표 위치로 쓴다.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import Config
from ..model import CodeLocation, CppcheckIssue, CppcheckResult
from . import InputError

NO_LOCATION_MODULE = "(위치 없음)"


def parse_cppcheck(path: Path, cfg: Config) -> CppcheckResult:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as e:
        raise InputError(f"{path.name}: Cppcheck XML 을 읽을 수 없습니다 ({e})") from e
    if root.tag != "results" or root.get("version") != "2":
        raise InputError(f"{path.name}: Cppcheck XML version 2 형식이 아닙니다 (--xml-version=2 필요)")

    version = (root.find("cppcheck").get("version", "") if root.find("cppcheck") is not None else "")
    result = CppcheckResult(version=version)
    errors = root.find("errors")
    for err in errors if errors is not None else []:
        if err.tag == "error":
            result.issues.append(_issue(err, cfg))
    result.issues.sort(key=lambda i: (i.location.module, i.location.path, i.location.line or 0))
    return result


def _issue(err: ET.Element, cfg: Config) -> CppcheckIssue:
    loc = err.find("location")
    if loc is not None and loc.get("file"):
        rel = cfg.normalize_path(loc.get("file"))
        line = int(loc.get("line")) if (loc.get("line") or "").isdigit() else None
        location = CodeLocation(cfg.module_of(rel), rel, line)
    else:
        location = CodeLocation(NO_LOCATION_MODULE, "", None)
    return CppcheckIssue(
        location=location,
        severity=err.get("severity", "unknown"),
        rule_id=err.get("id", ""),
        message=err.get("msg", ""),
        verbose=err.get("verbose", ""),
        cwe=err.get("cwe", ""),
        inconclusive=err.get("inconclusive") == "true",
    )
