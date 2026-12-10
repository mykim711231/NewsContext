# newscontext 패키지

경제뉴스의 **원문 버전·근거 구간·모델 호출·실험 실행**을 다루는 Python 패키지다. 현재는 운영 시스템 전체가 아니라, 근거 추적 원칙과 실패 사례를 검증하는 **시제품·실험 코드**다. DB 쓰기, KG 적재, 자동 승인, 공개, 운영 Part B 웹 검색은 포함하지 않는다.

- Python 3.12, uv·`pyproject.toml`·`uv.lock` 기준
- 패키지 루트: `src/newscontext/`
- 정본 규칙·결정: [README.md](../../README.md), [AGENTS.md](../../AGENTS.md), [docs/05 결정기록](../../docs/04.결정_감사/01-implementation-decisions[결정기록].md)

## 모듈

| 파일 | 역할 | 외부 호출 |
|---|---|---|
| `contracts.py` | `ArticleVersion`, `Evidence`, `Claim`과 원문 해시·구간 일치 검사 | 없음 |
| `archive.py` | 내용 해시 기준 gzip 객체 보존·읽기, 덮어쓰기 방지 | 파일 I/O |
| `llm.py` | 6개 공급자 설정 검사와 LangChain 채팅 모델 생성, 자동 fallback 금지 | 클라이언트 생성만 |
| `ontology_pilot.py` | 온톨로지 후보 제안→검사→제한 재시도 LangGraph, 검토 카드 | 없음(생성 함수 주입) |
| `report_pipeline.py` | 고정 8개 항목 근거표, 후보 구간 선택, 검사, 필드 단위 수정 | 없음(생성 함수 주입) |
| `research_checks.py` | 결론·근거 라벨의 구조·단계·귀속·시간 제한 검사 | 없음 |
| `run_ontology.py` | 온톨로지 실험 CLI. 모델 호출·예산·비공개 산출물 | LLM·파일 |
| `run_report.py` | 저장 원문 근거표 실험 CLI. 모델 호출·예산·비공개 산출물 | LLM·파일 |
| `cli.py` | `newscontext-pilot schemas` 오프라인 스키마 출력 | 없음 |

## 핵심 불변식

- 인용 offset은 저장된 정규화 원문의 **Python Unicode code point 기준 `[start, end)`**다.
- `ArticleVersion.text_sha256`은 UTF-8 본문 해시와 일치해야 한다.
- `validate_evidence`는 버전 일치·범위·문구 일치만 검사한다. **의미 지지·사실성은 검사하지 않는다.**
- `publisher_oid`는 현재 `009`(매일경제)·`011`(서울경제)·`015`(한국경제)만 허용한다.
- `Source.url`은 `https://`만 허용한다.
- 검사 통과는 승인이 아니다. 현재 코드는 온톨로지·보고서가 `awaiting_human_review`/사람 검토 대기로 끝난다. ADR-015 설계는 이를 LLM 적대 검증(`verifying`/`verified`)으로 대체하지만 코드·테스트는 미반영이다.
- 자동 fallback·암묵적 환경파일 로드·SDK 재시도는 없다. CLI는 `--env-file`과 `--live`를 명시해야 한다.

## 실행

프로젝트 루트에서 실행한다. Windows PowerShell은 필요하면 `$env:PYTHONUTF8='1'`을 설정한다.

```powershell
uv sync
uv run newscontext-pilot schemas
uv run pytest -q --basetemp=.pytest_tmp
uv run ruff check .
```

### 온톨로지 실험

`data/pilots/<파일럿>/`에 `manifest.json`과 `articles.private.json`이 있어야 한다. 최대 30건, `--live` 필수.

```powershell
uv run python -m newscontext.run_ontology `
  data/pilots/tariff-korea-20250707-20250807-7e26ad34 `
  --env-file .env --live --max-attempts 3
```

- 예산: 기본 3회(최초 포함), `--max-attempts`로 1~5회. 누적 예약 250,000, 요청 시작 제한 300초, 호출당 출력 4,096토큰.
- 산출물: `<파일럿>/ontology-run-<8hex>/`
  - `run.json`, `calls.json`, `response-N.private.txt`, `result.json`, `review-cards.md`
