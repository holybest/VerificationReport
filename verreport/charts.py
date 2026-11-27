"""대시보드 카드용 인라인 SVG 차트. 외부 라이브러리 없이 서버에서 만들어 오프라인에서도 보인다.

색은 CSS 변수(--viz-*)로만 지정해 라이트/다크 모드가 style.css 한 곳에서 바뀐다.
각 마크에는 <title> 툴팁을 달고, 카드의 표가 같은 값을 숫자로 보여 준다(표 보기).

형태 선택 (dataviz 규칙):
- 테스트: 라벨별 100 % 누적 막대 — 여러 전체(라벨)의 구성 비교, 상태색 + 범례
- 커버리지: 라벨 × 지표 히트맵 — 격자의 크기 비교, 순차 파랑, 목표 미달은 상태 점
- Cppcheck: 심각도별 가로 막대 — 크기 비교, 한 색
- Lizard: CCN 분포 세로 막대 — 기준 초과 구간만 강조색
"""

from __future__ import annotations

from markupsafe import Markup, escape

from .model import (COVERAGE_METRICS, CoverageResult, CppcheckResult, LizardResult, TestResult)

W = 240          # viewBox 너비 (카드 폭에 맞춰 늘어난다)
FONT = 11
GAP = 2          # 맞닿은 마크 사이 표면색 간격

# 순차 파랑 (palette.md) — 0 % → 100 %. 글자색은 칸의 밝기로 정한다.
SEQ_STEPS = ("100", "200", "300", "400", "500", "600", "700")


def _svg(height: int, body: list[str], label: str) -> Markup:
    return Markup(
        f'<svg class="viz" viewBox="0 0 {W} {height}" role="img" aria-label="{escape(label)}" '
        f'preserveAspectRatio="xMinYMin meet">' + "".join(body) + "</svg>")


def _text(x: float, y: float, s: str, cls: str = "viz-ink-2", anchor: str = "start") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{FONT}" '
            f'text-anchor="{anchor}" dominant-baseline="middle">{escape(s)}</text>')


def _legend(items: list[tuple[str, str]], y: float) -> list[str]:
    """[(색 클래스, 이름)] 을 한 줄로. 글자는 텍스트 색, 정체성은 옆의 색 견본이 맡는다."""
    out, x = [], 0.0
    for cls, name in items:
        out.append(f'<rect x="{x:.1f}" y="{y - 4:.1f}" width="8" height="8" rx="2" class="{cls}"/>')
        out.append(_text(x + 12, y, name))
        x += 12 + len(name) * FONT * 0.95 + 12
    return out


def empty_state(message: str) -> Markup:
    return Markup(f'<div class="viz-empty">{escape(message)}</div>')


# ---- 테스트: 라벨별 100 % 누적 막대 --------------------------------------------------

def test_chart(r: TestResult) -> Markup:
    labels = r.labels
    if not labels:
        return empty_state("테스트 없음")
    parts = (("passed", "viz-good", "성공"), ("failed", "viz-critical", "실패"), ("skipped", "viz-warning", "스킵"))
    bar_x, bar_h, row_h = 78, 12, 24
    bar_w = W - bar_x
    body = _legend([(cls, name) for _, cls, name in parts], 6)
    defs = []
    for i, lb in enumerate(labels):
        y = 24 + i * row_h
        total = r.count(label=lb)
        body.append(_text(0, y + bar_h / 2, _clip(lb, 11)))
        clip_id = f"tc{i}"
        defs.append(f'<clipPath id="{clip_id}"><rect x="{bar_x}" y="{y}" width="{bar_w}" '
                    f'height="{bar_h}" rx="4"/></clipPath>')
        segs = [(st, cls, name, r.count(st, lb)) for st, cls, name in parts if r.count(st, lb)]
        x = float(bar_x)
        body.append(f'<g clip-path="url(#{clip_id})">')
        for k, (_, cls, name, n) in enumerate(segs):
            w = bar_w * n / total
            draw_w = w - (GAP if k < len(segs) - 1 else 0)
            body.append(f'<rect x="{x:.1f}" y="{y}" width="{max(draw_w, 1):.1f}" height="{bar_h}" class="{cls}">'
                        f'<title>{escape(lb)} · {name} {n} / {total} ({100 * n / total:.1f} %)</title></rect>')
            x += w
        body.append("</g>")
    height = 24 + len(labels) * row_h - (row_h - bar_h) + 4
    return _svg(height, ["<defs>" + "".join(defs) + "</defs>"] + body,
                "라벨별 테스트 결과 비율: " + ", ".join(
                    f"{lb} 성공 {r.count('passed', lb)}/{r.count(label=lb)}" for lb in labels))


