# VerificationReport
테스트,정적분석 레포트

Google Test, LLVM 커버리지(`llvm-cov`), Cppcheck, Lizard 결과를 **정적 HTML 대시보드와 도구별 상세 페이지**로 만드는 파이썬 도구(VERReport)입니다. 결과 폴더만 복사하면 서버·인터넷 없이 열립니다.

- **대시보드** (`index.html`): 빌드 일시·번호, 전체 판정, 도구별 카드(차트 + 표 + 「상세 결과 보기」), 입력 파일 목록
- **상세 페이지**: 모듈 → 파일 → 함수(테스트는 라벨 → 스위트 → 케이스) 단위, 검색·필터·접기
- **`summary.json`**: CI가 읽을 수 있는 같은 내용의 요약

## 설치
```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"   # Linux: .venv/bin/python
```
Python 3.11 이상, 의존성은 Jinja2 하나입니다. 배포용은 `pip wheel --no-deps .`로 만든 wheel을 설치합니다.

## 실행
```bash
verreport --reports-dir ../ClaudeClang/build/reports -o out \
          --config samples/claudeclang/verreport.toml \
          --build-id 123 --build-time 2026-11-27T14:10:00+09:00
```

| 옵션 | 설명 |
|---|---|
| `--reports-dir` | 결과 디렉터리. 아래 배치에서 입력 파일을 자동으로 찾습니다 |
| `-o`, `--output` | 출력 디렉터리 (기본 `out`) |
| `--config` | 설정 파일 `verreport.toml` |
| `--project` | 프로젝트 이름 (설정보다 우선) |
| `--build-id` | 빌드 번호 (기본 `$BUILD_NUMBER`) |
| `--build-time` | 빌드 일시, ISO 8601 (기본 `$VERREPORT_BUILD_TIME`, 없으면 현재 시각) |
| `--junit 라벨=경로` | 테스트 결과 XML 추가, 여러 번 지정 가능 (ctest `--output-junit`, gtest `--gtest_output=xml`) |
| `--strict` | 전체 판정이 실패면 종료 코드 1 |

**종료 코드**: `0` 리포트 생성(`--strict`면 판정 통과까지), `1` `--strict`에서 판정 실패, `2` 사용법·설정 오류, 지정한 입력 파일 없음, 출력 실패. 판정이 실패해도 리포트는 항상 만듭니다.

## 입력 (ClaudeClang `build/reports/` 배치)
| 도구 | 파일 |
|---|---|
| Google Test | `<라벨>/junit.xml` (tdd, unit, integration, system …) |
| 커버리지 | `coverage/<라벨>/summary.json` (`llvm-cov export -summary-only`), `coverage/<라벨>/coverage.lcov` (`-format=lcov`) |
| Cppcheck | `cppcheck.xml` (`--xml-version=2`) |
| Lizard | `lizard.csv` → `lizard.xml` → `lizard-issues.json` (앞의 것을 우선) |

없는 입력은 "데이터 없음"으로 표시되고 전체 판정에서 제외됩니다. 읽을 수 없는 입력은 그 도구만 "실패"로 표시하고 나머지는 계속 처리합니다.

### Lizard 입력 형식별 차이
| 형식 | 함수 목록 | CCN | 함수 라인 수 | 비고 |
|---|---|---|---|---|
| `lizard.csv` (권장) | 전체 | O | O | 줄 범위로 커버리지 함수 이름을 매핑 |
| `lizard.xml` | 전체 | O | X | 라인 수 기준은 판정 불가 |
| `lizard-issues.json` | 위반만 | 위반 시 | 위반 시 | ClaudeClang `lizard_gate.py` 출력 |

### 커버리지 함수 이름
lcov의 함수 이름은 맹글링되어 있습니다(`_ZN9childlock11ManualClock6now_msEv`). `lizard.csv`가 있으면 함수 시작 줄을 Lizard 함수 범위에 맞춰 이름(`childlock::ManualClock::now_ms`)과 끝 줄을 얻고, 함수별 라인 커버리지도 계산합니다. 없으면 내장 간이 디맹글러를 쓰고, 해석하지 못하는 이름(템플릿 등)은 원래 이름을 보여줍니다.

## 판정 기준
| 도구 | 실패 조건 |
|---|---|
| Google Test | 실패 케이스 1건 이상 (스킵은 성공률 계산에서 제외) |
| 커버리지 | 설정한 라벨별 목표 미달. 목표가 없으면 "측정"으로 표시하고 판정에서 제외. 측정 대상이 0건인 지표(예: MC/DC 0/0)는 미달로 보지 않음 |
| Cppcheck | 지적 1건 이상, 심각도 무관 (ClaudeClang 게이트와 동일, `missingIncludeSystem`은 게이트가 XML에서 이미 제외 — D-014) |
| Lizard | CCN > `ccn_max`(10) 또는 함수 라인 수 > `length_max`(80)인 함수 1개 이상 |

