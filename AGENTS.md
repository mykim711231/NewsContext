# NewsContext 작업 규칙

이 파일은 이 저장소에서 작업하는 AI 에이전트의 공통 지침이다. 사용자 지시를 우선하며, 하위 폴더에 별도 AGENTS.md가 있으면 그 범위도 적용한다.

> 이 저장소는 단독으로 동작한다. 상위 공통 `AGENTS.md`가 없는 환경에서도 아래 규칙을 따른다.

## 목적과 범위

- 경제뉴스를 `Crawler → Part A → Part B`로 처리해 원문 근거를 추적할 수 있는 심층 리서치 보고서를 만든다.
- Part A는 최소 온톨로지·분석 계약과 추출·검증·정합화·KG, ready snapshot을 담당한다. Part B는 고정 snapshot 안에서 근거 탐색·비교·보고서 작성·검토를 하며 KG를 수정하지 않는다.
- MVP는 로컬 PostgreSQL·Worker·FastAPI·React PWA 관리자/조회 환경이다. 온톨로지·보고서는 LLM 적대 검증을 통과할 때만 자동 승인·공개하고(ADR-015), 실패·미확인 시 비공개가 기본이다. 사람 승인 필수 게이트는 두지 않는다.
- 보도·전망·해석을 구분하고, 기사만으로 시장 인과효과·수익률·투자 성과를 입증했다고 표현하지 않는다. 임베딩은 비임베딩 기준선 비교 전까지 기본 비활성이다.
- 업무 단계명·함수명·상태값·범위의 정본은 `README.md`다.

## 시작 절차와 문서 지도

1. 작업 시작 시 이 파일, `CLAUDE.md`, `PROGRESS.md`, 최신 `docs/handoff/*.md`, `git status --short`, 관련 문서를 확인하고 기존 변경을 보존한다.
2. 구현 상태는 실제 소스·검증 결과로 확인한다. 문서 제목의 `[구현]`이나 과거 완료 기록만으로 동작을 보장하지 않는다.
3. 문서 충돌은 근거 위치와 영향으로 알리고, 제안·결정·구현·실측을 구분하며 확인하지 않은 실행 사실은 미확인으로 표시한다.
4. 결정 이력은 `docs/04.결정_감사/01-implementation-decisions[결정기록].md`, Part A는 `docs/01.설계/01-part-a-planning[설계].md`, Part B는 `docs/01.설계/03-report-output[설계].md`, 실행 구조는 `docs/01.설계/04-agent-runtime-design[설계].md`, 시퀀스는 `docs/06.다이어그램/01-sequences[다이어그램].md`를 따른다.
5. 프롬프트는 `docs/05.가이드/02-prompt-engineering[가이드].md`, LangChain·LangGraph는 `docs/05.가이드/03-langchain-langgraph-pitfalls[가이드].md`와 `docs/05.가이드/05-langchain-langgraph-starter.md`, 코드 규칙은 `docs/05.가이드/04-code-conventions.md`를 따른다.
6. `docs/02.기획_계획/01-통합-기획서[기획].md`는 통합 요약이며 README보다 우선하지 않는다. `[신규 제안]`은 확정 요구사항이 아니다. `archive/`는 사용자가 지정할 때만 본다.
7. `PROGRESS.md`는 현재 상태·검증·우선순위의 정본이다. `docs/handoff/*.md`는 세션별 변경·다음 할 일만 짧게 남기고 공통 상태를 반복하지 않는다. 시작 시 최신 handoff를 읽고, 종료 시 PROGRESS를 먼저 갱신한 뒤 handoff를 쓴다. 충돌하면 PROGRESS를 우선한다.
8. handoff에는 비밀값·기사 원문·프롬프트 원문을 넣지 않고 경로·실행 ID·결정 요약만 쓴다. 이전 handoff는 이력으로만 본다.

## 구현 원칙

