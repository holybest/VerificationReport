"""M1: 테스트 결과(JUnit) · Cppcheck 파서, 요약, 상세 페이지."""

from pathlib import Path

import pytest

from verreport.aggregate import by_module_file
from verreport.cli import main
from verreport.config import Config
from verreport.discover import discover
from verreport.model import BuildInfo, Status
from verreport.parsers import InputError
from verreport.parsers.cppcheck import parse_cppcheck
from verreport.parsers.junit import parse_junit
from verreport.pipeline import build_report

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples" / "claudeclang" / "pre-iter1" / "reports"
FIX = Path(__file__).parent / "fixtures"
CFG = Config(strip_prefixes=["/work/"])


def _by_name(cases):
    return {f"{c.suite}.{c.name}": c for c in cases}


# ---- JUnit -----------------------------------------------------------------------

def test_ctest_sample_all_passed():
    cases = parse_junit(SAMPLES / "tdd" / "junit.xml", "tdd", CFG)
    assert len(cases) == 13
    assert all(c.status == "passed" and c.label == "tdd" for c in cases)
    c = _by_name(cases)["TddClock.RejectsMovingBackwards"]  # 라벨 접두어 "tdd." 제거
    assert c.time_s > 0 and c.output == ""


def test_ctest_failed_disabled_and_plain():
    cases = _by_name(parse_junit(FIX / "ctest_mixed.xml", "unit", CFG))
    assert cases["ClockTest.Advances"].status == "passed"
    failed = cases["ClockTest.RejectsNegative"]
    assert failed.status == "failed" and failed.message == "Failed"
    assert "test_clock.cpp:42: Failure" in failed.output
    assert cases["ClockTest.DISABLED_Slow"].status == "skipped"
    assert cases["(ctest).plain_ctest"].status == "passed"


def test_gtest_native_xml():
    cases = _by_name(parse_junit(FIX / "gtest_native.xml", "unit", CFG))
    ok = cases["DecisionEngine.LocksAboveSpeed"]
    assert ok.status == "passed"
    assert ok.location.path == "tests/unit/test_engine.cpp" and ok.location.line == 12
    assert ok.location.module == "tests/unit"
    bad = cases["DecisionEngine.UnlocksWhenStopped"]
    assert bad.status == "failed" and "Actual: false" in bad.output
    skip = cases["DecisionEngine.NeedsHardware"]
    assert skip.status == "skipped" and skip.message == "no hardware"


@pytest.mark.parametrize("content", ["not xml", "<?xml version='1.0'?><foo/>"])
def test_junit_bad_input(tmp_path, content):
    p = tmp_path / "junit.xml"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(InputError):
        parse_junit(p, "x", CFG)


# ---- Cppcheck --------------------------------------------------------------------

def test_cppcheck_sample():
    r = parse_cppcheck(SAMPLES / "cppcheck.xml", CFG)
    assert r.version == "2.13.0"
    assert len(r.issues) == 21
    assert dict(r.by_severity())["information"] == 19 and dict(r.by_severity())["style"] == 2
    assert r.by_rule()[0] == ("missingIncludeSystem", "information", 19)
    unused = [i for i in r.issues if i.rule_id == "unusedFunction"]
    assert all(i.location.path.startswith("src/") and i.location.line for i in unused)


def test_cppcheck_no_location_and_cwe(tmp_path):
    p = tmp_path / "c.xml"
    p.write_text('<?xml version="1.0"?><results version="2"><cppcheck version="2.14"/><errors>'
                 '<error id="nullPointer" severity="error" msg="Null" verbose="Null deref" cwe="476">'
                 '<location file="C:\\proj\\src\\a.cpp" line="7"/></error>'
                 '<error id="toomanyconfigs" severity="information" msg="cfg"/>'
                 '</errors></results>', encoding="utf-8")
    r = parse_cppcheck(p, Config(strip_prefixes=["C:/proj/"]))
    err = next(i for i in r.issues if i.rule_id == "nullPointer")
    assert (err.location.path, err.location.line, err.location.module, err.cwe) == ("src/a.cpp", 7, "src", "476")
    assert next(i for i in r.issues if i.rule_id == "toomanyconfigs").location.module == "(위치 없음)"


def test_cppcheck_rejects_v1(tmp_path):
    p = tmp_path / "c.xml"
    p.write_text('<?xml version="1.0"?><results><error file="a" line="1" id="x" severity="style" msg="m"/></results>',
                 encoding="utf-8")
    with pytest.raises(InputError):
        parse_cppcheck(p, CFG)


# ---- 요약 · 판정 ------------------------------------------------------------------

def _report(inputs):
    from datetime import datetime
    return build_report(inputs, CFG, BuildInfo("P", datetime.now().astimezone()))


def test_sample_summary_and_overall():
    report = _report(discover(SAMPLES))
    s = {x.key: x for x in report.summaries}
    assert s["gtest"].status is Status.PASS
    assert ("전체", "13") in s["gtest"].metrics and ("성공률", "100.0 %") in s["gtest"].metrics
    assert s["cppcheck"].status is Status.FAIL and ("지적 합계", "21") in s["cppcheck"].metrics
    assert s["coverage"].status is Status.INFO and s["lizard"].status is Status.PASS
    assert report.overall is Status.FAIL


def test_failed_test_fails_summary():
    inputs = discover(Path("nope"))
    inputs.junit["unit"] = FIX / "ctest_mixed.xml"
    s = _report(inputs).summaries[0]
    assert s.status is Status.FAIL
    assert ("성공률", "66.7 %") in s.metrics  # 스킵 제외: 성공 2 / 실행 3


def test_bad_input_marks_tool_failed_but_others_continue(tmp_path):
    bad = tmp_path / "junit.xml"
    bad.write_text("garbage", encoding="utf-8")
    inputs = discover(SAMPLES)
    inputs.junit = {"tdd": bad}
    report = _report(inputs)
    assert "gtest" in report.load_errors
    s = {x.key: x for x in report.summaries}
    assert s["gtest"].status is Status.FAIL and "읽을 수 없음" in s["gtest"].note
    assert s["cppcheck"].status is Status.FAIL and s["cppcheck"].metrics  # 다른 도구는 정상 처리


def test_by_module_file_groups():
    r = parse_cppcheck(SAMPLES / "cppcheck.xml", CFG)
    groups = by_module_file(r.issues, lambda i: i.location)
    names = [g.name for g in groups]
    assert names == sorted(names) and "include/childlock" in names
    assert sum(len(g.all_items()) for g in groups) == 21


# ---- 렌더링 ----------------------------------------------------------------------

def test_detail_pages_render(tmp_path):
    out = tmp_path / "out"
    assert main(["--reports-dir", str(SAMPLES), "-o", str(out),
                 "--junit", f"unit={FIX / 'ctest_mixed.xml'}"]) == 0
    gtest = (out / "gtest.html").read_text(encoding="utf-8")
    assert "TddClock" in gtest and "RejectsNegative" in gtest
    assert "test_clock.cpp:42: Failure" in gtest and 'data-status="failed"' in gtest
    cpp = (out / "cppcheck.html").read_text(encoding="utf-8")
    assert "missingIncludeSystem" in cpp and "include/childlock/types.hpp" in cpp
    assert cpp.count("data-row") == 21
    assert (out / "assets" / "app.js").is_file()
    # 특수문자는 이스케이프된다
    assert "&lt;cstdint&gt;" in cpp and "<cstdint>" not in cpp


def test_cli_rejects_bad_junit_spec(tmp_path):
    assert main(["--reports-dir", str(SAMPLES), "-o", str(tmp_path), "--junit", "nolabel"]) == 2