- `--continue-run <이전 run>`은 입력·모델·기존 횟수·예약을 대조하며 예산을 초기화하지 않는다.

### 저장 원문 근거표 실험

입력 JSON은 `{"sources": [{"source_id", "url", "content", "date"?}, ...]}` 형식이다. 1~30건, 본문 합계 12만 자 이하.

```powershell
uv run python -m newscontext.run_report `
  <sources.json> --question "..." --env-file .env --live --max-attempts 3
```

- 예산: 최대 3회, 누적 예약 250,000, 요청 시작 제한 180초, 호출당 출력 3,500토큰.
- 산출물: `data/report-runs/<12hex>/`
  - `run.json`, `calls.json`, `input-N.private.json`, `response-N.private.txt`, `result.private.json`, `report.private.md`
- 수정 모드는 `{"changes":[{"row_id":..., "updates":{...}}]}`만 허용하며, 검사기가 지정한 행·필드만 바꾼다.

## 근거표 8개 항목

`report_pipeline.SLOTS` 기준이며 모두 한 번씩 있어야 한다.

| 항목 | 의미 |
|---|---|
| `notice` | 통보·발언 |
| `agreement` | 합의 |
| `order` | 명령 서명 |
| `scheduled` | 시행 예정 |
| `observed` | 실제 시행 보도 |
| `assessment_a` | 평가 1(발언자별) |
| `assessment_b` | 평가 2(다른 발언자) |
| `market` | 시장 반응(거래일·수치) |

`policy_scope`는 `reciprocal`·`automobile`·`other`·`unspecified`로 나눈다. 같은 세율이라도 상호관세와 자동차 품목관세를 합치지 않는다.

## 안전·범위 경계

- `.env*`를 암묵적으로 읽지 않는다. 비밀값은 출력·로그·산출물에 남기지 않는다.
- 운영 Part B의 도구는 고정 snapshot 안의 읽기 전용 조회만 허용한다. 이 패키지의 실험 코드는 외부 웹 검색·임의 SQL·KG 쓰기·삭제·승인·공개를 수행하지 않는다.
- 모델 호출 실패·예산 초과 시 중간 기록을 남기고 종료한다. 실패를 통과로 바꾸지 않는다.
- 기존 DB·archive·파일럿 산출물을 초기화하거나 덮어쓰지 않는다.

## 미구현·미검증

- 운영 Part A/B의 DB·checkpoint·snapshot·KG 적재·API는 이 패키지에 없다.
- `run_ontology.py`·`run_report.py`는 standalone 파일 산출물 방식이며 자동 재개·운영 복구를 보장하지 않는다.
- `report_pipeline`의 어휘 후보·검사는 구조·표현 검사다. 의미 지지·인과 타당성·정답 여부를 자동 확정하지 않는다.
- `research_checks`는 라벨이 틀리면 통과할 수 있다. 검사 오류 없음은 승인 판정이 아니다.
- 웹 검색 실험은 별도 비교 검증 환경의 기록이며 운영 도구가 아니다. 최근 실행·한계는 [docs/03 실행 기록](../../docs/02.기획_계획/02-corpus-feasibility[검증계획].md)과 `data/comparisons/`를 따른다.

## 테스트

`tests/`는 오프라인 단위 테스트다. 실제 LLM·DB·웹 호출을 대체하지 않는다.

- `test_foundation.py`: 계약·archive 기초
- `test_ontology_pilot.py`: 공급자 선택, 제안 Loop, 예산·재개
- `test_report_pipeline.py`: 구간화·후보·검사·부분 수정
- `test_research_checks.py`: 위험 출력·전재·정정 연결 검사

## 관련 문서

- [통합 README](../../README.md)
- [03 코퍼스 타당성·실행 기록](../../docs/02.기획_계획/02-corpus-feasibility[검증계획].md)
- [08 보고서 출력 설계](../../docs/01.설계/03-report-output[설계].md)
- [09 실행 구조 설계](../../docs/01.설계/04-agent-runtime-design[설계].md)
- [16 사용자 질문·리서치 지도 설계](../../docs/01.설계/05-interactive-research-report[설계].md)