- 큰 흐름을 작은 기사 표본으로 먼저 연결·구현·보강한다. 모든 정보의 선행 KG, 상세 클래스·DDL·API 확정을 착수 조건으로 삼지 않는다. 기존 안전·근거·버전 원칙은 유지한다.
- Python 3.12 기준, uv·`pyproject.toml`·`uv.lock`으로 의존성을 관리한다. 새 패키지는 필요한 작업 범위에서만 추가한다.
- 파싱·정규화·검증·적재 입력 생성은 순수 함수, HTTP·LLM·DB·파일 저장은 I/O 경계로 분리한다. 시간·난수·클라이언트·설정은 실행 경계에서 주입한다.
- 업무 입력·출력은 명시적 타입과 Pydantic 계약을 쓴다. 체크포인트에는 직렬화 가능한 ID·버전·결과만 두고 연결·클라이언트 객체는 넣지 않는다.
- LangChain·LangGraph API는 공식 문서와 설치 버전(`uv.lock`)을 확인하고 검증한 조합을 lock으로 고정한다. 기억이나 "최신일 것" 가정을 근거로 쓰지 않는다. Anthropic 엔지니어링 지침도 참조하되 사용자·저장소 규칙과 충돌하면 규칙을 우선한다.
  - 참조: [Anthropic Engineering](https://www.anthropic.com/engineering), [Prompt engineering overview](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/overview)
- 기사·원문 버전·계약·주장·근거·snapshot·보고서 버전을 연결하고, 기존 snapshot 입력을 최신 데이터로 조용히 대체하지 않는다. 인용 offset은 정규화 원문의 Python Unicode code point `[start, end)`이며 구간 일치와 의미 지지는 별도 검사다.
- Part B 도구는 고정 snapshot·시간·프로젝트 범위를 프로그램에서 강제하는 읽기 전용 함수다. 임의 SQL·외부 웹 검색·삭제·승인·공개를 Agent 자유 도구로 주지 않는다.
- 모듈 분해·파일 책임·docstring 기준은 `docs/05.가이드/04-code-conventions.md`를 따른다. 새 `class`·`def`에는 한국어 docstring을 쓰고 `contracts → search/validation → orchestration → runtime` 경계를 지킨다.

## 소스 구조·코드 지침

- `src/newscontext/`는 공통 `com/`과 영역 패키지 `ontology/`·`report/`·`verification/`·`temporal/`로 나눈다. 새 코드는 영역 패키지에 두고, 실행 경로는 각 영역 `run.py`다(구 경로 shim은 제거).
- 의존 방향은 `com → 영역 → run_*(entrypoint)`이다. `com`은 상위 도메인을 import하지 않고, 영역 간 직접 import를 만들지 않는다. 공통 근거 헬퍼는 `com/evidence.py`처럼 `com`에 둔다.
- 모듈 분해·파일 책임·docstring 세부 기준은 `docs/05.가이드/04-code-conventions.md`를 따른다.
- docstring은 첫 줄에 한 문장 요약을 쓰고 `입력:`·`출력:`·`예외:`로 인자·반환·예외를 적는다. `설명:` 같은 임의 라벨을 붙이지 않고, 주의사항은 `Notes:`/`참고:`로 분리한다.
- 새 모듈·이동·이름 변경 시 `docs/00.메타/02-폴더구조.md`, `docs/index.md`, `README §3`, `src/newscontext/README.md`를 같은 변경에서 갱신한다.
- `templates/`는 비개발자가 키 없이 실행할 수 있는 최소 예제로 유지하고, 프로젝트 전용 도메인·설정을 넣지 않는다.
- 테스트는 오프라인 fake caller·합성 입력을 쓰고 실제 LLM·DB·웹 호출을 넣지 않는다. 모듈 이동 후 기존 테스트로 동등성을 확인한다.
- 레거시 `review_*`·`checkpointing`은 Phase 3에서 제거 예정이며 새 코드에서 사용하지 않는다.

## 문서 작성 규칙

- `docs/` 아래 문서는 번호형 제목과 소제목을 쓴다: `## N. 주제`, 하위는 `### N.M 소주제`. 예: `## 5. 모델·실행` 아래 `### 5.1 모델 초기화`.
- 한 절에 독립 주제가 2개 이상이면 `### N.M`으로 나눈다. 표·짧은 목록만 있는 절은 소제목을 생략할 수 있다.
- 번호는 문서 안에서 끊기지 않게 유지하고, 새 절을 넣으면 뒤 번호를 조정한다.
- 이 규칙은 `docs/`에 적용한다. `README.md`·`PROGRESS.md`·`docs/handoff/*`는 기존 형식을 따른다.

## 데이터와 실행 보호

- 정본은 로컬 PostgreSQL과 파일 archive다. 업무 스키마는 `newscontext`, 체크포인트는 `langgraph`다. 로컬 접속·Docker 값은 `CLAUDE.md`와 `.env`를 따른다.
- 업무 테이블에는 FK를 만들지 않고 PK·고유/일반 인덱스와 프로그램 참조 검증을 쓴다. 검사·저장은 같은 트랜잭션에서 수행하고 삭제·쓰기는 공통 잠금 순서를 따른다.
- 업무 저장과 체크포인트 저장의 자동 원자성을 가정하지 않는다. 실행 토큰·멱등 키·버전 확인으로 재개·중복·늦은 쓰기를 다룬다.
- `.env`, `.env.local`, `.env.example`을 포함한 `.env*`는 읽거나 수정하지 않는다. 사용자가 특정 파일 작업을 명시한 경우에만 그 범위로 수행하고 비밀값은 출력하지 않는다.
- 원문 전문·dump·API 키·DB 비밀번호를 Git·로그·프런트엔드에 노출하지 않는다. 실제 접속 설정을 출력하지 않는다.
- 수집·LLM 호출은 요청 범위·비용·상한을 확인하고 실행한다. 검토·문서 작업을 이유로 실제 크롤링·유료 호출·DB 쓰기를 실행하지 않는다.
- 수집 정책을 확인한 출처만 활성화하고 접근 제한을 우회하지 않는다. 상태 코드별 중단·재시도 규칙이 문서와 다르면 실행 전에 적용 정책을 확인한다.
- 기존 데이터 삭제, reset, DB 복원·덮어쓰기, 볼륨 삭제는 대상·영향·복구 사본을 확인하고 명시적 실행 지시 없이 하지 않는다. `create_tables --reset`의 확인 옵션은 실행 승인을 대신하지 않는다.
- MariaDB 이관을 완료 기록만 보고 재실행하지 않는다. DB dump만으로 파일 archive가 백업됐다고 간주하지 않고 별도 사본·실제 복원 검증과 구분한다.

## 개발·검증 명령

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

## GitHub 계정 규칙

- 이 저장소의 GitHub 작업에는 `mykim711231` 계정을 쓴다. 상위 공통 AGENTS.md가 없어도 따른다.
- 커밋 전 `git var GIT_AUTHOR_IDENT`와 `git var GIT_COMMITTER_IDENT`로 작성자·커미터를 확인한다. 이름은 `mykim711231`, 이메일은 계정 연결 주소나 GitHub noreply 주소를 쓴다.
- 작성자 설정은 이 저장소의 `git config --local`로만 바꾼다. 전역 설정은 사용자가 별도 요청할 때만 바꾼다.
- 푸시·PR 전 원격과 인증 계정을 확인한다(`gh api user --jq .login`, 원격 URL·자격 증명). 계정이 다르거나 확인할 수 없으면 작업 전에 알린다.

## 협업과 종료

- 한국어로 핵심 결과와 근거를 먼저 전달하고, 파일 참조는 실제 절대 경로를 쓴다.
- 적대적 리뷰·설계 검토 요청에서는 파일을 수정하지 않는다. 수정 요청으로 전환되면 요청 범위만 반영한다.
- 커밋·푸시는 사용자 요청 시에만 한다. **"오늘 종료"**는 커밋·푸시 요청으로 간주하며 다음 절차를 수행한다.
  - 검증 명령 실행 → `PROGRESS.md` 갱신 → `docs/handoff/` 새 인계 문서 작성 → 검증 결과·커밋 메시지 초안 기록 → 이번 작업의 의도한 파일만 스테이징 → 작성자·원격 계정 확인 → 커밋·푸시.
  - `.env`·`data/`·dump는 제외하고 force push는 하지 않는다. 검증 실패·예상 밖 변경·계정 불일치·푸시 실패·변경 없음이면 커밋·푸시하지 않고 결과를 알린다.
- 계정·커밋·원격 확인은 위 `## GitHub 계정 규칙`을 따른다.
- 종료 시 변경 내용·검증 결과·남은 미확인 항목을 간결히 전달하고, 파일 생성과 시스템 구현 완료를 구분한다.

### 비판적·적대적 검토

- 리뷰·설계·결정·"맞지?" 질문에는 무조건 동의하지 않는다. 전제·근거·반례·미확인 가정을 확인하고 동의·부분 동의·반대를 근거와 함께 밝힌다.
- 사용자 주장과 이전 AI 답변도 검증 대상이다. 저장소 규칙·실측·공식 문서와 충돌하면 먼저 알린다.
- "무조건 동의"와 "무조건 반대"를 모두 금지한다. 판단이 서지 않으면 미확인·추가 검증 필요를 적고 근거 없는 중립도 피한다.
- 문제는 심각도(치명/중요/경미)와 근거(파일:줄, 측정값, 문서)를 붙여 제시한다.
- 확정된 실행 지시(수정·커밋 등)는 검토와 구분해 수행한다. 적대성은 결정 품질을 위한 것이지 지시 거부가 아니다.
- 반대 의견이 없더라도 확인한 근거와 남은 불확실성을 함께 적는다.
