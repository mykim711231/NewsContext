# NewsContext
mode: work   <!-- work | study -->
> 경제 뉴스를 수집·온톨로지/KG화해 근거 인용형 심층 리서치 보고서를 만드는 AI Agent.

## 목적 / 범위
- 목표: Crawler → Part A(온톨로지·KG) → Part B(보고서) 파이프라인을 1인 6주 범위로 로컬에서 구현·검증한다.
- Non-goals: 임의 SQL·외부 웹 검색 도구. 자동 공개는 LLM 적대 검증 통과 시에만 수행한다(ADR-015, 실패 시 비공개).

## 스택
| 영역 | 기술 | 선택 이유 |
|---|---|---|
| 정본 저장소 | 로컬 PostgreSQL (`newscontext`, `langgraph` 스키마), psycopg 3 | 2026-11-13 결정. KG도 그래프 테이블로 |
| 수집 | requests + BeautifulSoup (네이버 뉴스) | 2초 지연, 403/429/503 즉시 중단 |
| 오케스트레이션 | LangGraph (설계 단계) | docs/01.설계/04-agent-runtime-design[설계].md |
| 도구 | uv, pytest, ruff | |

## 명령어
```bash
uv sync --group migrate                          # 의존성 (migrate 그룹은 MariaDB 이관용)
uv run pytest -q                                 # 테스트
uv run ruff check .                              # 린트
uv run python -m src.db.create_tables            # articles 생성(데이터 보존)
uv run python -m src.crawler.load_news --oid 015 --base-date 20261020
uv run python -m src.db.migrate_mariadb_to_postgres --dry-run   # 이관 완료, 재실행 안전(ON CONFLICT)
```
턴 종료 전 자동 검증: `.claude/verify.json` (ruff + pytest)

## 구조 (코드에서 안 보이는 것만)
- `README.md`: 단계명·상태값 정본. 충돌하면 README가 우선.
- `docs/`: 설계 문서. `archive/`는 읽지 않는다.
- `docs/02.기획_계획/01-통합-기획서[기획].md`: README+설계서2 통합 요약본. 정본 아님([신규 제안] 포함), 전체 흐름 파악용.
- `src/db/postgres.py`: PG* 환경변수로 접속, 비밀번호 기본값 없음.

## 컨벤션 · 결정
- 정본 규칙·결정은 README와 docs/04.결정_감사/01-implementation-decisions[결정기록].md.
- 커밋 작성자·원격 계정은 AGENTS.md(`mykim711231`)를 따른다.

## 함정 / 제약
- `.env`, `.env.example`은 읽지도 고치지도 않는다.
- PostgreSQL은 Docker(`newscontext-pg`, 볼륨 `newscontext-pgdata`, 127.0.0.1:5432)로 실행. 접속 정보는 gitignore된 `.env`(2026-12-07 정리). `.env.local`은 이전 호환용으로 보존.
- Windows 콘솔(cp949)에서 이모지 출력이 깨지므로 `PYTHONUTF8=1`로 실행.
- `create_tables --reset`은 `--confirm articles`와 (행이 있으면) `--force-nonempty` 필요.

## 현재 단계
- 지금: MariaDB → PostgreSQL 이관 완료(articles 484,297건, 건수·길이 합계 일치). 원본 MariaDB는 유지 중.
- 다음: README §10 등 MariaDB 문서 갱신 → 크롤러 PostgreSQL 쓰기 실검증 → 기사 버전/해시 스키마.