# ---- 커버리지: 라벨 × 지표 히트맵 ----------------------------------------------------

def coverage_chart(r: CoverageResult) -> Markup:
    if not r.labels:
        return empty_state("커버리지 없음")
    label_w, top, cell_h = 74, 16, 26
    cols = len(COVERAGE_METRICS)
    cell_w = (W - label_w) / cols
    body = [_text(label_w + (c + 0.5) * cell_w, 6, name, anchor="middle")
            for c, (_, name, _) in enumerate(COVERAGE_METRICS)]
    any_miss = False
    for i, lc in enumerate(r.labels):
        y = top + i * cell_h
        body.append(_text(0, y + (cell_h - GAP) / 2, _clip(lc.label, 11)))
        for c, (key, name, attr) in enumerate(COVERAGE_METRICS):
            counter = getattr(lc, attr)
            pct = counter.percent
            x = label_w + c * cell_w
            chk = lc.check_for(key)
            miss = chk is not None and not chk.ok
            any_miss |= miss
            if pct is None:
                fill, ink, txt = "viz-na", "viz-ink-2", "-"
            else:
                step = SEQ_STEPS[min(int(pct / 100 * (len(SEQ_STEPS) - 1) + 0.5), len(SEQ_STEPS) - 1)]
                fill = f"viz-seq-{step}"
                ink = "viz-on-dark" if int(step) >= 400 else "viz-on-light"
                txt = f"{pct:.0f}" if pct in (0, 100) else f"{pct:.1f}"
            tip = f"{lc.label} · {name} " + ("측정 대상 없음" if pct is None else
                                             f"{pct:.1f} % ({counter.covered}/{counter.count})")
            if chk is not None:
                tip += f" · 목표 {chk.target:g} % {'충족' if chk.ok else '미달'}"
            body.append(f'<g><title>{escape(tip)}</title>'
                        f'<rect x="{x:.1f}" y="{y}" width="{cell_w - GAP:.1f}" height="{cell_h - GAP}" '
                        f'rx="3" class="{fill}"/>'
                        + _text(x + (cell_w - GAP) / 2, y + (cell_h - GAP) / 2, txt, ink, "middle"))
            if miss:  # 상태 표시: 칸 안쪽의 위험색 테두리 (값 글자를 가리지 않는다)
                body.append(f'<rect x="{x + 1:.1f}" y="{y + 1}" width="{cell_w - GAP - 2:.1f}" '
                            f'height="{cell_h - GAP - 2}" rx="2" class="viz-miss"/>')
            body.append("</g>")
    height = top + len(r.labels) * cell_h
    if any_miss:
        body.append(f'<rect x="1" y="{height + 3}" width="10" height="10" rx="2" class="viz-na"/>'
                    f'<rect x="1" y="{height + 3}" width="10" height="10" rx="2" class="viz-miss"/>')
        body.append(_text(16, height + 8, "목표 미달"))
        height += 16
    return _svg(height + 2, body, "라벨별 커버리지(%) 히트맵")


# ---- Cppcheck: 심각도별 가로 막대 -----------------------------------------------------

def cppcheck_chart(r: CppcheckResult) -> Markup:
    rows = [(sev, n) for sev, n in r.by_severity() if n]
    if not rows:
        return empty_state("지적 없음")
    return _hbars(rows, "심각도별 지적 건수")


def _hbars(rows: list[tuple[str, int]], label: str, emphasis: set[str] = frozenset()) -> Markup:
    label_w, bar_h, row_h = 84, 12, 22
    value_w = 30
    bar_w = W - label_w - value_w
    top = max(n for _, n in rows) or 1
    body = []
    for i, (name, n) in enumerate(rows):
        y = i * row_h + 2
        w = max(bar_w * n / top, 2 if n else 0)
        cls = "viz-critical" if name in emphasis else "viz-series-1"
        body.append(_text(0, y + bar_h / 2, _clip(name, 13)))
        if w:
            body.append(_bar_h(label_w, y, w, bar_h, cls, f"{name}: {n}"))
        body.append(_text(label_w + w + 4, y + bar_h / 2, f"{n:,}", "viz-ink-1"))
    return _svg(len(rows) * row_h, body, label + ": " + ", ".join(f"{a} {b}" for a, b in rows))


