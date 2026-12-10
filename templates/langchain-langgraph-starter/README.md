# LangChain·LangGraph 시작 템플릿

LangChain·LangGraph를 처음 쓸 때 복사해서 시작하는 최소 예제입니다. **코드를 몰라도** 아래 순서만 따라 하면 흐름을 볼 수 있습니다.

## 파일

| 파일 | 역할 | 키 필요 |
|---|---|---|
| `plain_loop_starter.py` | 모델 호출→검사→재시도(일반 루프) | 없음 |
| `adversarial_eval_starter.py` | 역할 검증→Arbiter→섀도 측정 | 없음 |
| `model_adapter.py` | 실제 모델 연결(OpenAI·Gemini·Ollama) | 있음 |
| `graph_hitl_starter.py` | 사람 승인·재개(LangGraph HITL) | 없음 |

## 1. 바로 실행해 보기 (API 키 없이)

```powershell
python templates/langchain-langgraph-starter/plain_loop_starter.py
```

`attempt 1: errors=[...]` → `attempt 2: ...` → 결과처럼, **첫 응답이 깨져도 재시도로 통과**하는 흐름을 볼 수 있습니다.

## 2. 적대적 평가 실행 (API 키 없이)

```powershell
python templates/langchain-langgraph-starter/adversarial_eval_starter.py
```

- `bad-1`, `bad-2`(known_bad)는 `needs_revision`, `good-1`(known_good)은 `verified`가 됩니다.
- 검사가 빠지면 `blocked`, FAIL/UNKNOWN이나 red_team 소견이 있으면 `needs_revision`입니다.
- `activation_allowed=True`는 **known_bad 전부 비-verified + known_good 전부 verified**일 때만 나옵니다.

## 3. 실제 모델 연결하기

1. 프로젝트 루트의 `.env`에 provider·모델·키를 넣습니다(예: `LLM_PROVIDER=ollama_cloud`).
2. `model_adapter.py`에서 `ModelSettings.from_env()`와 `make_model()`을 사용합니다.
3. `.env`와 키는 Git에 올리지 않습니다.

## 4. 사람 승인(HITL)이 필요할 때만

`graph_hitl_starter.py`는 **사람이 승인/거절해야 하는 경우**의 최소 예제입니다. 승인이 필요 없으면 일반 루프가 더 단순합니다.

## 5. 학습 포인트(실무에서 자주 틀림)

- **예산은 바이트가 아니라 문자/토큰 기준**: 한글은 UTF-8 바이트가 3배라서 바이트로 세면 예산이 일찍 소진됩니다.
- **추론형 모델은 출력 상한을 reasoning에 다 쓸 수 있음**: 결과가 비면 출력 상한을 올리거나 `format="json"`을 강제합니다.
- **provider 오류 구분**: 403(권한) ≠ 429(한도). 429의 "no credits"는 청구 문제입니다.
- **빈 출력·검사 누락은 "탐지"가 아니라 "검증 불가"**: fail-closed로 처리합니다.
- **JSON 추출**: 설명이 섞여도 첫 `{...}` 객체를 꺼냅니다.
- **역할 분리 검증**: 다른 모델·blind context·Arbiter로 집계하고, red_team 소견은 `verified`를 막습니다.

## 6. 무엇을 수정하면 되나

- 작업 내용: `plain_loop_starter.py`의 `prompt`와 `validate()`.
- 평가 항목: `adversarial_eval_starter.py`의 `REQUIRED`와 `CASES`.
- 결과 형식: `validate()`가 검사하는 필드.
- 모델: `model_adapter.py`의 provider 분기.
