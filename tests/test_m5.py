"""M5: CI 연동(종료 코드, summary.json), 입력 오류 처리."""

import json
import shutil
from pathlib import Path

from verreport.cli import main

ROOT = Path(__file__).resolve().parents[1]
ITER1 = ROOT / "samples" / "claudeclang" / "iter1" / "reports"
PRE = ROOT / "samples" / "claudeclang" / "pre-iter1" / "reports"
TOML = ROOT / "samples" / "claudeclang" / "verreport.toml"


def _run(tmp_path, *extra, reports=ITER1):
    out = tmp_path / "out"
    rc = main(["--reports-dir", str(reports), "-o", str(out), "--config", str(TOML), *extra])
    return rc, out


def test_strict_passes_when_all_pass(tmp_path):
    rc, out = _run(tmp_path, "--strict")
    assert rc == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["overall"] == "pass" and s["project"] == "ClaudeClang"
    tools = {t["key"]: t for t in s["tools"]}
    assert tools["gtest"]["metrics"]["전체"] == "81"
    assert tools["coverage"]["grid"]["head"][0] == "라벨"
    assert tools["coverage"]["status"] == "pass"


def test_strict_fails_on_failed_verdict_but_report_is_written(tmp_path):
    rc, out = _run(tmp_path, "--strict", reports=PRE)  # Cppcheck 21건
    assert rc == 1
    assert (out / "index.html").is_file()
    assert json.loads((out / "summary.json").read_text(encoding="utf-8"))["overall"] == "fail"


def test_without_strict_failed_verdict_still_exits_zero(tmp_path):
    rc, _ = _run(tmp_path, reports=PRE)
    assert rc == 0


def test_explicit_junit_missing_is_usage_error(tmp_path):
    rc, out = _run(tmp_path, "--junit", f"unit={tmp_path / 'nope.xml'}")
    assert rc == 2 and not (out / "index.html").exists()


def test_missing_reports_dir_warns_and_renders(tmp_path, capsys):
    rc, out = _run(tmp_path, reports=tmp_path / "none")
    assert rc == 0 and (out / "index.html").is_file()
    assert "결과 디렉터리가 없습니다" in capsys.readouterr().err


def test_empty_reports_dir_warns(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    rc, _ = _run(tmp_path, reports=tmp_path / "empty")
    assert rc == 0 and "입력 파일을 찾지 못했습니다" in capsys.readouterr().err


def test_unwritable_output_is_error(tmp_path):
    blocker = tmp_path / "out"
    blocker.write_text("file, not dir", encoding="utf-8")
    rc = main(["--reports-dir", str(ITER1), "-o", str(blocker)])
    assert rc == 2


def test_corrupt_input_is_reported_and_fails_strict(tmp_path, capsys):
    reports = tmp_path / "reports"
    shutil.copytree(ITER1, reports)
    (reports / "cppcheck.xml").write_text("<results", encoding="utf-8")
    rc, out = _run(tmp_path, "--strict", reports=reports)
    assert rc == 1
    assert "cppcheck" in capsys.readouterr().err
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert "cppcheck" in s["load_errors"]
    assert {t["key"]: t["status"] for t in s["tools"]}["gtest"] == "pass"  # 다른 도구는 정상
