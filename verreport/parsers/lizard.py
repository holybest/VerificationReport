"""Lizard 결과 파서. 형식에 따라 담긴 정보가 다르다.

- lizard --csv   : 모든 함수의 NLOC, CCN, token, PARAM, length, 시작/끝 줄  (권장)
                   열: NLOC,CCN,token,PARAM,length,location,file,function,long_name,start,end
- lizard --xml   : 모든 함수의 NCSS(=NLOC), CCN. 함수 라인 수(length)는 없다.
- lizard-issues.json (ClaudeClang lizard_gate.py) : 위반 함수만, 수치는 메시지 문장 안에만 있다.

판정은 CCN > ccn_max 또는 length > length_max (lizard -C/-L 과 같은 '초과' 기준).
"""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import Config
from ..model import CodeLocation, LizardFunction, LizardResult
from . import InputError

XML_ITEM_RE = re.compile(r"^(?P<name>.+) at (?P<file>.+):(?P<line>\d+)$")
ISSUE_CCN_RE = re.compile(r"순환복잡도 (\d+)")
ISSUE_LEN_RE = re.compile(r"함수 라인 수 (\d+)")
WARN_RE = re.compile(r"has (?P<nloc>\d+) NLOC, (?P<ccn>\d+) CCN, \d+ token, \d+ PARAM, (?P<length>\d+) length")


def parse_lizard(path: Path, cfg: Config) -> LizardResult:
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            result = _csv(path, cfg)
        elif suffix == ".xml":
            result = _xml(path, cfg)
        elif suffix == ".json":
            result = _issues(path, cfg)
        else:
            raise InputError(f"{path.name}: 지원하지 않는 Lizard 결과 형식입니다 (csv, xml, json)")
    except (OSError, UnicodeDecodeError, ET.ParseError, json.JSONDecodeError) as e:
        raise InputError(f"{path.name}: Lizard 결과를 읽을 수 없습니다 ({e})") from e

    for f in result.functions:
        if result.source_format != "issues":  # issues 는 파서가 이미 판정했다
            f.ccn_over = f.ccn is not None and f.ccn > cfg.ccn_max
            f.length_over = f.length is not None and f.length > cfg.length_max
    result.functions.sort(key=lambda f: (f.location.module, f.location.path, f.location.line or 0))
    return result


def _loc(cfg: Config, file: str, line: int | None, func: str) -> CodeLocation:
    rel = cfg.normalize_path(file)
    return CodeLocation(cfg.module_of(rel), rel, line, func)


def _csv(path: Path, cfg: Config) -> LizardResult:
    result = LizardResult(cfg.ccn_max, cfg.length_max, "csv")
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 11 or not row[0].strip().isdigit():
                continue  # 헤더 행(일부 lizard 버전) 또는 빈 줄
            nloc, ccn, _tok, _param, length = (int(v) for v in row[:5])
            result.functions.append(LizardFunction(
                location=_loc(cfg, row[6], int(row[9]), row[7]),
                ccn=ccn, nloc=nloc, length=length, end_line=int(row[10]), long_name=row[8]))
    return result


def _xml(path: Path, cfg: Config) -> LizardResult:
    root = ET.parse(path).getroot()
    if root.tag != "cppncss":
        raise InputError(f"{path.name}: Lizard XML(cppncss) 형식이 아닙니다")
    result = LizardResult(cfg.ccn_max, cfg.length_max, "xml", has_length=False)
    for measure in root.findall("measure"):
        if measure.get("type") != "Function":
            continue
        labels = [lb.text for lb in measure.iter("label")]
        for item in measure.findall("item"):
            m = XML_ITEM_RE.match(item.get("name", ""))
            if not m:
                continue
            values = dict(zip(labels, (v.text for v in item.findall("value"))))
            name = m["name"].removesuffix("(...)")
            result.functions.append(LizardFunction(
                location=_loc(cfg, m["file"], int(m["line"]), name),
                ccn=_int(values.get("CCN")), nloc=_int(values.get("NCSS")), long_name=m["name"]))
    return result


def _issues(path: Path, cfg: Config) -> LizardResult:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("issues"), list):
        raise InputError(f"{path.name}: lizard-issues.json 형식이 아닙니다 ({{\"issues\": [...]}})")
    result = LizardResult(cfg.ccn_max, cfg.length_max, "issues", complete=False)
    for issue in data["issues"]:
        msg = str(issue.get("message", ""))
        func, _, detail = msg.partition(": ")
        f = LizardFunction(location=_loc(cfg, str(issue.get("fileName", "")), _int(issue.get("lineStart")), func))
        if m := WARN_RE.search(detail):  # 사유를 못 붙인 경우 lizard 경고 원문이 들어 있다
            f.nloc, f.ccn, f.length = int(m["nloc"]), int(m["ccn"]), int(m["length"])
            f.ccn_over, f.length_over = f.ccn > cfg.ccn_max, f.length > cfg.length_max
        else:
            if m := ISSUE_CCN_RE.search(detail):
                f.ccn, f.ccn_over = int(m[1]), True
            if m := ISSUE_LEN_RE.search(detail):
                f.length, f.length_over = int(m[1]), True
        if not f.violated:  # 수치를 읽지 못해도 게이트가 위반으로 낸 항목이다
            f.flagged = detail or msg
        result.functions.append(f)
    return result


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
