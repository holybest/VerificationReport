# ClaudeClang 샘플 산출물

`../ClaudeClang`의 CI 게이트를 `claudeclangbuild` 컨테이너에서 실행해 얻은 결과입니다. 파서 개발과 테스트에 씁니다.

| 폴더 | 기준 | 내용 |
|---|---|---|
| `iter1/` | 커밋 `3e3bbf8` (이터레이션 1 종료, D-014 반영) | 모든 게이트 통과. 테스트 tdd 13 · unit 43 · integration 4 · system 21, 커버리지 tdd/unit/integration, Cppcheck 0건, Lizard 함수 35개 위반 0건 |
| `pre-iter1/` | 이터레이션 1 진행 중 (D-014 이전) | 테스트 tdd 13, 커버리지 tdd, Cppcheck 21건(`missingIncludeSystem` 19, `unusedFunction` 2) |

`iter1/`은 작업 폴더를 건드리지 않도록 별도 로컬 클론에서 `ci/scripts/run_all.sh`로 만들었습니다.

## 파일과 생성 방법
| 파일 | 생성 방법 | CI 표준 여부 |
|---|---|---|
| `<라벨>/junit.xml` | `ci/scripts/test.sh <라벨>` (ctest `--output-junit`) | 표준 |
| `coverage/<라벨>/summary.json` | `ci/scripts/coverage.sh <라벨>` (`llvm-cov export -summary-only`) | 표준 |
| `coverage/<라벨>/coverage.lcov` | `ci/scripts/coverage.sh <라벨>` (`llvm-cov export -format=lcov`) | 표준 |
| `cppcheck.xml` | `ci/scripts/cppcheck.sh` (판정 대상만 남긴 XML) | 표준 |
| `lizard-issues.json` | `ci/scripts/lizard_gate.py --issues` (위반만) | 표준 |
| `lizard.csv` | `python3 -m lizard --csv src include` | **비표준** (CI 추가 제안) |
| `lizard.xml` | `python3 -m lizard --xml src include` | **비표준** |