def _bar_h(x: float, y: float, w: float, h: float, cls: str, tip: str) -> str:
    """기준선(왼쪽)은 직각, 데이터 끝(오른쪽)은 4px 둥근 가로 막대."""
    r = min(4.0, w / 2, h / 2)
    d = (f"M{x:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} "
         f"V{y + h - r:.1f} Q{x + w:.1f},{y + h:.1f} {x + w - r:.1f},{y + h:.1f} H{x:.1f} Z")
    return f'<path d="{d}" class="{cls}"><title>{escape(tip)}</title></path>'


# ---- Lizard: CCN 분포 -------------------------------------------------------------

def lizard_chart(r: LizardResult) -> Markup:
    if not r.complete:  # 위반 목록만 있으면 분포를 그릴 수 없다 → 위반 종류별 막대
        rows = [(f"CCN > {r.ccn_max}", sum(f.ccn_over for f in r.functions)),
                (f"라인 > {r.length_max}", sum(f.length_over for f in r.functions))]
        if not any(n for _, n in rows):
            return empty_state("위반 없음")
        return _hbars(rows, "위반 종류별 함수 수", emphasis={name for name, _ in rows})
    if not r.functions:
        return empty_state("함수 없음")

    m = r.ccn_max
    edges = _ccn_buckets(m)  # [(이름, lo, hi)]
    counts = [sum(1 for f in r.functions if f.ccn is not None and lo <= f.ccn <= hi) for _, lo, hi in edges]
    top = max(counts) or 1
    base_y, plot_h, label_h = 74, 56, 14
    slot = W / len(edges)
    col_w = min(24.0, slot - 8)
    body = [f'<line x1="0" x2="{W}" y1="{base_y}" y2="{base_y}" class="viz-axis"/>']
    for i, ((name, lo, hi), n) in enumerate(zip(edges, counts)):
        cx = slot * (i + 0.5)
        over = lo > m
        h = plot_h * n / top
        if n:
            body.append(_col(cx - col_w / 2, base_y, col_w, max(h, 2), "viz-critical" if over else "viz-series-1",
                             f"CCN {name}: 함수 {n}개" + (" (기준 초과)" if over else "")))
        body.append(_text(cx, base_y - max(h, 2) - 7, str(n), "viz-ink-1", "middle"))
        body.append(_text(cx, base_y + label_h / 2 + 3, name, anchor="middle"))
    body.append(_text(0, base_y + label_h + 12, f"순환복잡도(CCN) 분포 · 기준 {m} 이하"))
    return _svg(base_y + label_h + 20, body, "CCN 구간별 함수 수: " + ", ".join(
        f"{name} {n}" for (name, _, _), n in zip(edges, counts)))


def _ccn_buckets(m: int) -> list[tuple[str, int, float]]:
    """기준 m 을 경계로 하는 구간. m=10 → 1–2, 3–5, 6–10, >10"""
    a, b = max(1, m // 5), max(2, m // 2)
    raw = [(1, min(a, m)), (a + 1, min(b, m)), (b + 1, m)]  # 기준 이하 구간은 m 을 넘지 않는다
    out = []
    for lo, hi in raw:
        if lo > hi:
            continue
        out.append((str(lo) if lo == hi else f"{lo}–{hi}", lo, hi))
    out.append((f">{m}", m + 1, float("inf")))
    return out


def _col(x: float, base: float, w: float, h: float, cls: str, tip: str) -> str:
    """기준선(아래)은 직각, 위쪽 끝은 4px 둥근 세로 막대."""
    r = min(4.0, w / 2, h / 2)
    y = base - h
    d = (f"M{x:.1f},{base:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
         f"H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{base:.1f} Z")
    return f'<path d="{d}" class="{cls}"><title>{escape(tip)}</title></path>'


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"
