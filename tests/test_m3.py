"""M3: LLVM 커버리지 파서, 디맹글, Lizard 매핑, 목표 판정, 상세 페이지."""

from datetime import datetime
from pathlib import Path

import pytest

from verreport.cli import main
from verreport.config import Config, load_config
from verreport.demangle import demangle
from verreport.discover import discover
from verreport.model import BuildInfo, CoverageInput, Status
from verreport.parsers import InputError
from verreport.parsers.lizard import parse_lizard
from verreport.parsers.llvmcov import parse_coverage
from verreport.pipeline import build_report

ROOT = Path(__file__).resolve().parents[1]
ITER1 = ROOT / "samples" / "claudeclang" / "iter1" / "reports"
TOML = ROOT / "samples" / "claudeclang" / "verreport.toml"
CFG = Config(strip_prefixes=["/work/"])


def _cov(label):
    d = ITER1 / "coverage" / label
    return CoverageInput(summary=d / "summary.json", lcov=d / "coverage.lcov")


def _file(lc, path):
    return next(f for f in lc.files if f.location.path == path)


# ---- 디맹글 ----------------------------------------------------------------------

@pytest.mark.parametrize("mangled,expected", [
    ("_ZN9childlock11ManualClock6now_msEv", "childlock::ManualClock::now_ms"),
    ("_ZNK9childlock11ManualClock6now_msEv", "childlock::ManualClock::now_ms"),
    ("_ZN9childlock5ClockC2Ev", "childlock::Clock::Clock"),
    ("_ZN9childlock5ClockD0Ev", "childlock::Clock::~Clock"),
    ("_ZN12_GLOBAL__N_14helpEi", "(anonymous namespace)::help"),
    ("_Z3fooi", "foo"),
    ("_ZN9childlockeqERKNS_5StateES2_", "childlock::operator=="),
    ("_ZNSt6vector4sizeEv", "std::vector::size"),
    ("_ZN1aIiE1bEv", None),        # 템플릿 인자 → 지원 안 함
    ("main", None),
    ("_ZN3foo", None),             # 잘린 이름
])
def test_demangle(mangled, expected):
    assert demangle(mangled) == expected


# ---- 파서 ------------------------------------------------------------------------

def test_summary_totals_and_files():
    r = parse_coverage({"unit": _cov("unit")}, CFG)
    lc = r.labels[0]
    assert (lc.lines.count, lc.lines.covered) == (237, 237)
    assert (lc.mcdc.count, lc.mcdc.covered) == (22, 22)
    assert len(lc.files) == 6
    f = _file(lc, "src/clock.cpp")
    assert f.location.module == "src" and f.branches.percent == 100.0
    assert not r.names_from_lizard


def test_function_names_from_lizard_ranges():
    lizard = parse_lizard(ITER1 / "lizard.csv", CFG)
    r = parse_coverage({"tdd": _cov("tdd")}, CFG, lizard)
    assert r.names_from_lizard
    f = _file(r.labels[0], "src/clock.cpp")
    fn = next(x for x in f.function_list if x.location.line == 25)
    assert fn.location.function == "childlock::ManualClock::set_ms"
    assert fn.mangled == "_ZN9childlock11ManualClock6set_msEl"
    assert fn.end_line == 33 and fn.lines is not None and fn.lines.count > 0


def test_function_names_fallback_to_demangle():
    r = parse_coverage({"tdd": _cov("tdd")}, CFG)
    f = _file(r.labels[0], "src/clock.cpp")
    fn = next(x for x in f.function_list if x.location.line == 21)
    assert fn.location.function == "childlock::ManualClock::now_ms"
    assert fn.lines is None and fn.end_line is None


def test_unhit_functions_detected_in_tdd():
    r = parse_coverage({"tdd": _cov("tdd")}, CFG)
    lc = r.labels[0]
    assert (lc.functions.count, lc.functions.covered) == (37, 34)
    unhit = sorted(fn.location.function for f in lc.files for fn in f.function_list if fn.hits == 0)
    assert unhit == ["childlock::Controller::decision", "childlock::DecisionEngine::current",
                     "childlock::to_string"]  # 37 - 34 = 3


def test_lcov_only_computes_counters(tmp_path):
    lcov = tmp_path / "coverage.lcov"
    lcov.write_text("SF:/work/src/a.cpp\nFN:1,_Z1fv\nFN:5,_Z1gv\nFNDA:3,_Z1fv\nFNDA:0,_Z1gv\n"
                    "DA:1,3\nDA:2,3\nDA:5,0\nBRF:2\nBRH:1\nend_of_record\n", encoding="utf-8")
    r = parse_coverage({"x": CoverageInput(lcov=lcov)}, CFG)
    lc = r.labels[0]
    assert (lc.lines.count, lc.lines.covered) == (3, 2)
    assert (lc.functions.count, lc.functions.covered) == (2, 1)
    assert (lc.branches.count, lc.branches.covered) == (2, 1)
    assert lc.mcdc.percent is None
    assert [fn.location.function for fn in lc.files[0].function_list] == ["f", "g"]


