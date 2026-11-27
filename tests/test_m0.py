"""M0: 설정, 입력 탐색, 빌드 일시, 빈 대시보드 렌더링."""

from datetime import timedelta
from pathlib import Path

import pytest

from verreport.cli import main, parse_build_time
from verreport.config import Config, ModuleRule, load_config
from verreport.discover import discover

SAMPLES = Path(__file__).resolve().parents[1] / "samples" / "claudeclang" / "pre-iter1" / "reports"


def test_normalize_path_strips_prefix_and_backslashes():
    cfg = Config(strip_prefixes=["/work/"])
    assert cfg.normalize_path("/work/src/clock.cpp") == "src/clock.cpp"
    assert cfg.normalize_path("include\\childlock\\types.hpp") == "include/childlock/types.hpp"
    assert cfg.normalize_path("./src/a.cpp") == "src/a.cpp"


def test_module_of_uses_rules_then_parent_dir():
    cfg = Config(modules=[ModuleRule("clock", ["src/clock.cpp", "include/*/clock.hpp"])])
    assert cfg.module_of("src/clock.cpp") == "clock"
    assert cfg.module_of("include/childlock/clock.hpp") == "clock"
    assert cfg.module_of("src/controller.cpp") == "src"
    assert cfg.module_of("main.cpp") == "(root)"


def test_load_config(tmp_path):
    p = tmp_path / "verreport.toml"
    p.write_text('project = "X"\n[thresholds]\nccn_max = 15\n'
                 '[[modules]]\nname = "m"\npatterns = ["src/*"]\n', encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.project, cfg.ccn_max, cfg.length_max) == ("X", 15, 80)
    assert cfg.modules[0].name == "m"


def test_discover_claudeclang_layout():
    found = discover(SAMPLES)
    assert set(found.junit) == {"tdd"}
    assert found.coverage["tdd"].summary.name == "summary.json"
    assert found.coverage["tdd"].lcov.name == "coverage.lcov"
    assert found.cppcheck.name == "cppcheck.xml"
    assert found.lizard.name == "lizard.csv"  # csv 가 가장 우선


def test_discover_missing_dir_is_empty(tmp_path):
    assert discover(tmp_path / "nope").all_paths() == []


def test_parse_build_time():
    dt = parse_build_time("2026-11-27T05:10:50Z")
    assert dt.utcoffset() == timedelta(0) and dt.hour == 5
    assert parse_build_time(None).tzinfo is not None


@pytest.mark.parametrize("reports", [SAMPLES, Path("does-not-exist")])
def test_cli_renders_dashboard_and_detail_pages(tmp_path, reports):
    out = tmp_path / "out"
    rc = main(["--reports-dir", str(reports), "-o", str(out), "--project", "ClaudeClang",
               "--build-id", "42", "--build-time", "2026-11-27T14:10:00+09:00"])
    assert rc == 0
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "ClaudeClang" in html and "2026-11-27 14:10:00 (UTC+09:00)" in html and "#42" in html
    assert html.count("상세 결과 보기") == 4
    for page in ("gtest.html", "coverage.html", "cppcheck.html", "lizard.html", "assets/style.css"):
        assert (out / page).is_file()


def test_cli_rejects_bad_build_time(tmp_path):
    assert main(["--reports-dir", str(SAMPLES), "-o", str(tmp_path), "--build-time", "yesterday"]) == 2
