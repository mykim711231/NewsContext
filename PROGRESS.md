# NewsContext 진행 상태 (다른 PC 인수인계)

- 작성일: 2026-12-08
- 저장소: `D:\_GIT_PWA\NewsContext`
- 원격: `https://github.com/mykim711231/NewsContext.git` (계정 `mykim711231`)
- 브랜치: `main`
- 최신 커밋: `git log --oneline -5`로 확인
- Docker: `newscontext-pg` **Up** (PostgreSQL)
- 검증: `ruff` 통과, `pytest` **122 passed** (2026-12-08)

> 이 문서는 2026-12-08 시점의 진행 상태를 기록한다. 이후 변경과 커밋은 `git status`, `git log`로 확인한다.

## 1. 다른 PC에서 시작하기

```powershell
git clone https://github.com/mykim711231/NewsContext.git
cd NewsContext
uv sync
uv run ruff check .
uv run pytest -q --basetemp=.pytest_tmp
uv run newscontext-pilot schemas
```

준비물(저장소에 없음):
- `.env`: PG* 접속값과 선택한 LLM 공급자 키. **읽거나 커밋하지 않는다.**
- `data/`: 표본·실행 산출물(Git 제외). 다른 PC로 이어가려면 필요한 폴더만 별도 복사한다.
- PostgreSQL 데이터: Docker 볼륨 `newscontext-pgdata`(external). 새 PC에는 자동으로 오지 않는다.

## 2. 현재 구현 상태

| 영역 | 상태 | 근거 |
|---|---|---|
| 문서·설계 | 진행 | `README.md`, `AGENTS.md`, `docs/`(18개), ADR 001~009 |
| DB | 컨테이너 가동 | `articles` 484,297건은 문서 기록이며 이번 세션에서 재검증하지 않음 |
| Crawler | 코드 있음, 통합 재검증 전 | `src/crawler/load_news.py` (psycopg) |
| 공통 계약·archive | 시제품 | `contracts.py`, `archive.py` |
| 보고서 파이프라인 | 책임별 분리 완료 | `report_contracts/search/validation/orchestration/render.py` |
| Part A 온톨로지 | 라이브 1회 검토 대기 | `ontology-run-ec8abc24`: 호출 1회, 0 오류, 타입 6·관계 5 |
| Part B 보고서 | 라이브 미검증(새 프롬프트) | 기존 `1826207`·`386460`은 blocked |
| FastAPI·React PWA | 미착수 | `src/api`, `frontend` 없음 |
| Checkpointer·재개 | 미착수 | `langgraph-checkpoint-postgres` 미사용 |
| 백업·복원 | 범위 제외 | `docs/13` 삭제 |
| CI | 문서만 | `.github/workflows` 없음 |
| 임베딩 | 미착수 | `EMBEDDING_ENABLED=false` |

## 3. 프롬프트 상태

- 정본: `src/newscontext/prompts.py` (도메인 중립)
  - 시스템: `# 역할`, `# 규칙`, `# 출력`
  - 사용자: `render_user_prompt`로 `## 한국어 소제목` + `<tag>` 조립
- 파일럿 전용:
  - `run_ontology.py`: `PILOT_QUESTION`, `PILOT_DOMAIN_RULES`
  - `run_report.py`: `PILOT_DOMAIN_RULES`(policy_scope 매핑)
- 가이드: `docs/18-prompt-engineering[가이드].md`
- 실행 기록마다 시스템+사용자 `prompt_hash`가 남는다. 프롬프트 변경 시 이전 실행과 동일 조건이 아니다.

## 4. 최신 실행 결과 (참고)

| 실행 | 상태 | 비고 |
|---|---|---|
| `ontology-run-ec8abc24` | `awaiting_human_review` | 호출 1, 18,188토큰, 11.64초, 오류 0, 타입 6·관계 5 |
| `ontology-run-6cd6a7ab` | `stopped_no_improvement` | excerpt_id 재사용 2건 → excerpt-only 방식으로 수정 |
| `report-runs/1826207dcd29` | `blocked` | 이전 프롬프트, 호출 2, 50,127토큰 |
| `report-runs/386460dc420e` | `blocked` | 이전 프롬프트, 호출 2, 49,402토큰 |

`awaiting_human_review`는 승인·의미 검증 완료가 아니다.

## 5. 핵심 기능 통과 기준

1. 온톨로지: 프로그램 오류 0으로 검토 대기 도달 + 사람이 원문 excerpt 대조
2. 보고서: `awaiting_human_review` + 주요 주장 인용 일치 + 사실/전망/정정 구분 + 상충·한계 표시 + 초안 비공개
3. 둘 다 통과해야 핵심 기능 체크로 본다. 현재 **보고서 검증이 남아 있다.**

## 6. 실행 명령 (예산 상한 준수)

```powershell
# 온톨로지 (호출 ≤3, 예약 ≤250k)
uv run --no-sync python -m newscontext.run_ontology data/pilots/tariff-korea-20250707-20250807-7e26ad34 --env-file .env --live

# 보고서 (호출 ≤3, 예약 ≤250k)
uv run --no-sync python -m newscontext.run_report data/comparisons/raw-vs-web-20261207/stored/input.private.json --env-file .env --live --question "한미 상호관세의 통보·합의·명령·시행 경과와 평가·시장 반응을 회고 분석하라."
```

- 유료 호출은 사용자 승인 후에만 실행한다. 자동 승인·공개는 없다.
- 산출물은 Git 제외 `data/`에 보존된다.

## 7. 다음 우선순위

1. 위 7개 미커밋 변경을 커밋·푸시
2. **보고서 라이브 1회** 검증(새 프롬프트), 오류 코드로 원인 분류
3. 보고서 실패 시: row_id/schema 문제면 구조화 출력 검토, 의미 오류면 후보·피드백 조정
4. DB·Crawler 통합: PostgreSQL 쓰기 실검증 → `article_versions`·해시 스키마 → 그래프/snapshot DDL
5. 이후 FastAPI·PWA·CI

## 8. 로컬 산출물 (Git 제외, 다른 PC로 복사 필요 시)

- `data/pilots/tariff-korea-20250707-20250807-7e26ad34/ontology-run-*`
- `data/report-runs/` (기존 blocked 2건 외 `haiku-*`, `ollama-cloud-*` 등 추가 실행 존재)
- `data/comparisons/` (raw-vs-web, deepseek-web)
- `data/temporal-probes/`, `data/temporal-holdout-20261208/`, `data/temporal-frozen-holdout-20261208/`

일부 산출물은 다른 작업에서 생성되었으며 이 문서에서 상세를 검증하지 않았다.

## 9. 주의

- `.env`, dump, `data/`는 Git에 넣지 않는다. 비밀값을 출력하지 않는다.
- Docker 볼륨은 external이므로 새 PC에서 데이터가 자동 복제되지 않는다.
- 동시에 다른 작업이 파일을 수정할 수 있으므로 커밋 전 `git status`, `git diff`를 확인한다.
- 리뷰·결정에서는 `AGENTS.md`의 "비판적·적대적 검토" 규칙을 따른다.
