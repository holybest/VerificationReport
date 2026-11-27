"""M2: Lizard 파서(csv / xml / issues.json), 요약, 상세 페이지."""

from datetime import datetime
from pathlib import Path

import pytest

from verreport.cli import main
from verreport.config import Config
from verreport.discover import discover
from verreport.model import BuildInfo, Status
from verreport.parsers import InputError
from verreport.parsers.lizard import parse_lizard
from verreport.pipeline import build_report

ROOT = Path(__file__).resolve().parents[1]
ITER1 = ROOT / "samples" / "claudeclang" / "iter1" / "reports"
FIX = Path(__file__).parent / "fixtures"
CFG = Config(strip_prefixes=["/work/"])


def _fn(result, name):
    return next(f for f in result.functions if f.location.function == name)


# ---- 파서 ------------------------------------------------------------------------

def test_csv_real_sample_has_all_functions_and_no_violation():
    r = parse_lizard(ITER1 / "lizard.csv", CFG)
    assert r.source_format == "csv" and r.complete and r.has_length
    assert len(r.functions) == 35 and r.violations == []
    f = _fn(r, "childlock::ManualClock::set_ms")
    assert (f.location.path, f.location.line, f.end_line, f.ccn, f.nloc, f.length) == \
        ("src/clock.cpp", 25, 33, 2, 8, 9)
    assert f.long_name.startswith("childlock::ManualClock::set_ms(")


def test_csv_thresholds_are_exclusive_and_header_skipped():
    r = parse_lizard(FIX / "lizard_violations.csv", CFG)
    assert len(r.functions) == 5  # 헤더 행은 건너뛴다
    assert _fn(r, "ns::complex").ccn_over and not _fn(r, "ns::complex").length_over
    long_fn = _fn(r, "ns::long_fn")
    assert long_fn.length_over and not long_fn.ccn_over and long_fn.location.path == "src/b.cpp"
    both = _fn(r, "both")
    assert both.ccn_over and both.length_over
    edge = _fn(r, "edge")  # CCN 10, 라인 80 은 기준 '이하' → 통과
    assert not edge.violated
    assert len(r.violations) == 3


def test_csv_respects_configured_thresholds():
    r = parse_lizard(FIX / "lizard_violations.csv", Config(ccn_max=15, length_max=100))
    assert r.violations == [] and r.ccn_max == 15


def test_xml_has_no_length():
    r = parse_lizard(ITER1 / "lizard.xml", CFG)
    assert r.source_format == "xml" and not r.has_length and r.complete
    assert len(r.functions) == 35
    f = _fn(r, "childlock::ManualClock::set_ms")
    assert (f.location.path, f.location.line, f.ccn, f.length) == ("src/clock.cpp", 25, 2, None)


def test_issues_json_violations_only():
    r = parse_lizard(FIX / "lizard-issues.json", CFG)
    assert r.source_format == "issues" and not r.complete
    assert len(r.violations) == 4
    c = _fn(r, "ns::Engine::complex")
    assert (c.ccn, c.ccn_over, c.length, c.length_over) == (12, True, None, False)
    lf = _fn(r, "ns::long_fn")
    assert (lf.ccn, lf.length) == (11, 90) and lf.ccn_over and lf.length_over
    w = _fn(r, "weird")  # 사유 없이 lizard 경고 원문이 들어온 경우
    assert (w.nloc, w.ccn, w.length) == (82, 3, 95) and w.length_over and not w.ccn_over
    m = _fn(r, "mystery")
    assert m.violated and not m.ccn_over and not m.length_over and m.flagged == "something else"


def test_issues_json_real_sample_is_empty():
    r = parse_lizard(ITER1 / "lizard-issues.json", CFG)
    assert r.functions == []


@pytest.mark.parametrize("name,content", [
    ("lizard.json", "[]"), ("lizard.json", "{bad"), ("lizard.xml", "<foo/>"), ("lizard.txt", "x"),
])
def test_bad_input(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    with pytest.raises(InputError):
        parse_lizard(p, CFG)


# ---- 요약 ------------------------------------------------------------------------

def _summary(inputs):
    report = build_report(inputs, CFG, BuildInfo("P", datetime.now().astimezone()))
    return report, {s.key: s for s in report.summaries}


def test_iter1_sample_all_pass_coverage_measured_only():
    report, s = _summary(discover(ITER1))
    assert set(report.inputs.junit) == {"tdd", "unit", "integration", "system"}
    assert s["gtest"].status is Status.PASS and ("전체", "81") in s["gtest"].metrics
    assert s["cppcheck"].status is Status.PASS and ("지적 합계", "0") in s["cppcheck"].metrics
    assert s["lizard"].status is Status.PASS
    assert ("분석 함수", "35") in s["lizard"].metrics and ("위반 함수", "0") in s["lizard"].metrics
    assert s["coverage"].status is Status.INFO  # 설정에 목표가 없으면 측정만
    assert report.overall is Status.PASS


def test_lizard_violations_fail_summary():
    inputs = discover(Path("nope"))
    inputs.lizard = FIX / "lizard_violations.csv"
    _, s = _summary(inputs)
    lz = s["lizard"]
    assert lz.status is Status.FAIL
    assert ("위반 함수", "3") in lz.metrics and ("CCN > 10", "2") in lz.metrics
    assert ("라인 수 > 80", "2") in lz.metrics and ("최대 CCN", "12") in lz.metrics


def test_lizard_issues_summary_hides_totals():
    inputs = discover(Path("nope"))
    inputs.lizard = FIX / "lizard-issues.json"
    _, s = _summary(inputs)
    names = [n for n, _ in s["lizard"].metrics]
    assert "분석 함수" not in names and "최대 CCN" not in names
    assert "위반 목록" in s["lizard"].note


# ---- 렌더링 ----------------------------------------------------------------------

def _render(tmp_path, lizard_file):
    reports = tmp_path / "reports"
    reports.mkdir()
    name = "lizard-issues.json" if lizard_file.suffix == ".json" else "lizard" + lizard_file.suffix
    (reports / name).write_bytes(lizard_file.read_bytes())
    out = tmp_path / "out"
    assert main(["--reports-dir", str(reports), "-o", str(out)]) == 0
    return (out / "lizard.html").read_text(encoding="utf-8")


def test_lizard_page_csv(tmp_path):
    html = _render(tmp_path, FIX / "lizard_violations.csv")
    assert "위반 함수 3건" in html and "전체 함수 5개" in html
    assert html.count('data-kind="violation"') == 3 + 3  # 위반 표 + 전체 목록
    assert 'class="num over">12<' in html


def test_lizard_page_issues_only(tmp_path):
    html = _render(tmp_path, FIX / "lizard-issues.json")
    assert "위반 함수 4건" in html and "전체 함수" not in html
    assert "something else" in html


def test_iter1_full_render(tmp_path):
    out = tmp_path / "out"
    assert main(["--reports-dir", str(ITER1), "-o", str(out)]) == 0
    html = (out / "lizard.html").read_text(encoding="utf-8")
    assert "기준을 넘는 함수가 없습니다" in html and "전체 함수 35개" in html
