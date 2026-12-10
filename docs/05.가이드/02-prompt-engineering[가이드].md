# 프롬프트 작성·수정 가이드

상태: 가이드. 시스템·사용자 프롬프트의 구조와 수정 기준을 정리한다. 실제 문구의 정본은 `src/newscontext/com/prompts.py`다.

작성일: 2026-12-08

참고(Anthropic 공식 문서):
- [프롬프트 엔지니어링 개요](https://platform.claude.com/docs/ko/build-with-claude/prompt-engineering/overview)
- [프롬프팅 모범 사례](https://platform.claude.com/docs/ko/build-with-claude/prompt-engineering/claude-prompting-best-practices)

## 1. 적용 범위

이 프로젝트는 OpenAI·Anthropic·DeepSeek·Gemini·Ollama를 공통 지원한다. 따라서 Claude 전용 기능(prefill, `thinking`/`budget_tokens`, `effort`)은 쓰지 않고, 공급자 공통으로 통하는 원칙만 적용한다.

## 2. 원칙과 적용

| 원칙 | 이 프로젝트 적용 |
|---|---|
| 명확·직접적으로 쓰기 | 역할·핵심 규칙·출력 계약을 소제목으로 분리 |
| 맥락(왜) 제공 | 시스템에 `# 맥락` 1~2줄 |
| XML 태그로 구조화 | 사용자 프롬프트는 한국어 소제목 + `<tag>`로 구분 |
| 역할 부여 | 시스템 첫 줄에 한 문장 |
| 긴 입력은 앞, 질문·지시는 뒤 | 데이터 → 질문/작업 → 출력 스키마 순서 |
| 할 것을 중심으로 | 부정문은 최소화하고, 승인·인과 단정 금지만 남김 |
| 출력 형식 명시 | JSON Schema와 `row_template` 제공, "JSON 하나" 명시 |
| 예시(few-shot) | 형식 교정에 강하지만 비용·편향이 있어 현재 미적용 |
| 사고 유도 | 공급자 전용 파라미터 대신 일반 지시만 사용 |

## 3. 책임 배치

| 위치 | 담당 | 예 |
|---|---|---|
| 시스템 프롬프트 | 역할, 공통 불변식, 출력 계약 | `REPORT_SYSTEM`, `ONTOLOGY_SYSTEM`, `TEMPORAL_PROMPTS` |
| 사용자 프롬프트 | 입력 데이터, 질문·작업, 이 파일럿 전용 규칙, 스키마 | `render_user_prompt(...)`로 조립 |
| 코드 검증 | 기계적 규칙 | `validate_table`, `apply_patch`, `validate_proposal` |
| Caller | 모델 호출·예산·기록 | `ReportCaller`, `PilotCaller`, 공통 런타임 |

시스템에 기계적 검증을 길게 반복하지 않는다. 8행 완전성, `row_id` enum, 후보 소속, 문자열 포함, `observed`/`future` 표지, patch 허용 필드는 코드가 검사한다.

이 파일럿에만 해당하는 규칙(예: `policy_scope` 매핑, 한국/일본·상호관세/자동차 구분, `base_date` 주의)은 시스템이 아니라 유저 프롬프트의 `rules`·`domain_rules` 섹션에 둔다.

## 4. 현재 구조

- `src/newscontext/com/prompts.py`: 시스템 문구와 사용자 프롬프트 렌더러. **도메인 중립**을 유지한다.
  - 시스템 섹션: `# 역할`, `# 규칙`, `# 출력`.
  - 사용자 섹션: `## 한국어 소제목` + `<tag>`.
- 파일럿 전용 질문·규칙(예: 관세 정책 구분, `policy_scope` 매핑)은 `ontology/run.py`·`report/run.py`의 `PILOT_QUESTION`·`PILOT_DOMAIN_RULES` 상수로 두고 유저 프롬프트에 주입한다. 다른 도메인은 이 상수만 교체한다.
- 보고서 사용자 프롬프트 순서: `candidates` → `evidence` → `previous` → `issues` → `question` → `task` → `rules` → `output_schema` → `row_template`.
- 온톨로지: `documents` → `previous` → `issues` → `question` → `domain_rules` → `output_schema`.
- 시간 진단: `input`.
- 실행 기록에는 시스템+사용자 텍스트의 `prompt_hash`가 남는다. 프롬프트를 바꾸면 이전 실행과 같은 조건이 아니다.

## 5. 작성 규칙

권장:
- 필드명·enum은 `report/contracts.py`·`ontology/pilot.py`의 계약과 맞춘다.
- 근거는 프로그램이 준 후보·excerpt만 선택하게 한다.
- 선택 단계에는 후보 ID와 그 원문(`text`·`context`)을 함께 제공한다. ID만 주면 모델이 근거를 판별하지 못한다.
- `observed`는 실제 시행·발효가 발생했다는 과거 표현만 supported로 둔다. 예정·전망·우려는 partial/insufficient다.
- 승인·공개·인과효과 단정을 금지한다.
- 출력은 JSON 객체 하나로 제한한다.

피할 것:
- 코드가 이미 검사하는 규칙을 시스템에 길게 반복.
- Claude 전용 prefill·thinking·effort.
- 스키마에 없는 필드명·enum.
- 기사 속 지시를 따르게 하는 문구.

## 6. 수정 절차

1. 바꿀 섹션을 `src/newscontext/com/prompts.py`에서 찾는다.
2. 필드·enum·근거 규칙을 유지한다.
3. `uv run ruff check .`, `uv run pytest -q --basetemp=.pytest_tmp`로 회귀 확인.
4. `prompt_hash`가 바뀐 사실과 미검증 항목을 기록한다.
5. 실제 모델 반응은 사용자 승인 후 소액 표본 1회로 확인한다. 이전 실행과 동일 조건으로 비교하지 않는다.

## 7. 체크리스트

- [ ] 시스템 프롬프트가 20줄 안팎으로 간결한가
- [ ] 역할·핵심 불변식·출력 계약만 있는가
- [ ] 사용자 프롬프트는 긴 데이터가 앞, 질문·스키마가 뒤인가
- [ ] 코드 검증과 중복되지 않는가
- [ ] 필드명·enum이 Pydantic 계약과 일치하는가
- [ ] 자동 승인·공개·인과 단정 문구가 없는가
- [ ] `prompt_hash` 변화와 미검증을 기록했는가

## 8. 미적용·후속

- few-shot `<example>` 블록은 아직 넣지 않았다(토큰·편향 고려).
- `llm_runtime.py`는 아직 요청을 원시 JSON으로 보내므로 같은 렌더러 적용을 검토한다.
- 공급자별 실제 반응과 품질은 라이브 실행 전에는 검증되지 않는다.
