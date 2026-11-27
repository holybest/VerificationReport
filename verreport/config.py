"""설정: 임계값, 경로 정규화, 모듈 매핑. `verreport.toml` 로 덮어쓸 수 있다.

예)
    project = "ClaudeClang"
    strip_prefixes = ["/work/"]

    [thresholds]
    ccn_max = 10
    length_max = 80

    [[modules]]          # 위에서부터 처음 맞는 패턴의 모듈 이름을 쓴다 (fnmatch)
    name = "clock"
    patterns = ["src/clock.cpp", "include/childlock/clock.hpp"]

    [coverage.targets.unit]      # 라벨별 목표(%). 지표: line, function, branch, mcdc
    mcdc = 100                   # 목표가 없는 라벨은 측정만 한다
    branch = 100
"""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath


@dataclass
class ModuleRule:
    name: str
    patterns: list[str]


@dataclass
class Config:
    project: str = "Project"
    strip_prefixes: list[str] = field(default_factory=lambda: ["/work/"])
    ccn_max: int = 10
    length_max: int = 80
    modules: list[ModuleRule] = field(default_factory=list)
    coverage_targets: dict[str, dict[str, float]] = field(default_factory=dict)

    # ---- 경로 ----------------------------------------------------------------
    def normalize_path(self, path: str) -> str:
        """도구마다 다른 경로 표기(절대/상대, \\ 와 /)를 소스 루트 기준 상대 경로로 맞춘다."""
        p = path.replace("\\", "/")
        for prefix in self.strip_prefixes:
            pre = prefix.replace("\\", "/")
            if p.startswith(pre):
                p = p[len(pre):]
                break
        while p.startswith("./"):
            p = p[2:]
        return p

    def module_of(self, rel_path: str) -> str:
        """설정의 모듈 규칙을 먼저 보고, 없으면 파일이 있는 디렉터리를 모듈로 쓴다."""
        for rule in self.modules:
            if any(fnmatch.fnmatch(rel_path, pat) for pat in rule.patterns):
                return rule.name
        parent = str(PurePosixPath(rel_path).parent)
        return "(root)" if parent in ("", ".") else parent


def load_config(path: Path | None) -> Config:
    cfg = Config()
    if path is None:
        return cfg
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    cfg.project = data.get("project", cfg.project)
    cfg.strip_prefixes = list(data.get("strip_prefixes", cfg.strip_prefixes))
    th = data.get("thresholds", {})
    cfg.ccn_max = int(th.get("ccn_max", cfg.ccn_max))
    cfg.length_max = int(th.get("length_max", cfg.length_max))
    cfg.modules = [ModuleRule(m["name"], list(m["patterns"])) for m in data.get("modules", [])]
    targets = data.get("coverage", {}).get("targets", {})
    for label, metrics in targets.items():
        unknown = set(metrics) - set(COVERAGE_TARGET_KEYS)
        if unknown:
            raise ValueError(f"coverage.targets.{label}: 알 수 없는 지표 {sorted(unknown)} "
                             f"(사용 가능: {', '.join(COVERAGE_TARGET_KEYS)})")
        cfg.coverage_targets[label] = {k: float(v) for k, v in metrics.items()}
    return cfg


COVERAGE_TARGET_KEYS = ("line", "function", "branch", "mcdc")
