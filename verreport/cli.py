"""명령행 진입점.

    verreport --reports-dir ../ClaudeClang/build/reports -o out --project ClaudeClang

종료 코드: 0 리포트 생성(판정과 무관, --strict 면 판정 통과), 1 --strict 에서 판정 실패,
2 사용법·설정·입력 경로 오류 또는 출력 실패.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import load_config
from .discover import discover
from .model import BuildInfo, Status
from .pipeline import build_report
from .render import render


def parse_build_time(value: str | None) -> datetime:
    """--build-time > 환경변수 VERREPORT_BUILD_TIME > 현재 시각. ISO 8601 형식."""
    raw = value or os.environ.get("VERREPORT_BUILD_TIME")
    if not raw:
        return datetime.now().astimezone()
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.astimezone()


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="verreport", description="Verification 결과 HTML 리포트 생성")
    ap.add_argument("--reports-dir", type=Path, required=True, help="CI 결과 디렉터리 (예: build/reports)")
    ap.add_argument("-o", "--output", type=Path, default=Path("out"), help="HTML 출력 디렉터리")
    ap.add_argument("--config", type=Path, help="verreport.toml")
    ap.add_argument("--project", help="프로젝트 이름 (설정보다 우선)")
    ap.add_argument("--build-id", default=os.environ.get("BUILD_NUMBER"), help="빌드 번호 (기본: $BUILD_NUMBER)")
    ap.add_argument("--build-time", help="빌드 일시, ISO 8601 (기본: $VERREPORT_BUILD_TIME 또는 현재 시각)")
    ap.add_argument("--junit", action="append", default=[], metavar="라벨=경로",
                    help="테스트 결과 XML 추가 (ctest junit 또는 gtest XML). 여러 번 지정 가능")
    ap.add_argument("--strict", action="store_true",
                    help="전체 판정이 실패면 종료 코드 1 (CI 게이트용). 기본은 리포트만 만들고 0")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)

    try:
        cfg = load_config(args.config)
    except (OSError, ValueError) as e:  # tomllib.TOMLDecodeError 는 ValueError
        print(f"설정 파일 오류: {e}", file=sys.stderr)
        return 2
    if args.project:
        cfg.project = args.project
    try:
        build_time = parse_build_time(args.build_time)
    except ValueError:
        print(f"빌드 일시 형식이 잘못되었습니다 (ISO 8601): {args.build_time}", file=sys.stderr)
        return 2

    inputs = discover(args.reports_dir)
    for spec in args.junit:
        label, sep, path = spec.partition("=")
        if not sep or not label or not path:
            print(f"--junit 형식은 라벨=경로 입니다: {spec}", file=sys.stderr)
            return 2
        inputs.junit[label] = Path(path)

    missing = [p for _, p in inputs.all_paths() if not p.is_file()]
    if missing:
        for p in missing:
            print(f"입력 파일이 없습니다: {p}", file=sys.stderr)
        return 2
    if not args.reports_dir.is_dir():
        print(f"[경고] 결과 디렉터리가 없습니다: {args.reports_dir}", file=sys.stderr)
    elif not inputs.all_paths():
        print(f"[경고] 결과 디렉터리에서 입력 파일을 찾지 못했습니다: {args.reports_dir}", file=sys.stderr)

    report = build_report(inputs, cfg, BuildInfo(cfg.project, build_time, args.build_id))
    try:
        render(report, args.output)
    except OSError as e:
        print(f"리포트를 쓸 수 없습니다: {e}", file=sys.stderr)
        return 2

    for key, msg in report.load_errors.items():
        print(f"[경고] {key}: {msg}", file=sys.stderr)
    for s in report.summaries:
        print(f"  {s.status.label:<6} {s.title}" + (f"  ({s.note})" if s.note else ""))
    print(f"전체 판정: {report.overall.label}")
    print(f"입력 파일 {len(inputs.all_paths())}개 → {args.output / 'index.html'}")
    return 1 if args.strict and report.overall is Status.FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
