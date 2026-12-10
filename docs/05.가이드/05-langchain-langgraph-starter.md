# LangChain·LangGraph 시작 템플릿 가이드

상태: 학습·재사용 가이드. 이 프로젝트의 구현 상태가 아니라, 새 프로젝트를 시작할 때 복사해 쓰는 최소 패턴과 선택 기준을 정리한다. 실무 함정은 [03 pitfalls](03-langchain-langgraph-pitfalls[가이드].md)를 따른다.

## 1. 먼저 결정할 것

### 1.1 결정표

| 질문 | 예 | 아니오 |
|---|---|---|
| 분기·중단·재개·체크포인트가 필요한가? | LangGraph `StateGraph` + checkpointer | 일반 Python 루프 |
| 사람 승인이 필요한가? | `interrupt()` + 영속 checkpointer | 자동 검증 게이트 |
| 출력 스키마를 강제해야 하는가? | 공급자 구조화 출력(`with_structured_output`) | JSON 텍스트 + 파서 |
| 여러 역할이 서로 검증해야 하는가? | 역할 분리 검증 + Arbiter | 단일 호출 |

### 1.2 핵심 원칙
- **단순 재시도 루프라면 LangGraph가 필요 없다.** 상태·조건 분기·중단·재개가 실제로 필요할 때만 쓴다.
- 공급자 자동 fallback은 넣지 않는다. 실패는 fail-closed로 처리한다.

## 2. 템플릿 파일

### 2.1 파일 목록 (`templates/langchain-langgraph-starter/`)

- `plain_loop_starter.py`: 호출→검사→재시도, 예산(문자 기준), JSON 추출. **키 없이 실행 가능**.
- `adversarial_eval_starter.py`: 역할 검증→Arbiter→섀도 측정(activation 판정). **키 없이 실행 가능**.
- `model_adapter.py`: OpenAI·Gemini·Ollama 모델 연결 예제.
- `graph_hitl_starter.py`: 사람 승인·재개가 필요할 때의 최소 `StateGraph` 예제.
- `README.md`: 비개발자용 실행·수정 안내.

### 2.2 실행
- 키 없이: `python templates/langchain-langgraph-starter/plain_loop_starter.py`
- 실제 모델: `.env`에 provider·모델·키를 넣고 `model_adapter.py`를 사용한다.

## 3. 새 프로젝트에 복사할 때

### 3.1 순서
1. `plain_loop_starter.py`로 흐름을 먼저 연결한다(모델은 FakeModel).
2. `model_adapter.py`로 실제 모델을 붙인다. 자동 fallback은 넣지 않는다.
3. 사람 승인이 필요할 때만 `graph_hitl_starter.py` 패턴을 추가한다.
4. 예산·재시도·빈 출력·JSON 파싱을 공통 caller에 모은다.
5. 오프라인 테스트(fake model)로 예산·재시도·실패를 고정한다.

## 4. 템플릿에 넣지 말 것

### 4.1 프로젝트 전용
- 특정 도메인 프롬프트·파일럿 상수, DB 스키마·마이그레이션, 6개 공급자 전수 분기, 운영 snapshot/보고서 정책.
- 프로젝트 실행 ID·현재 상태(이 저장소에서는 `PROGRESS.md`).

## 5. 체크리스트

- [ ] 단순 루프로 충분한데 LangGraph를 넣지 않았는가
- [ ] 예산을 문자/토큰 기준으로 계산하는가
- [ ] 빈 출력·파싱 실패를 fail-closed로 처리하는가
- [ ] provider 오류(403/429/청구)를 구분하는가
- [ ] 구조화 출력 미지원 공급자의 JSON 경로를 검증했는가
- [ ] 오프라인 fake caller 테스트가 있는가
- [ ] 비밀값·원문을 로그·Git에 남기지 않는가
