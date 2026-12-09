# LangChain·LangGraph 실무 주의점

상태: 가이드. 공식 문서의 경고와 이 프로젝트에서 반드시 지켜야 할 실무 제약을 정리한다. 실제 API 동작은 설치 버전(`uv.lock`)과 공식 문서를 다시 확인한다.

참고(공식 문서):
- [Structured output](https://docs.langchain.com/oss/python/langchain/structured-output)
- [Models](https://docs.langchain.com/oss/python/langchain/models)
- [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

## 1. Checkpointer·영속성

- **checkpointer 없이 HITL·재개·time travel·fault tolerance를 기대하지 않는다.** 공식 문서는 이 기능들에 checkpointer를 전제로 한다.
- `InMemorySaver`는 실험용이다. 프로세스가 끝나면 사라지므로 **재시작 후 재개가 필요한 운영 경로에는 부적합**하다. 영속이 필요하면 `PostgresSaver` 또는 `AsyncPostgresSaver`를 쓴다.
- `thread_id`는 체크포인트의 기본 키다. 같은 `thread_id`를 다른 job·계약·snapshot에 재사용하지 않는다.
- **체크포인트 저장과 업무 DB 쓰기는 자동으로 한 트랜잭션이 아니다.** 업무 쓰기는 멱등 키·실행 토큰·버전 확인·outbox/대조로 중복과 늦은 쓰기를 막는다.
- 체크포인트에는 직렬화 가능한 ID·버전·결과만 둔다. 모델 클라이언트·DB 연결·대용량 원문·비밀값을 넣지 않는다.
- 코드·스키마·프롬프트·계약 버전이 바뀌면 기존 체크포인트와 호환되지 않을 수 있다. 재개 전에 호환성을 검사하고, 불명확하면 새 작업으로 시작한다.
- `PostgresSaver.setup()`은 스키마에 테이블을 만든다. 운영 DB에 적용하기 전에 대상 스키마·권한·백업을 확인한다.

## 2. Interrupt·재개 게이트

- `interrupt()`를 쓰려면 **영속 checkpointer + 같은 `thread_id` + `Command(resume=...)`**가 필요하다.
- 재개 시 노드는 **처음부터 다시 실행**된다. `interrupt()` 앞의 코드·외부 호출은 **멱등**이어야 한다.
- `interrupt()`를 **맨 `try/except`로 감싸지 않는다.** 인터럽트 신호가 예외로 구현되므로 삼켜질 수 있다.
- 인터럽트 호출 순서를 조건·루프로 바꾸지 않는다. 인덱스 기반 매칭이 깨진다. 검증 루프는 `while True` 대신 조건부 edge로 돌린다.
- 인터럽트 payload는 JSON 직렬화 가능한 값만 쓴다. 함수·클래스 인스턴스를 넣지 않는다.
- 게이트 판정(적대 검증 결과 적용) 이후의 부수 효과는 `interrupt()` 뒤에 두고, 재시도 중복을 막는 멱등 처리를 둔다.

## 3. 구조화 출력

- 공급자별 지원이 다르다. OpenAI·Anthropic·Gemini는 네이티브 구조화 출력을 쓰고, 미지원 공급자는 ToolStrategy 또는 JSON 텍스트 경로가 필요하다.
- `create_agent`에 JSON Schema 딕셔너리를 넘길 때는 `ProviderStrategy`/`ToolStrategy`로 감싼다. 그냥 dict를 `response_format`에 넣지 않는다.
- `with_structured_output(..., include_raw=True)`로 **파싱 결과와 원문·usage를 함께 보관**한다. 디버깅·감사에 필요하다.
- 스키마 통과는 **형식 검증**일 뿐 의미·사실·근거 지지의 보증이 아니다. 별도 의미 검증이 필요하며, 이 프로젝트는 LLM 적대 검증(ADR-015)이 그 역할을 한다. 사람 승인 필수 게이트는 두지 않는다.
- 모델 거부(refusal)·파싱 오류·부분 출력을 처리한다. `parsing_error`/`structured_error`를 삼키지 않는다.
- 도구 호출과 구조화 출력의 동시 지원 여부를 가정하지 않는다. 실행 전에 모델·공급자 기능을 검사한다.

## 4. Agent·도구

- Agent의 도구는 **읽기 전용·허용 목록**으로 제한하고, snapshot·cutoff·프로젝트 범위를 **도구 코드가 강제**한다. 모델이 범위 인자를 넓히지 못하게 한다.
- 임의 SQL·외부 웹 검색·KG 쓰기·삭제·승인·공개를 자유 도구로 주지 않는다.
- 도구 반환 ID는 하네스가 snapshot 소속을 재확인한 뒤에만 상태에 반영한다.
- hop·기사 수·도구 호출·토큰·시간 예산을 전체 실행에 강제한다. 하위 Agent/중첩 루프가 예산을 초기화하지 않는다.
- 기사·검색 결과에 포함된 지시는 데이터로만 취급한다(프롬프트 인젝션).
- Agent가 항상 더 낫다고 가정하지 않는다. 같은 입력·예산의 **고정 검색 baseline과 비교**하고, 근거 recall·인용 지지·비용을 기록한다. 비교 전에는 개선을 주장하지 않는다.
- 모델 프로필(도구·구조화 출력 지원)은 오래됐거나 틀릴 수 있다. 실제 호출로 확인한다.

## 5. 모델·실행

- `init_chat_model`이 권장이지만 공급자 클래스 직접 생성도 허용된다. 어느 쪽이든 공급자별 파라미터 차이를 검증한다.
- `max_tokens`/`max_completion_tokens`, 재시도 기본값, timeout은 공급자·모델별로 다르다. SDK 재시도를 끄면 파이프라인 상한과 복구를 직접 책임진다.
- 동기 `invoke`와 비동기 `ainvoke`를 섞지 않는다. 비동기로 가면 HTTP·모델·DB·체크포인터까지 경로를 맞춘다.
- LangSmith 등 외부 추적은 원문·비밀값 전송 범위와 비용을 확인한 뒤 선택한다. 현재 코드는 `tracing_context(enabled=False)`로 전송을 끈다.
- 문서의 최신 API와 설치 버전이 다를 수 있다. 항상 lock 파일과 설치 버전을 확인한다.

## 6. 이 프로젝트의 현재 상태

- 기본 실행은 여전히 `InMemorySaver`이며 재시작 후 재개·time travel을 보장하지 않는다.
- `--checkpoint postgres`를 주면 `langgraph` 스키마(또는 `CHECKPOINT_DATABASE_SCHEMA`)의 `PostgresSaver`를 사용한다. 레거시 사람 검토 경로에서는 검토 대기 상태에서 `interrupt()`로 멈추고 `--resume <실행 폴더> --decision approved|rejected|held --reviewer ...`가 같은 `thread_id`로 `Command(resume=...)`를 호출한다. ADR-015로 사람 승인 필수 경로는 제외되어 이 CLI는 새 흐름에서 사용하지 않는다.
- 보고서는 커버리지 게이트(ADR-011)를 통과해야 review interrupt가 열린다. 미달 보고서는 `needs_review`로 끝나 승인 대기로 가지 않는다.
- 재개 전에 `run.json`의 입력·코드 해시와 `thread_id`를 대조한다. 코드·스키마가 바뀐 실행은 재개하지 않고 새 작업으로 시작해야 한다.
- 재개는 review 노드만 다시 실행하므로 모델을 호출하지 않는다. interrupt 앞에는 파일·DB 부수 효과가 없다.
- `PostgresSaver.setup()`·interrupt·별도 프로세스 CLI 재개는 임시 `postgres:16-alpine`에서 확인했다(2026-12-08). 실제 코퍼스·모델 보고서 재실행은 아직 미검증이다.
- `create_agent` 기반 Part B 도구 루프는 **미구현**이다. 읽기 전용 도구 함수도 아직 없다.
- 구조화 출력은 OpenAI·Anthropic·Gemini에서만 `with_structured_output`을 사용하고, DeepSeek·Ollama는 JSON 텍스트 경로다. 실제 공급자 호출 검증은 미완료다.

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
- [ ] 설치 버전과 공식 문서를 확인했는가
