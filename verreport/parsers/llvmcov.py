"""LLVM 커버리지(llvm-cov export) 파서.

라벨(tdd/unit/integration …)마다 두 파일을 읽는다.
- summary.json  (`llvm-cov export -summary-only`): 파일별·전체 라인/함수/분기/MC/DC/영역 수치. 합계의 기준.
- coverage.lcov (`llvm-cov export -format=lcov`): 함수별 호출 수(FN/FNDA)와 줄별 실행 횟수(DA).

lcov 의 함수 이름은 맹글링되어 있다. Lizard CSV 가 있으면 함수 시작 줄을 Lizard 함수 범위에 맞춰
이름과 끝 줄을 얻고(함수별 라인 커버리지도 계산), 없으면 간이 디맹글러를 쓴다.
summary.json 이 없으면 파일 수치를 lcov 로 계산한다(MC/DC 는 알 수 없음).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from ..demangle import demangle
from ..model import (CodeLocation, CoverageInput, CoverageResult, Counter, FileCoverage,
                     FunctionCoverage, LabelCoverage, LizardResult, TargetCheck, COVERAGE_METRICS)
from . import InputError

_COUNTERS = {"lines": "lines", "functions": "functions", "branches": "branches",
             "mcdc": "mcdc", "regions": "regions"}


def parse_coverage(inputs: dict[str, CoverageInput], cfg: Config,
                   lizard: LizardResult | None = None) -> CoverageResult:
    ranges = _lizard_ranges(lizard)
    result = CoverageResult(names_from_lizard=bool(ranges))
    for label, ci in inputs.items():
        result.labels.append(_label(label, ci, cfg, ranges))
    return result


# ---- 라벨 하나 -------------------------------------------------------------------

def _label(label: str, ci: CoverageInput, cfg: Config, ranges) -> LabelCoverage:
    lc = LabelCoverage(label)
    files: dict[str, FileCoverage] = {}

    if ci.summary:
        data = _load_summary(ci.summary)
        for f in data.get("files", []):
            rel = cfg.normalize_path(f.get("filename", ""))
            fc = FileCoverage(CodeLocation(cfg.module_of(rel), rel))
            _fill(fc, f.get("summary", {}))
            files[rel] = fc
        _fill(lc, data.get("totals", {}))

    if ci.lcov:
        for rec in _read_lcov(ci.lcov):
            rel = cfg.normalize_path(rec.source)
            fc = files.get(rel)
            if fc is None:  # summary.json 이 없거나 거기에 없는 파일 → lcov 로 수치 계산
                fc = files[rel] = FileCoverage(CodeLocation(cfg.module_of(rel), rel))
                fc.lines = Counter(len(rec.lines), sum(1 for h in rec.lines.values() if h > 0))
                fc.branches = Counter(rec.brf, rec.brh)
            fc.function_list = _functions(rec, rel, fc.location.module, ranges.get(rel, []))
            if not ci.summary:
                fc.functions = Counter(len(fc.function_list), sum(1 for fn in fc.function_list if fn.hits))

    lc.files = sorted(files.values(), key=lambda f: (f.location.module, f.location.path))
    if not ci.summary:  # 합계도 파일에서 계산
        for attr in _COUNTERS.values():
            total = Counter()
            for f in lc.files:
                total = total + getattr(f, attr)
            setattr(lc, attr, total)

    attr_of = {key: attr for key, _, attr in COVERAGE_METRICS}
    for metric, target in cfg.coverage_targets.get(label, {}).items():
        lc.checks.append(TargetCheck(metric, target, getattr(lc, attr_of[metric]).percent))
    return lc


def _load_summary(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InputError(f"{path.name}: llvm-cov JSON 을 읽을 수 없습니다 ({e})") from e
    if not isinstance(doc, dict) or not str(doc.get("type", "")).startswith("llvm.coverage.json.export") \
            or not doc.get("data"):
        raise InputError(f"{path.name}: llvm-cov export JSON 형식이 아닙니다")
    return doc["data"][0]


def _fill(target, summary: dict) -> None:
    for key, attr in _COUNTERS.items():
        s = summary.get(key)
        if isinstance(s, dict):
            setattr(target, attr, Counter(int(s.get("count", 0)), int(s.get("covered", 0))))


# ---- lcov ------------------------------------------------------------------------

@dataclass
class _LcovRecord:
    source: str
    fn_line: dict[str, int] = field(default_factory=dict)   # 맹글 이름 → 시작 줄
    fn_hits: dict[str, int] = field(default_factory=dict)
    lines: dict[int, int] = field(default_factory=dict)     # 줄 → 실행 횟수
    brf: int = 0
    brh: int = 0


def _read_lcov(path: Path) -> list[_LcovRecord]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"{path.name}: lcov 파일을 읽을 수 없습니다 ({e})") from e
    records: list[_LcovRecord] = []
    rec: _LcovRecord | None = None
    try:
        for raw in text.splitlines():
            line = raw.strip()
            tag, _, val = line.partition(":")
            if tag == "SF":
                rec = _LcovRecord(val)
            elif rec is None:
                continue
            elif tag == "FN":
                ln, _, name = val.partition(",")
                rec.fn_line[name] = int(ln)
            elif tag == "FNDA":
                hits, _, name = val.partition(",")
                rec.fn_hits[name] = rec.fn_hits.get(name, 0) + int(hits)
            elif tag == "DA":
                ln, hits = val.split(",")[:2]
                rec.lines[int(ln)] = rec.lines.get(int(ln), 0) + int(hits)
            elif tag == "BRF":
                rec.brf = int(val)
            elif tag == "BRH":
                rec.brh = int(val)
            elif line == "end_of_record":
                records.append(rec)
                rec = None
    except ValueError as e:
        raise InputError(f"{path.name}: lcov 형식 오류 ({e})") from e
    if not records and text.strip():
        raise InputError(f"{path.name}: lcov 레코드(SF ... end_of_record)가 없습니다")
    return records


def _functions(rec: _LcovRecord, rel: str, module: str, ranges) -> list[FunctionCoverage]:
    """같은 시작 줄의 여러 인스턴스(템플릿, C1/C2 생성자 등)는 하나로 합친다."""
    merged: dict[int, FunctionCoverage] = {}
    for mangled, line in rec.fn_line.items():
        hits = rec.fn_hits.get(mangled, 0)
        if line in merged:
            merged[line].hits += hits
            continue
        name, end = _name_for(mangled, line, ranges)
        fn = FunctionCoverage(CodeLocation(module, rel, line, name), hits, mangled, end)
        if end is not None:
            in_range = [h for ln, h in rec.lines.items() if line <= ln <= end]
            fn.lines = Counter(len(in_range), sum(1 for h in in_range if h > 0))
        merged[line] = fn
    return sorted(merged.values(), key=lambda f: f.location.line or 0)


def _name_for(mangled: str, line: int, ranges) -> tuple[str, int | None]:
    exact = [r for r in ranges if r[0] == line]
    inside = sorted((r for r in ranges if r[0] <= line <= r[1]), key=lambda r: r[1] - r[0])
    hit = (exact or inside or [None])[0]
    if hit:
        return hit[2], hit[1]
    return demangle(mangled) or mangled, None


def _lizard_ranges(lizard: LizardResult | None) -> dict[str, list[tuple[int, int, str]]]:
    """파일 → [(시작 줄, 끝 줄, 함수 이름)]. 끝 줄이 있는 입력(CSV)일 때만."""
    out: dict[str, list[tuple[int, int, str]]] = {}
    if lizard is None:
        return out
    for f in lizard.functions:
        if f.location.line is not None and f.end_line is not None:
            out.setdefault(f.location.path, []).append((f.location.line, f.end_line, f.location.function))
    return out
