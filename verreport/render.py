"""Jinja2 로 정적 HTML 을 만든다. 결과 폴더만 복사하면 서버 없이 열린다."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from . import __version__
from .aggregate import TOOLS, by_module_file, coverage_target_text, group_by
from .model import (COVERAGE_METRICS, TEST_STATUSES, Counter, FileCoverage, LabelCoverage, Report)

ASSETS_DIR = Path(__file__).parent / "assets"


def format_datetime(dt: datetime) -> str:
    """2026-11-27 14:10:00 (UTC+09:00). OS 로캘의 시간대 이름(%Z)은 쓰지 않는다."""
    text = dt.strftime("%Y-%m-%d %H:%M:%S")
    off = dt.utcoffset()
    if off is None:
        return text
    minutes = int(off.total_seconds()) // 60
    sign = "+" if minutes >= 0 else "-"
    return f"{text} (UTC{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d})"


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("verreport", "templates"),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals["version"] = __version__
    env.filters["datetime"] = format_datetime
    env.globals["nav"] = [("index.html", "대시보드")] + [(page, title) for _, title, page in TOOLS]
    return env


def render(report: Report, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = _env()
    written = []

    def write(name: str, template: str, **ctx) -> None:
        html = env.get_template(template).render(report=report, page=name, **ctx)
        (out_dir / name).write_text(html, encoding="utf-8")
        written.append(out_dir / name)

    write("index.html", "dashboard.html")
    for summary in report.summaries:
        page = summary.detail_page
        if summary.key == "gtest" and report.tests is not None:
            write(page, "gtest.html", summary=summary, groups=_test_groups(report))
        elif summary.key == "cppcheck" and report.cppcheck is not None:
            write(page, "cppcheck.html", summary=summary,
                  groups=by_module_file(report.cppcheck.issues, lambda i: i.location),
                  chips=[(sev, sev, n) for sev, n in report.cppcheck.by_severity() if n])
        elif summary.key == "coverage" and report.coverage is not None:
            write(page, "coverage.html", summary=summary, metrics=COVERAGE_METRICS,
                  views=[_coverage_view(lc) for lc in report.coverage.labels],
                  target_text=coverage_target_text(report.coverage))
        elif summary.key == "lizard" and report.lizard is not None:
            fns = report.lizard.functions
            n_bad = sum(f.violated for f in fns)
            write(page, "lizard.html", summary=summary,
                  groups=by_module_file(fns, lambda f: f.location),
                  violations=sorted(report.lizard.violations,
                                    key=lambda f: (-(f.ccn or 0), -(f.length or 0))),
                  chips=[("violation", "위반", n_bad), ("ok", "기준 이내", len(fns) - n_bad)])
        else:
            write(page, "detail_placeholder.html", summary=summary)

    summary_json = out_dir / "summary.json"
    summary_json.write_text(json.dumps(summary_dict(report), ensure_ascii=False, indent=1), encoding="utf-8")
    written.append(summary_json)

    assets_out = out_dir / "assets"
    assets_out.mkdir(exist_ok=True)
    for asset in ASSETS_DIR.iterdir():
        if asset.is_file():
            shutil.copy2(asset, assets_out / asset.name)
    return written


def summary_dict(report: Report) -> dict:
    """CI 가 읽을 요약 (out/summary.json). 대시보드 카드와 같은 내용."""
    return {
        "project": report.build.project,
        "build_id": report.build.build_id,
        "build_time": report.build.build_time.isoformat(),
        "overall": report.overall.value,
        "tools": [{
            "key": s.key, "title": s.title, "status": s.status.value, "note": s.note,
            "metrics": dict(s.metrics),
            **({"grid": {"head": s.grid_head, "rows": [[t for t, _ in row] for row in s.grid_rows]}}
               if s.grid_rows else {}),
        } for s in report.summaries],
        "load_errors": report.load_errors,
        "version": __version__,
    }


@dataclass
class _ModuleView:
    name: str
    files: list[FileCoverage]
    totals: dict[str, Counter]
    unhit: int  # 한 번도 실행되지 않은 함수 수


@dataclass
class _CoverageView:
    lc: LabelCoverage
    modules: list[_ModuleView]
    chips: list[tuple[str, str, int]]


def _coverage_view(lc: LabelCoverage) -> _CoverageView:
    modules = []
    for g in group_by(lc.files, lambda f: f.location.module):
        totals = {attr: sum((getattr(f, attr) for f in g.items), Counter()) for _, _, attr in COVERAGE_METRICS}
        unhit = sum(1 for f in g.items for fn in f.function_list if not fn.hits)
        modules.append(_ModuleView(g.name, g.items, totals, unhit))
    fns = [fn for f in lc.files for fn in f.function_list]
    n_unhit = sum(1 for fn in fns if not fn.hits)
    return _CoverageView(lc, modules, [("unhit", "미실행", n_unhit), ("hit", "실행", len(fns) - n_unhit)])


def _test_groups(report: Report):
    """라벨 → 스위트. 스위트 안에서는 실패 → 스킵 → 성공 순, 그다음 이름순."""
    order = {s: i for i, s in enumerate(TEST_STATUSES)}
    groups = group_by(report.tests.cases, lambda c: c.label, lambda c: c.suite)
    for label in groups:
        for suite in label.children:
            suite.items.sort(key=lambda c: (order.get(c.status, 9), c.name))
    return groups
