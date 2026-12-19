# 개발·데이터 보호·검증

[작업 규칙](../../AGENTS.md)에서 구현, 데이터 작업 또는 검증을 맡을 때 해당 절을 적용한다.

## 1. 구현 원칙

### 1.1 구현 순서와 계약

- 큰 흐름을 작은 기사 표본으로 먼저 연결·구현·보강한다. 모든 정보의 선행 KG, 상세 클래스·DDL·API 확정을 착수 조건으로 삼지 않는다. 기존 안전·근거·버전 원칙은 유지한다.
- Python 3.12 기준, uv·`pyproject.toml`·`uv.lock`으로 의존성을 관리한다. 새 패키지는 필요한 작업 범위에서만 추가한다.
- 파싱·정규화·검증·적재 입력 생성은 순수 함수, HTTP·LLM·DB·파일 저장은 I/O 경계로 분리한다. 시간·난수·클라이언트·설정은 실행 경계에서 주입한다.
- 업무 입력·출력은 명시적 타입과 Pydantic 계약을 쓴다. 체크포인트에는 직렬화 가능한 ID·버전·결과만 두고 연결·클라이언트 객체는 넣지 않는다.
- 기사·원문 버전·계약·주장·근거·snapshot·보고서 버전을 연결하고, 기존 snapshot 입력을 최신 데이터로 조용히 대체하지 않는다. 인용 offset은 정규화 원문의 Python Unicode code point `[start, end)`이며 구간 일치와 의미 지지는 별도 검사다.
- Part B 도구는 고정 snapshot·시간·프로젝트 범위를 프로그램에서 강제하는 읽기 전용 함수다. 임의 SQL·외부 웹 검색·삭제·승인·공개를 Agent 자유 도구로 주지 않는다.

### 1.2 설계와 도구별 참조

| 작업 | 적용 문서 |
|---|---|
| 결정 이력과 절차 | [결정 기록](../04.결정_감사/01-implementation-decisions[결정기록].md) · [시퀀스](../06.다이어그램/01-sequences[다이어그램].md) |
| 수집 이후 처리 | [Part A](../01.설계/01-part-a-planning[설계].md) · [Part B](../01.설계/03-report-output[설계].md) · [실행 구조](../01.설계/04-agent-runtime-design[설계].md) |
| 프롬프트 | [작성 지침](02-prompt-engineering[가이드].md) |
| LangChain·LangGraph | [주의점](03-langchain-langgraph-pitfalls[가이드].md) · [시작 가이드](05-langchain-langgraph-starter.md) |

