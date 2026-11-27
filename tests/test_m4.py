"""M4: 대시보드 차트(인라인 SVG)."""

import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from verreport import charts
from verreport.cli import main
from verreport.config import Config, load_config
from verreport.discover import discover
from verreport.model import (BuildInfo, CodeLocation, CppcheckIssue, CppcheckResult, LizardFunction,
                             LizardResult, TestCase, TestResult)
from verreport.parsers.lizard import parse_lizard
from verreport.pipeline import build_report

ROOT = Path(__file__).resolve().parents[1]
ITER1 = ROOT / "samples" / "claudeclang" / "iter1" / "reports"
TOML = ROOT / "samples" / "claudeclang" / "verreport.toml"
FIX = Path(__file__).parent / "fixtures"
SVG = "{http://www.w3.org/2000/svg}"


def _parse(markup) -> ET.Element:
    """SVG 가 올바른 XML 인지 확인하고 루트를 돌려준다."""
    return ET.fromstring(str(markup).replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1))


def _titles(root) -> list[str]:
    return [t.text for t in root.iter(f"{SVG}title")]


def test_test_chart_segments_and_tooltips():
    r = TestResult([TestCase("unit", "S", "a", "passed"), TestCase("unit", "S", "b", "failed"),
                    TestCase("unit", "S", "c", "skipped"), TestCase("tdd", "S", "d", "passed")])
    root = _parse(charts.test_chart(r))
    tips = _titles(root)
    assert "unit · 실패 1 / 3 (33.3 %)" in tips and "tdd · 성공 1 / 1 (100.0 %)" in tips
    assert "성공 1/1" in root.get("aria-label")
    # 없는 상태는 막대를 그리지 않는다 (tdd 는 성공 막대 하나)
    assert sum(1 for t in tips if t.startswith("tdd")) == 1


def test_coverage_chart_marks_missed_target():
    cfg = load_config(TOML)
    cfg.coverage_targets["tdd"] = {"function": 100.0}
    report = build_report(discover(ITER1), cfg, BuildInfo("P", datetime.now().astimezone()))
    root = _parse(charts.coverage_chart(report.coverage))
    tips = _titles(root)
    assert any(t.startswith("tdd · 함수 91.9 % (34/37) · 목표 100 % 미달") for t in tips)
    assert any("unit · MC/DC 100.0 % (22/22) · 목표 100 % 충족" in t for t in tips)
    assert any(t == "integration · MC/DC 측정 대상 없음" for t in tips)
    assert len([e for e in root.iter() if e.get("class") == "viz-miss"]) == 2  # 칸 1 + 범례 1


def test_cppcheck_chart_empty_and_bars():
    assert "지적 없음" in charts.cppcheck_chart(CppcheckResult())
    loc = CodeLocation("m", "a.cpp", 1)
    r = CppcheckResult(issues=[CppcheckIssue(loc, "style", "x", "m")] * 3 + [CppcheckIssue(loc, "error", "y", "m")])
    root = _parse(charts.cppcheck_chart(r))
    assert _titles(root) == ["error: 1", "style: 3"]  # 심각도 고정 순서, 0건은 생략


def test_lizard_histogram_emphasizes_over_threshold():
    r = parse_lizard(FIX / "lizard_violations.csv", Config())
    root = _parse(charts.lizard_chart(r))
    tips = _titles(root)
    assert "CCN >10: 함수 2개 (기준 초과)" in tips
    over = [e for e in root.iter(f"{SVG}path") if "viz-critical" in e.get("class", "")]
    assert len(over) == 1


def test_ccn_buckets_follow_threshold():
    assert [b[0] for b in charts._ccn_buckets(10)] == ["1–2", "3–5", "6–10", ">10"]
    assert [b[0] for b in charts._ccn_buckets(15)] == ["1–3", "4–7", "8–15", ">15"]
    assert [b[0] for b in charts._ccn_buckets(1)] == ["1", ">1"]


def test_lizard_issues_only_chart():
    r = LizardResult(complete=False, source_format="issues", functions=[
        LizardFunction(CodeLocation("m", "a", 1, "f"), ccn=12, ccn_over=True)])
    root = _parse(charts.lizard_chart(r))
    assert _titles(root) == ["CCN > 10: 1"]  # 0 인 '라인 > 80' 은 막대 없음
    assert "위반 없음" in charts.lizard_chart(LizardResult(complete=False))


def test_text_is_escaped():
    r = TestResult([TestCase("<b>&", "S", "a", "passed")])
    s = str(charts.test_chart(r))
    assert "<b>&" not in s and "&lt;b&gt;&amp;" in s
    _parse(s)


def test_dashboard_has_four_charts(tmp_path):
    out = tmp_path / "out"
    assert main(["--reports-dir", str(ITER1), "-o", str(out), "--config", str(TOML)]) == 0
    html = (out / "index.html").read_text(encoding="utf-8")
    assert html.count('<svg class="viz"') == 3      # 테스트, 커버리지, Lizard
    assert html.count('class="viz-empty">지적 없음') == 1  # Cppcheck 0건은 빈 상태


def test_dashboard_without_inputs_shows_empty_states(tmp_path):
    out = tmp_path / "out"
    assert main(["--reports-dir", str(tmp_path / "none"), "-o", str(out)]) == 0
    html = (out / "index.html").read_text(encoding="utf-8")
    assert html.count('class="viz-empty">데이터 없음') == 4
