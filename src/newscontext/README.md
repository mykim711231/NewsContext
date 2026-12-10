# newscontext 패키지 — 비개발자용 안내

경제뉴스를 **수집 → 온톨로지/KG(Part A) → 보고서(Part B)** 로 처리하며, 모든 주장에 원문 근거를 붙이는 실험 코드입니다. 이 문서는 코드를 처음 보는 사람이 **어디를 봐야 하는지** 안내합니다.

- Python 3.12, uv·`pyproject.toml`·`uv.lock`
- 정본 규칙: [README.md](../../README.md), [AGENTS.md](../../AGENTS.md), [결정 기록](../../docs/04.결정_감사/01-implementation-decisions[결정기록].md)

## 1. 이 패키지가 하는 일

1. 기사에서 **개념(타입·관계) 후보**를 만들고 검사합니다. (Part A)
2. 고정 항목 8개의 **근거표**를 만들어 인용을 검증합니다. (Part B)
3. 별도의 **검증 역할들**이 서로 반박하며 통과/보류를 판정합니다. (적대 검증)

프로그램 검사는 **형식·구간**만 봅니다. 의미가 맞는지는 적대 검증(LLM 역할 검증)이나 사람이 따로 확인해야 합니다.

## 2. 폴더 지도

| 폴더 | 쉬운 설명 |
|---|---|
| `com/` | 공통 부품: 데이터 계약(`contracts`), 모델 연결(`llm`), 프롬프트(`prompts`), archive, CLI |
| `ontology/` | Part A: 온톨로지 후보 생성·검사·재시도(`pilot`), 실행(`run`) |
| `report/` | Part B: 근거 검색(`search`)·검증(`validation`)·반복(`orchestration`)·렌더(`render`)·실행(`run`) |
| `verification/` | 적대 검증: 판정 집계(`arbiter`), 역할 호출(`roles`), 게이트(`gate`), 기록(`runtime`), 섀도 측정(`run_shadow`), 실제 기사 선별(`holdout`) |
| `temporal/` | 시간 실험(정책 발표·시행 시점 등) |

## 3. 읽는 순서 (비개발자 추천)

1. `com/contracts.py` — 기사·주장·근거의 데이터 모양
2. `ontology/pilot.py` — 후보를 만들고 검사·재시도하는 흐름
3. `report/search.py` → `report/validation.py` → `report/orchestration.py` — 근거 찾기→검사→반복
4. `verification/arbiter.py` → `verification/gate.py` — 역할 판정을 모아 최종 판정
5. `ontology/run.py`/`report/run.py` — 실제 실행 진입점

## 4. 어디를 바꾸면 되나

| 하고 싶은 것 | 보는 곳 |
|---|---|
| 프롬프트 문구 | `com/prompts.py` |
| 모델·provider 설정 | `com/llm.py`, `.env` |
| 근거표 항목·검사 규칙 | `report/contracts.py`, `report/validation.py` |
| 역할 검증 규칙 | `verification/contracts.py`, `verification/roles.py` |
| 최종 판정 규칙 | `verification/arbiter.py` |
| 실행 옵션 | `ontology/run.py`, `report/run.py` |

## 5. 핵심 용어

- **온톨로지**: 이 프로젝트가 뉴스에서 뽑아 쓰는 개념·관계의 정의.
- **근거(excerpt/evidence)**: 기사 원문의 특정 구간. `[start, end)` 문자 위치로 추적합니다.
- **적대 검증**: 여러 역할(범위·인과·인용·양태·중복·red-team)이 서로 반박하는 검사.
- **Arbiter**: 역할 판정을 모아 `verified`/`needs_revision`/`blocked`를 정하는 집계기.
- **shadow**: 실제 공개 없이 판정과 기록만 남기는 시험 모드.
- **verified**: 모든 필수 검사가 PASS이고 red-team 소견이 없을 때만 나오는 상태.

## 6. 실행

```powershell
uv sync
uv run newscontext-pilot schemas
uv run pytest -q --basetemp=.pytest_tmp
uv run ruff check .
```

- 온톨로지: `uv run python -m newscontext.ontology.run <파일럿 폴더> --env-file .env --live`
- 보고서: `uv run python -m newscontext.report.run <sources.json> --question "..." --env-file .env --live`
- 섀도 측정: `uv run python -m newscontext.verification.run_shadow <manifest.json> --env-file .env --live`
- holdout 선별(DB read-only, 모델 호출 없음): `uv run python -m newscontext.verification.holdout --version <버전> --from <YYYYMMDD> --to <YYYYMMDD> --out data/holdout --config configs/holdout-<버전>.json`

실행 구현은 `ontology/run.py`·`report/run.py`·`verification/run_shadow.py`·`verification/holdout.py`에 있습니다.

## 7. 안전·범위 경계

- `.env*`를 암묵적으로 읽지 않습니다. 비밀값은 출력·로그·산출물에 남기지 않습니다.
- 이 패키지의 실험 코드는 외부 웹 검색·임의 SQL·KG 쓰기·삭제·승인·공개를 수행하지 않습니다.
- 모델 호출 실패·예산 초과 시 중간 기록을 남기고 종료합니다. 실패를 통과로 바꾸지 않습니다.
- 기존 DB·archive·파일럿 산출물을 초기화하거나 덮어쓰지 않습니다.

## 8. 테스트

`tests/`는 오프라인 단위 테스트입니다. 실제 LLM·DB·웹 호출을 대체하지 않습니다.

- `test_foundation.py`: 계약·archive 기초
- `test_ontology_pilot.py`: 제안 Loop·예산
- `test_report_pipeline.py`: 구간화·검사·부분 수정
- `test_verification_gate.py`, `test_adversarial_verification.py`: 역할 검증·섀도 집계
- `test_research_checks.py`: 위험 출력·전재·정정 연결 검사
- `test_holdout.py`: holdout 선별·제외·그룹·비공개 번들 해시
