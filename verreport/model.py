"""리포트 공통 데이터 모델.

파서는 도구별 원본 파일을 이 모델로 바꾸고, 렌더러는 이 모델만 읽는다.
코드 위치는 모듈 → 파일 → 함수 계층(CodeLocation)으로 표현한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path


class Status(str, Enum):
    """도구 또는 항목의 판정."""

    PASS = "pass"
    FAIL = "fail"
    NO_DATA = "no_data"  # 입력 파일이 없거나 아직 파싱하지 않음 → 전체 판정에서 제외
    INFO = "info"        # 측정만 하고 판정 기준이 없음 → 전체 판정에서 제외

    @property
    def label(self) -> str:
        return {"pass": "통과", "fail": "실패", "no_data": "데이터 없음", "info": "측정"}[self.value]


@dataclass(frozen=True)
class CodeLocation:
    """소스 코드 위치. path 는 소스 루트 기준 상대 경로(/ 구분)."""

    module: str
    path: str
    line: int | None = None
    function: str | None = None


# ---- 빌드 정보 -------------------------------------------------------------------

@dataclass
class BuildInfo:
    project: str
    build_time: datetime
    build_id: str | None = None


# ---- 입력 파일 -------------------------------------------------------------------

@dataclass
class InputFiles:
    """보고서 디렉터리에서 찾은 도구별 입력 파일. 라벨(tdd/unit/integration 등)별로 나뉜다."""

    junit: dict[str, Path] = field(default_factory=dict)          # 라벨 → junit.xml
    coverage: dict[str, "CoverageInput"] = field(default_factory=dict)  # 라벨 → 커버리지 파일
    cppcheck: Path | None = None
    lizard: Path | None = None                                    # csv > xml > issues.json 순

    def all_paths(self) -> list[tuple[str, Path]]:
        out: list[tuple[str, Path]] = [(f"Google Test ({k})", v) for k, v in self.junit.items()]
        for k, c in self.coverage.items():
            out += [(f"커버리지 ({k})", p) for p in (c.summary, c.lcov) if p]
        if self.cppcheck:
            out.append(("Cppcheck", self.cppcheck))
        if self.lizard:
            out.append(("Lizard", self.lizard))
        return out


@dataclass
class CoverageInput:
    summary: Path | None = None  # llvm-cov export -summary-only (JSON)
    lcov: Path | None = None     # llvm-cov export -format=lcov


# ---- 도구별 결과 (M1~M3 에서 채운다) ------------------------------------------------

@dataclass
class TestCase:
    __test__ = False  # pytest 가 테스트 클래스로 수집하지 않게 한다
    label: str
    suite: str
    name: str
    status: str  # passed / failed / skipped
    time_s: float = 0.0
    message: str = ""                    # 실패/스킵 사유 (한 줄)
    output: str = ""                     # 실패 시 출력 (gtest 로그)
    location: CodeLocation | None = None  # gtest XML 의 file/line 이 있을 때만


TEST_STATUSES = ("failed", "skipped", "passed")  # 표시 순서


@dataclass
class TestResult:
    __test__ = False
    cases: list[TestCase] = field(default_factory=list)

    def count(self, status: str | None = None, label: str | None = None) -> int:
        return sum(1 for c in self.cases
                   if (status is None or c.status == status) and (label is None or c.label == label))

    @property
    def labels(self) -> list[str]:
        return sorted({c.label for c in self.cases})

    @property
    def time_s(self) -> float:
        return sum(c.time_s for c in self.cases)


@dataclass
class Counter:
    count: int = 0
    covered: int = 0

    @property
    def percent(self) -> float | None:
        return None if self.count == 0 else 100.0 * self.covered / self.count


    def __add__(self, other: "Counter") -> "Counter":
        return Counter(self.count + other.count, self.covered + other.covered)


# 커버리지 지표: (key, 표시 이름, FileCoverage/LabelCoverage 속성)
COVERAGE_METRICS = (
    ("line", "라인", "lines"),
    ("function", "함수", "functions"),
    ("branch", "분기", "branches"),
    ("mcdc", "MC/DC", "mcdc"),
)


@dataclass
class FunctionCoverage:
    location: CodeLocation        # function = 표시 이름 (Lizard 매핑 > 디맹글 > 원래 이름)
    hits: int
    mangled: str = ""
    end_line: int | None = None
    lines: Counter | None = None  # 함수 줄 범위를 알 때만 (Lizard CSV)


@dataclass
class FileCoverage:
    location: CodeLocation
    lines: Counter = field(default_factory=Counter)
    functions: Counter = field(default_factory=Counter)
    branches: Counter = field(default_factory=Counter)
    mcdc: Counter = field(default_factory=Counter)
    regions: Counter = field(default_factory=Counter)
    function_list: list[FunctionCoverage] = field(default_factory=list)


@dataclass
class TargetCheck:
    metric: str        # line / function / branch / mcdc
    target: float      # %
    actual: float | None

    @property
    def ok(self) -> bool:
        # 측정 대상이 없으면(예: 조건 2개 이상인 결정식이 없어 MC/DC 0/0) 미달로 보지 않는다.
        return self.actual is None or self.actual + 1e-9 >= self.target


@dataclass
class LabelCoverage:
    label: str
    files: list[FileCoverage] = field(default_factory=list)
    lines: Counter = field(default_factory=Counter)
    functions: Counter = field(default_factory=Counter)
    branches: Counter = field(default_factory=Counter)
    mcdc: Counter = field(default_factory=Counter)
    regions: Counter = field(default_factory=Counter)
    checks: list[TargetCheck] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.ok for c in self.checks)

    def check_for(self, metric: str) -> TargetCheck | None:
        return next((c for c in self.checks if c.metric == metric), None)


@dataclass
class CoverageResult:
    labels: list[LabelCoverage] = field(default_factory=list)
    names_from_lizard: bool = False   # 함수 이름을 Lizard 줄 범위로 매핑했는가

    @property
    def has_targets(self) -> bool:
        return any(lc.checks for lc in self.labels)


@dataclass
class CppcheckIssue:
    location: CodeLocation
    severity: str
    rule_id: str
    message: str
    verbose: str = ""
    cwe: str = ""
    inconclusive: bool = False


SEVERITY_ORDER = ("error", "warning", "style", "performance", "portability", "information")


@dataclass
class CppcheckResult:
    version: str = ""
    issues: list[CppcheckIssue] = field(default_factory=list)

    def by_severity(self) -> list[tuple[str, int]]:
        """고정 순서의 심각도별 건수. 목록에 없는 심각도는 뒤에 붙인다."""
        counts: dict[str, int] = {s: 0 for s in SEVERITY_ORDER}
        for i in self.issues:
            counts[i.severity] = counts.get(i.severity, 0) + 1
        return list(counts.items())

    def by_rule(self) -> list[tuple[str, str, int]]:
        """(규칙 id, 심각도, 건수) 건수 내림차순."""
        counts: dict[tuple[str, str], int] = {}
        for i in self.issues:
            counts[(i.rule_id, i.severity)] = counts.get((i.rule_id, i.severity), 0) + 1
        return sorted(((r, s, n) for (r, s), n in counts.items()), key=lambda t: (-t[2], t[0]))


@dataclass
class LizardFunction:
    """함수 하나의 메트릭. 입력 형식에 따라 일부 값이 없을 수 있다(None)."""

    location: CodeLocation       # function = 짧은 이름 (예: ns::Class::method)
    ccn: int | None = None
    nloc: int | None = None
    length: int | None = None    # 함수 라인 수 (lizard -L 기준)
    end_line: int | None = None
    long_name: str = ""          # 매개변수 포함 이름
    ccn_over: bool = False
    length_over: bool = False
    flagged: str = ""            # 게이트가 위반으로 냈지만 수치를 읽지 못함 → 원문 메시지

    @property
    def violated(self) -> bool:
        return self.ccn_over or self.length_over or bool(self.flagged)


@dataclass
class LizardResult:
    ccn_max: int = 10
    length_max: int = 80
    source_format: str = ""      # csv / xml / issues
    complete: bool = True        # False 면 functions 는 위반 함수만 (issues.json)
    has_length: bool = True      # False 면 함수 라인 수를 알 수 없음 (xml)
    functions: list[LizardFunction] = field(default_factory=list)

    @property
    def violations(self) -> list[LizardFunction]:
        return [f for f in self.functions if f.violated]

    def max_of(self, attr: str) -> int | None:
        vals = [getattr(f, attr) for f in self.functions if getattr(f, attr) is not None]
        return max(vals) if vals else None


# ---- 대시보드 요약 ---------------------------------------------------------------

@dataclass
class ToolSummary:
    """대시보드 카드 하나. metrics 는 표에 그대로 나열한다."""

    key: str
    title: str
    status: Status
    detail_page: str
    metrics: list[tuple[str, str]] = field(default_factory=list)
    note: str = ""
    # 지표가 2차원일 때(커버리지: 라벨 × 지표) metrics 대신 쓰는 표. 셀은 (글자, 기준 미달 여부)
    grid_head: list[str] = field(default_factory=list)
    grid_rows: list[list[tuple[str, bool]]] = field(default_factory=list)
    chart: str = ""  # 인라인 SVG (charts.py, 이스케이프 완료된 Markup)


@dataclass
class Report:
    build: BuildInfo
    inputs: InputFiles
    tests: TestResult | None = None
    coverage: CoverageResult | None = None
    cppcheck: CppcheckResult | None = None
    lizard: LizardResult | None = None
    summaries: list[ToolSummary] = field(default_factory=list)
    load_errors: dict[str, str] = field(default_factory=dict)  # 도구 key → 입력을 읽지 못한 사유

    @property
    def overall(self) -> Status:
        judged = [s.status for s in self.summaries if s.status in (Status.PASS, Status.FAIL)]
        if not judged:
            return Status.NO_DATA
        return Status.FAIL if Status.FAIL in judged else Status.PASS