- LangChain·LangGraph API는 공식 문서와 설치 버전(`uv.lock`)을 확인하고 검증한 조합을 lock으로 고정한다. 기억이나 "최신일 것" 가정을 근거로 쓰지 않는다. Anthropic 엔지니어링 지침도 참조하되 사용자·저장소 규칙과 충돌하면 규칙을 우선한다.
  - [Anthropic Engineering](https://www.anthropic.com/engineering), [Prompt engineering overview](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/overview)

## 2. 소스 구조와 코드 규칙

### 2.1 패키지와 의존 방향

- `src/newscontext/`는 공통 `com/`과 영역 패키지 `ontology/`·`report/`·`verification/`·`temporal/`로 나눈다. 새 코드는 영역 패키지에 두고 기본 실행 경로는 각 영역의 `run.py`로 한다. 기존 검증용 CLI는 [소스 안내](../../src/newscontext/README.md)를 따르며 구 경로 shim은 두지 않는다.
- 의존 방향은 `com → 영역 → 실행 진입점`이다. `com`은 상위 도메인을 import하지 않고, 영역 간 직접 import를 만들지 않는다. 공통 근거 헬퍼는 `com/evidence.py`처럼 `com`에 둔다.
- `com/` 파일에는 접두사를 붙이지 않는다(패키지 경로가 범위를 정한다). 도메인 패키지에서 `llm`·`api`·`utils`처럼 책임이 흐려지는 일반명은 `roles`·`models`처럼 책임명으로 바꾼다. 같은 이름이라도 책임이 같으면(각 패키지 `contracts.py`) 유지한다.
- `templates/`는 비개발자가 키 없이 실행할 수 있는 최소 예제로 유지하고, 프로젝트 전용 도메인·설정을 넣지 않는다.
- 레거시 `review_*`·`checkpointing`은 Phase 3에서 제거 예정이며 새 코드에서 사용하지 않는다.

### 2.2 작성과 변경

- 모듈 분해·파일 책임·docstring 기준은 [코드 규칙](04-code-conventions.md)을 따른다. 새 `class`·`def`에는 한국어 docstring을 쓰고 `contracts → search/validation → orchestration → runtime` 경계를 지킨다.
- docstring은 첫 줄에 한 문장 요약을 쓰고 `입력:`·`출력:`·`예외:`로 인자·반환·예외를 적는다. `설명:` 같은 임의 라벨을 붙이지 않고, 주의사항은 `Notes:`/`참고:`로 분리한다.
- 새 모듈·이동·이름 변경 시 [폴더 구조](../00.메타/02-폴더구조.md), [문서 색인](../index.md), [README §3](../../README.md), [소스 안내](../../src/newscontext/README.md)를 같은 변경에서 갱신한다.
- 테스트는 오프라인 fake caller·합성 입력을 쓰고 실제 LLM·DB·웹 호출을 넣지 않는다. 모듈 이동 후 기존 테스트로 동등성을 확인한다.

## 3. 데이터와 실행 보호

### 3.1 저장과 재개

- 정본은 로컬 PostgreSQL과 파일 archive다. 업무 스키마는 `newscontext`, 체크포인트는 `langgraph`다. 로컬 접속·Docker 값은 `CLAUDE.md`와 `.env`를 따른다.
- 업무 테이블에는 FK를 만들지 않고 PK·고유/일반 인덱스와 프로그램 참조 검증을 쓴다. 검사·저장은 같은 트랜잭션에서 수행하고 삭제·쓰기는 공통 잠금 순서를 따른다.
- 업무 저장과 체크포인트 저장의 자동 원자성을 가정하지 않는다. 실행 토큰·멱등 키·버전 확인으로 재개·중복·늦은 쓰기를 다룬다.

### 3.2 접근·호출·복구

- `.env`, `.env.local`, `.env.example`을 포함한 `.env*`는 읽거나 수정하지 않는다. 사용자가 특정 파일 작업을 명시한 경우에만 그 범위로 수행하고 비밀값은 출력하지 않는다.
- 원문 전문·dump·API 키·DB 비밀번호를 Git·로그·프런트엔드에 노출하지 않는다. 실제 접속 설정을 출력하지 않는다.
- 수집·LLM 호출은 요청 범위·비용·상한을 확인하고 실행한다. 검토·문서 작업을 이유로 실제 크롤링·유료 호출·DB 쓰기를 실행하지 않는다.
- 수집 정책을 확인한 출처만 활성화하고 접근 제한을 우회하지 않는다. 상태 코드별 중단·재시도 규칙이 문서와 다르면 실행 전에 적용 정책을 확인한다.
- 기존 데이터 삭제, reset, DB 복원·덮어쓰기, 볼륨 삭제는 대상·영향·복구 사본을 확인하고 명시적 실행 지시 없이 하지 않는다. `create_tables --reset`의 확인 옵션은 실행 승인을 대신하지 않는다.
- MariaDB 이관을 완료 기록만 보고 재실행하지 않는다. DB dump만으로 파일 archive가 백업됐다고 간주하지 않고 별도 사본·실제 복원 검증과 구분한다.

## 4. 개발·검증 명령

프로젝트 루트에서 실행한다. Windows PowerShell은 필요하면 `$env:PYTHONUTF8='1'`을 설정한다.

```powershell
uv sync
uv run ruff check .
uv run pytest -q --basetemp=.pytest_tmp
uv run newscontext-pilot schemas
```

- 위 명령은 의존성 설치·정적 검사·오프라인 테스트·스키마 출력용이며 DB·수집·LLM 통합 검증을 대체하지 않는다.
- MariaDB 이관 도구가 필요한 작업에서만 `uv sync --group migrate`를 쓴다.
- DB 생성·수집·이관 명령은 `CLAUDE.md`와 해당 모듈 CLI를 확인하고 기본 검증에 넣지 않는다.
- 코드 변경은 관련 검증을 수행하고 통과·실패·미실행 사유를 기록한다. 문서만 바꾸면 링크·정합성과 `git diff --check`를 확인한다.
- 테스트 과정에서 정본 DB·기존 archive를 초기화하지 않는다. 통합 테스트는 격리된 대상을 쓴다.