def test_instances_on_same_line_are_merged(tmp_path):
    lcov = tmp_path / "coverage.lcov"
    lcov.write_text("SF:src/a.cpp\nFN:3,_ZN1AC1Ev\nFN:3,_ZN1AC2Ev\nFNDA:0,_ZN1AC1Ev\nFNDA:2,_ZN1AC2Ev\n"
                    "end_of_record\n", encoding="utf-8")
    fns = parse_coverage({"x": CoverageInput(lcov=lcov)}, CFG).labels[0].files[0].function_list
    assert len(fns) == 1 and fns[0].hits == 2 and fns[0].location.function == "A::A"


@pytest.mark.parametrize("name,content", [
    ("summary.json", "{bad"), ("summary.json", '{"type": "other", "data": [{}]}'),
    ("coverage.lcov", "garbage only"), ("coverage.lcov", "SF:a\nDA:x,y\nend_of_record\n"),
])
def test_bad_input(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    ci = CoverageInput(summary=p) if name.endswith(".json") else CoverageInput(lcov=p)
    with pytest.raises(InputError):
        parse_coverage({"x": ci}, CFG)


# ---- 목표 판정 --------------------------------------------------------------------

def test_targets_from_toml():
    cfg = load_config(TOML)
    assert cfg.coverage_targets == {"unit": {"mcdc": 100.0, "branch": 100.0},
                                    "integration": {"function": 100.0}}


def test_unknown_target_metric_rejected(tmp_path):
    p = tmp_path / "v.toml"
    p.write_text("[coverage.targets.unit]\nregion = 100\n", encoding="utf-8")
    with pytest.raises(ValueError, match="region"):
        load_config(p)


def _report(cfg):
    return build_report(discover(ITER1), cfg, BuildInfo("P", datetime.now().astimezone()))


def test_iter1_meets_claudeclang_targets():
    report = _report(load_config(TOML))
    s = {x.key: x for x in report.summaries}["coverage"]
    assert s.status is Status.PASS and report.overall is Status.PASS
    assert s.grid_head == ["라벨", "라인", "함수", "분기", "MC/DC"]
    assert [r[0][0] for r in s.grid_rows] == ["integration", "tdd", "unit"]
    assert "unit MC/DC 100·분기 100" in s.note


def test_unmet_target_fails_and_marks_cell():
    cfg = load_config(TOML)
    cfg.coverage_targets["tdd"] = {"function": 100.0}  # tdd 함수 커버리지는 34/37
    report = _report(cfg)
    s = {x.key: x for x in report.summaries}["coverage"]
    assert s.status is Status.FAIL and report.overall is Status.FAIL
    tdd_row = next(r for r in s.grid_rows if r[0][0] == "tdd")
    assert tdd_row[2] == ("91.9", True)
    lc = next(lc for lc in report.coverage.labels if lc.label == "tdd")
    assert not lc.passed and lc.check_for("function").actual == pytest.approx(91.89, abs=0.01)


def test_mcdc_without_conditions_is_not_a_miss():
    cfg = Config(strip_prefixes=["/work/"], coverage_targets={"integration": {"mcdc": 100.0}})
    lc = _report(cfg).coverage.labels[0]  # integration: MC/DC 0/0
    assert lc.label == "integration" and lc.passed


# ---- 렌더링 ----------------------------------------------------------------------

def test_coverage_page_and_dashboard(tmp_path):
    out = tmp_path / "out"
    assert main(["--reports-dir", str(ITER1), "-o", str(out), "--config", str(TOML)]) == 0
    html = (out / "coverage.html").read_text(encoding="utf-8")
    for label in ("tdd", "unit", "integration"):
        assert f'data-tab-panel="cov-{label}"' in html
    assert "childlock::ManualClock::set_ms" in html and "미실행" in html
    assert "Lizard CSV 가 없어" not in html  # CSV 가 있으므로 매핑됨
    index = (out / "index.html").read_text(encoding="utf-8")
    assert '<table class="grid">' in index and "MC/DC" in index


def test_cli_reports_bad_config(tmp_path):
    p = tmp_path / "v.toml"
    p.write_text("not = [valid", encoding="utf-8")
    assert main(["--reports-dir", str(ITER1), "-o", str(tmp_path / "o"), "--config", str(p)]) == 2
