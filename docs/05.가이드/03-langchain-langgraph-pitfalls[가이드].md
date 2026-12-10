# LangChain·LangGraph 실무 주의점

상태: 가이드. 공식 문서의 경고와 이 프로젝트에서 반드시 지켜야 할 실무 제약을 정리한다. 실제 API 동작은 설치 버전(`uv.lock`)과 공식 문서를 다시 확인한다.

참고(공식 문서):
- [Structured output](https://docs.langchain.com/oss/python/langchain/structured-output)
- [Models](https://docs.langchain.com/oss/python/langchain/models)
- [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

## 1. Checkpointer·영속성

### 1.1 체크포인터가 필요한 기능
- **checkpointer 없이 HITL·재개·time travel·fault tolerance를 기대하지 않는다.** 공식 문서는 이 기능들에 checkpointer를 전제로 한다.
- `InMemorySaver`는 실험용이다. 프로세스가 끝나면 사라지므로 **재시작 후 재개가 필요한 운영 경로에는 부적합**하다.

### 1.2 영속·thread_id·직렬화
- 영속이 필요하면 `PostgresSaver` 또는 `AsyncPostgresSaver`를 쓴다.
- `thread_id`는 체크포인트의 기본 키다. 같은 `thread_id`를 다른 job·계약·snapshot에 재사용하지 않는다.
- **체크포인트 저장과 업무 DB 쓰기는 자동으로 한 트랜잭션이 아니다.** 업무 쓰기는 멱등 키·실행 토큰·버전 확인으로 중복과 늦은 쓰기를 막는다.
- 체크포인트에는 직렬화 가능한 ID·버전·결과만 둔다. 모델 클라이언트·DB 연결·대용량 원문·비밀값을 넣지 않는다.
- 코드·스키마·프롬프트·계약 버전이 바뀌면 기존 체크포인트와 호환되지 않을 수 있다. 재개 전에 호환성을 검사한다.
- `PostgresSaver.setup()`은 스키마에 테이블을 만든다. 적용 전에 대상 스키마·권한·백업을 확인한다.

## 2. Interrupt·재개

> 이 프로젝트는 2026-12-10에 HITL·checkpointer를 제거했다. 아래 내용은 HITL이 필요한 다른 프로젝트를 위한 참고다.

### 2.1 사용 조건
- `interrupt()`를 쓰려면 **영속 checkpointer + 같은 `thread_id` + `Command(resume=...)`**가 필요하다.
- 재개 시 노드는 **처음부터 다시 실행**된다. `interrupt()` 앞의 코드·외부 호출은 **멱등**이어야 한다.
- `interrupt()`를 **맨 `try/except`로 감싸지 않는다.** 인터럽트 신호가 예외로 구현되므로 삼켜질 수 있다.

### 2.2 호출 순서·payload·부수 효과
- 인터럽트 호출 순서를 조건·루프로 바꾸지 않는다. 인덱스 기반 매칭이 깨진다.
- 인터럽트 payload는 JSON 직렬화 가능한 값만 쓴다. 함수·클래스 인스턴스를 넣지 않는다.
- 게이트 판정 이후의 부수 효과는 `interrupt()` 뒤에 두고, 재시도 중복을 막는 멱등 처리를 둔다.

## 3. 구조화 출력

### 3.1 공급자별 지원
- OpenAI·Anthropic·Gemini는 네이티브 구조화 출력을 쓰고, 미지원 공급자는 ToolStrategy 또는 JSON 텍스트 경로가 필요하다.
- `create_agent`에 JSON Schema 딕셔너리를 넘길 때는 `ProviderStrategy`/`ToolStrategy`로 감싼다. 그냥 dict를 `response_format`에 넣지 않는다.

### 3.2 오류·검증
- `with_structured_output(..., include_raw=True)`로 **파싱 결과와 원문·usage를 함께 보관**한다. 디버깅·감사에 필요하다.
- 스키마 통과는 **형식 검증**일 뿐 의미·사실·근거 지지의 보증이 아니다. 별도 의미 검증이 필요하다.
- 모델 거부(refusal)·파싱 오류·부분 출력을 처리한다. `parsing_error`/`structured_error`를 삼키지 않는다.
- 도구 호출과 구조화 출력의 동시 지원 여부를 가정하지 않는다. 실행 전에 모델·공급자 기능을 검사한다.

## 4. Agent·도구

### 4.1 권한·범위
- Agent의 도구는 **읽기 전용·허용 목록**으로 제한하고, snapshot·cutoff·프로젝트 범위를 **도구 코드가 강제**한다.
- 임의 SQL·외부 웹 검색·KG 쓰기·삭제·승인·공개를 자유 도구로 주지 않는다.
- 도구 반환 ID는 하네스가 snapshot 소속을 재확인한 뒤에만 상태에 반영한다.

### 4.2 예산·비교·인젝션
- hop·기사 수·도구 호출·토큰·시간 예산을 전체 실행에 강제한다. 하위 Agent/중첩 루프가 예산을 초기화하지 않는다.
- 기사·검색 결과에 포함된 지시는 데이터로만 취급한다(프롬프트 인젝션).
- Agent가 항상 더 낫다고 가정하지 않는다. 같은 입력·예산의 **고정 검색 baseline과 비교**하고 근거 recall·비용을 기록한다. 비교 전에는 개선을 주장하지 않는다.
- 모델 프로필(도구·구조화 출력 지원)은 오래됐거나 틀릴 수 있다. 실제 호출로 확인한다.

## 5. 모델·실행

### 5.1 모델 초기화·파라미터
- `init_chat_model`이 권장이지만 공급자 클래스 직접 생성도 허용된다. 어느 쪽이든 공급자별 파라미터 차이를 검증한다.
- `max_tokens`/`max_completion_tokens`, 재시도 기본값, timeout은 공급자·모델별로 다르다. SDK 재시도를 끄면 파이프라인 상한과 복구를 직접 책임진다.

### 5.2 동기/비동기·추적·버전
- 동기 `invoke`와 비동기 `ainvoke`를 섞지 않는다. 비동기로 가면 HTTP·모델·DB·체크포인터까지 경로를 맞춘다.
- LangSmith 등 외부 추적은 원문·비밀값 전송 범위와 비용을 확인한 뒤 선택한다. 현재 코드는 `tracing_context(enabled=False)`로 전송을 끈다.
- 문서의 최신 API와 설치 버전이 다를 수 있다. 항상 lock 파일과 설치 버전을 확인한다.

## 6. 학습 템플릿으로 남길 교훈 — 2026-12-10

### 6.1 예산·출력
- 예산은 UTF-8 바이트가 아니라 **문자/토큰 기준**으로 계산한다. 한글은 바이트가 3배라 예산이 일찍 소진된다.
- 추론형 모델은 출력 상한을 reasoning에 소진해 **빈 content/`invalid_json`**을 낼 수 있다. 상한을 올리고 `format="json"`·구조화 출력을 쓰며, 빈 출력을 감지한다.
- 시간 예산은 caller 생성 시점이 아니라 **첫 호출 시점**부터 시작한다.

### 6.2 오류·검증·테스트
- provider 오류를 구분한다: **403(권한) ≠ 429(한도)**. 429의 "no credits"는 청구 문제다.
- 빈 역할 출력·필수 검사 누락은 "탐지"가 아니라 **검증 불가**다. fail-closed로 처리하고 activation을 막는다.
- JSON은 앞뒤 설명이 섞여도 첫 `{...}` 객체를 추출한다.
- 역할 분리 적대 검증: blind context·다른 모델·Arbiter fail-closed·red_team 소견은 `verified`를 막는다.
- 오프라인 fake caller로 예산·재시도·빈 출력·재개를 테스트한다.

### 6.3 참고
- 이 프로젝트의 실제 실행 상태·ID는 `PROGRESS.md`를 따르고 이 가이드에서 반복하지 않는다.
- 시작 템플릿과 의사결정표는 [LangChain·LangGraph 시작 템플릿](05-langchain-langgraph-starter.md)을 참고한다.

## 7. 체크리스트

- [ ] 체크포인트와 업무 DB 쓰기를 같은 트랜잭션으로 가정하지 않았는가
- [ ] `thread_id`가 job·계약·snapshot 범위와 일치하는가
- [ ] interrupt 앞 부수 효과가 멱등인가
- [ ] `interrupt()`를 try/except로 감싸지 않았는가
- [ ] 구조화 출력의 `include_raw`·파싱 오류·거부를 기록하는가
- [ ] 도구가 snapshot·cutoff·프로젝트 범위를 코드로 강제하는가
- [ ] Agent 탐색을 고정 baseline과 비교했는가
- [ ] `PostgresSaver.setup()` 대상 스키마·권한·백업을 확인했는가
- [ ] 재개 전 `thread_id`·입력 해시·코드 해시가 일치하는가
- [ ] 예산을 문자/토큰 기준으로 계산했는가
- [ ] 설치 버전과 공식 문서를 확인했는가
