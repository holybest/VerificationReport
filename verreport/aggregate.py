"""도구별 결과를 대시보드 카드(ToolSummary)와 상세 페이지용 계층(모듈 → 파일)으로 정리한다."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Generic, Iterable, TypeVar

from . import charts
from .model import (COVERAGE_METRICS, CodeLocation, CoverageResult, CppcheckResult, LizardResult,
                    Report, Status, TestResult, ToolSummary)

TOOLS = (
    # key,       제목,            상세 페이지
    ("gtest", "Google Test", "gtest.html"),
    ("coverage", "커버리지 (LLVM)", "coverage.html"),
    ("cppcheck", "Cppcheck", "cppcheck.html"),
    ("lizard", "Lizard", "lizard.html"),
)

T = TypeVar("T")

CHARTS = {"gtest": charts.test_chart, "coverage": charts.coverage_chart,
          "cppcheck": charts.cppcheck_chart, "lizard": charts.lizard_chart}


# ---- 계층 묶기 -------------------------------------------------------------------

@dataclass
class Group(Generic[T]):
    """상세 페이지의 접이식 묶음. children 이 있으면 하위 묶음, 없으면 items 를 표로 보인다."""

    name: str
    items: list[T] = field(default_factory=list)
    children: list["Group[T]"] = field(default_factory=list)

    def all_items(self) -> list[T]:
        return self.items + [i for c in self.children for i in c.all_items()]


def group_by(items: Iterable[T], *keys: Callable[[T], str]) -> list[Group[T]]:
    """keys 순서대로 여러 단계로 묶는다. 각 단계는 이름순."""
    items = list(items)
    if not keys:
        return []
    first, rest = keys[0], keys[1:]
    buckets: dict[str, list[T]] = {}
    for it in items:
        buckets.setdefault(first(it), []).append(it)
    groups = []
    for name in sorted(buckets):
        g = Group(name)
        if rest:
            g.children = group_by(buckets[name], *rest)
        else:
            g.items = buckets[name]
        groups.append(g)
    return groups


def by_module_file(items: Iterable[T], loc: Callable[[T], CodeLocation]) -> list[Group[T]]:
    return group_by(items, lambda i: loc(i).module, lambda i: loc(i).path or "(파일 없음)")


# ---- 카드 요약 -------------------------------------------------------------------

def summarize(report: Report) -> list[ToolSummary]:
    makers = {"gtest": _gtest, "coverage": _coverage, "cppcheck": _cppcheck, "lizard": _lizard}
    out = []
    for key, title, page in TOOLS:
        s = ToolSummary(key=key, title=title, status=Status.NO_DATA, detail_page=page)
        data = _data(report, key)
        if key in report.load_errors:
            s.status, s.note = Status.FAIL, f"입력 파일을 읽을 수 없음: {report.load_errors[key]}"
        elif data is not None:
            makers[key](data, s)
            s.chart = CHARTS[key](data)
        else:
            s.note = "입력 파일 없음"
        out.append(s)
    return out


def _data(report: Report, key: str):
    return {"gtest": report.tests, "coverage": report.coverage, "cppcheck": report.cppcheck,
            "lizard": report.lizard}.get(key)


def fmt_pct(v: float | None) -> str:
    return "-" if v is None else f"{v:.1f}"


def _coverage(r: CoverageResult, s: ToolSummary) -> None:
    if not r.labels:
        s.note = "커버리지 데이터 없음"
        return
    s.status = (Status.FAIL if any(not lc.passed for lc in r.labels) else Status.PASS) \
        if r.has_targets else Status.INFO
    s.grid_head = ["라벨"] + [name for _, name, _ in COVERAGE_METRICS]
    for lc in r.labels:
        row = [(lc.label, False)]
        for key, _, attr in COVERAGE_METRICS:
            chk = lc.check_for(key)
            row.append((fmt_pct(getattr(lc, attr).percent), chk is not None and not chk.ok))
        s.grid_rows.append(row)
    s.note = coverage_target_text(r) or "목표 미설정 — 측정만 표시"


METRIC_NAMES = {key: name for key, name, _ in COVERAGE_METRICS}


def coverage_target_text(r: CoverageResult) -> str:
    """예: '목표(%): unit MC/DC 100·분기 100, integration 함수 100'"""
    parts = []
    for lc in r.labels:
        if lc.checks:
            parts.append(lc.label + " " + "·".join(f"{METRIC_NAMES[c.metric]} {c.target:g}" for c in lc.checks))
    return ("목표(%): " + ", ".join(parts)) if parts else ""


def _gtest(r: TestResult, s: ToolSummary) -> None:
    total, failed = r.count(), r.count("failed")
    passed, skipped = r.count("passed"), r.count("skipped")
    if total == 0:
        s.note = "테스트 케이스 없음"
        return
    s.status = Status.FAIL if failed else Status.PASS
    executed = passed + failed
    rate = f"{100.0 * passed / executed:.1f} %" if executed else "-"
    s.metrics = [("전체", str(total)), ("성공", str(passed)), ("실패", str(failed)),
                 ("스킵", str(skipped)), ("성공률", rate), ("실행 시간", f"{r.time_s:.2f} s")]
    s.metrics += [(f"└ {lb}", f"{r.count('passed', lb)} / {r.count(label=lb)}") for lb in r.labels]


def _cppcheck(r: CppcheckResult, s: ToolSummary) -> None:
    s.status = Status.FAIL if r.issues else Status.PASS
    s.metrics = [("지적 합계", str(len(r.issues)))]
    s.metrics += [(sev, str(n)) for sev, n in r.by_severity()]
    if r.version:
        s.note = f"Cppcheck {r.version}"


def _lizard(r: LizardResult, s: ToolSummary) -> None:
    v = r.violations
    s.status = Status.FAIL if v else Status.PASS
    s.metrics = [("위반 함수", str(len(v))),
                 (f"CCN > {r.ccn_max}", str(sum(f.ccn_over for f in v))),
                 (f"라인 수 > {r.length_max}", str(sum(f.length_over for f in v)) if r.has_length else "-")]
    if r.complete:
        s.metrics.insert(0, ("분석 함수", str(len(r.functions))))
        s.metrics += [("최대 CCN", _dash(r.max_of("ccn"))), ("최대 라인 수", _dash(r.max_of("length")))]
    s.note = {"csv": "", "xml": "XML 입력: 함수 라인 수 정보 없음",
              "issues": "위반 목록(lizard-issues.json)만 입력됨"}[r.source_format]


def _dash(v: int | None) -> str:
    return "-" if v is None else str(v)