## 설정 (`verreport.toml`)
```toml
project = "ClaudeClang"
strip_prefixes = ["/work/"]      # 도구 출력의 절대경로 접두어 제거 (컨테이너 경로 등)

[thresholds]                     # Lizard 기준 (초과 시 위반)
ccn_max = 10
length_max = 80

[coverage.targets.unit]          # 라벨별 커버리지 목표(%): line, function, branch, mcdc
mcdc = 100
branch = 100

[coverage.targets.integration]
function = 100

[[modules]]                      # 모듈 규칙 (fnmatch, 위에서부터 처음 맞는 것). 없으면 파일의 상위 디렉터리
name = "clock"
patterns = ["src/clock.cpp", "include/*/clock.hpp"]
```
ClaudeClang 품질 기준(CLAUDE.md 2절)에 맞춘 설정은 `samples/claudeclang/verreport.toml`입니다.

## CI 연동
VERReport는 판정 게이트를 대신하지 않고, 각 게이트가 남긴 결과를 한 화면으로 모읍니다. 게이트 단계들이 끝난 뒤(실패해도) 실행하고, `out/`을 아티팩트로 보관합니다.

**GitHub Actions** (ClaudeClang `ci.yml`의 `Upload reports` 앞):
```yaml
      - name: Verification report
        if: ${{ !cancelled() }}
        run: |
          python3 -m pip install --quiet "verreport @ git+https://github.com/holybest/VerificationReport.git"
          verreport --reports-dir build/reports -o build/reports/html \
                    --config verreport.toml --build-id "${{ github.run_number }}" \
                    --build-time "${{ github.event.head_commit.timestamp }}"
```

**Jenkins** (`post { always { ... } }`, HTML Publisher 플러그인):
```groovy
sh '''
  python3 -m venv .verreport && .verreport/bin/pip install -q "verreport @ git+https://github.com/holybest/VerificationReport.git"
  .verreport/bin/verreport --reports-dir build/reports -o build/reports/html --config verreport.toml
'''
publishHTML(target: [reportDir: 'build/reports/html', reportFiles: 'index.html',
                     reportName: 'Verification Report', keepAll: true, alwaysLinkToLastBuild: true])
```
Jenkins의 기본 CSP는 HTML Publisher 페이지의 스크립트를 막습니다. 이때도 내용은 모두 보이고 검색·필터·탭만 동작하지 않습니다.

`claudeclangbuild` 이미지(Python 3.12)에는 Jinja2가 없으므로 위처럼 pip으로 설치합니다(네트워크 필요). ClaudeClang에서 전체 함수 메트릭과 커버리지 함수 이름을 보려면 Lizard 게이트 다음에 아래 한 줄을 추가합니다(판정에는 영향 없음).
```bash
python3 -m lizard --csv src include > build/reports/lizard.csv
```

## 구조
```
verreport/
  cli.py          명령행, 종료 코드
  discover.py     결과 디렉터리에서 입력 찾기
  parsers/        junit.py · llvmcov.py · cppcheck.py · lizard.py → 공통 모델
  model.py        공통 데이터 모델 (모듈 → 파일 → 함수)
  pipeline.py     파싱 순서와 도구별 오류 격리 (Lizard → 커버리지 함수 이름 매핑)
  aggregate.py    카드 요약·판정, 계층 묶기
  charts.py       카드 차트 (인라인 SVG, 라이트/다크)
  demangle.py     Itanium C++ 간이 디맹글러
  render.py       Jinja2 렌더링, summary.json
  templates/ assets/
samples/claudeclang/   실제 ClaudeClang 산출물 (iter1: 이터레이션 1 종료, pre-iter1: Cppcheck 지적 있음)
tests/                 pytest (fixtures/: 실패·위반 사례)
```

## 테스트
```bash
.venv/Scripts/python -m pytest
```

## 진행 상황
| 단계 | 내용 | 상태 |
|---|---|---|
| M0 | 골격, 공통 모델, CLI, 입력 탐색, 샘플, 빈 대시보드 | 완료 |
| M1 | Google Test, Cppcheck 파서 + 상세 페이지 | 완료 |
| M2 | Lizard 파서 + 상세 페이지 | 완료 |
| M3 | LLVM 커버리지 파서, 함수 이름 매핑, 라벨별 목표 판정 + 상세 페이지 | 완료 |
| M4 | 대시보드 차트 (인라인 SVG), 라이트/다크 | 완료 |
| M5 | `--strict`, `summary.json`, 입력 오류 처리, 패키징, CI 연동 문서 | 완료 |
