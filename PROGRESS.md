# NewsContext 진행 상태 (다른 PC 인수인계)

- 작성일: 2026-12-08
- 저장소: `D:\_GIT_PWA\NewsContext`
- 원격: `https://github.com/mykim711231/NewsContext.git` (계정 `mykim711231`)
- 브랜치: `main`
- 최신 커밋: `git log --oneline -5`로 확인
- 주요 최근 커밋: `40848ea`(구조화 출력·checkpointer), `985dc4a`(2단계 추출)
- Docker: `newscontext-pg` **Up** (PostgreSQL)
- 검증: `ruff` 통과, `pytest` **184 passed**, `newscontext-pilot schemas` 통과 (2026-12-11)

> 이 문서는 2026-12-08 시점의 진행 상태를 기록한다. 이후 변경과 커밋은 `git status`, `git log`로 확인한다.

## 0. 핵심 기능 판정 — **LLM 검증 통과 후보 2건, live/공개 미통과**

- 온톨로지: 프로그램 오류 0·검토 대기(`ontology-run-ec8abc24`)지만 **사람 의미 검토 미완료**.
- 보고서: 프로그램 오류 0(`report-runs/8ead71646576`)이지만 **supported 0 / partial 3 / insufficient 5**로 핵심 질문 다수를 답하지 못함.
- 원인: 검증에 **커버리지 게이트가 없어** "거의 빈 보고서"도 통과한다.
- 조치: 커버리지 게이트를 추가했다. 기존 `8ead71646576`(supported 0)은 이제 `needs_review`로 끝나며 review interrupt를 열지 않는다. **새 실행으로 재검증 필요.**
- DB: MariaDB 484,297건을 PostgreSQL로 이관·건수 일치 확인. `articles`·`langgraph` 테이블 준비 완료.
- 재구성 실행 `e7bb2da12516`: observed 프롬프트 보강 후에도 커버리지 통과(5 supported·3 partial, gaps 0)했지만 order 슬롯 근거 불일치·observed 전망 오분류·assessment_a 인용 불일치 3건으로 `blocked`. gpt-4o-mini의 슬롯·의미 준수 한계로 보인다.
- 원인 분석으로 선택 프롬프트 evidence 누락, OpenAI 구조화 출력 방식, quotes 부분 누락, 20자리 ID 복사 오류를 찾아 수정했다. 원본 `8ead71646576` 산출물은 아직 없어 직접 대조하지 못했다.
- LangChain/LangGraph: 구조화 출력은 부분 반영. 영속 PostgresSaver·`interrupt()`·CLI 재개는 **2026-12-10 제거**했고 적대 검증·섀도 게이트로 대체했다. `create_agent`는 미적용(§10).
- **2026-12-09 설계 변경(ADR-015):** 온톨로지·보고서의 사람 승인 필수 게이트를 제거하고, LLM 적대 검증(인과 방향·범위·의미·양태 검사)으로 대체했다. 상태값은 `verifying`/`verified`로 바뀌며, 실패 시 `needs_revision`/`blocked`·비공개가 기본이다.
- **2026-12-09 CLI 게이트:** `run_ontology`·`run_report`에 `--verification off|shadow|live`를 연결했다. 기본 shadow, live는 통과한 `--shadow-gate`가 필요하다.
- **2026-12-09 shadow 실측:** 10건 subset `ontology-run-cda7a800`에서 제안 1회+검증 6회, 검증 판정 `needs_revision`(전 항목 FAIL, red_team 소견), activation false. red_team이 담당 밖 checks를 내던 역할 위반은 소견만 사용하도록 수정했다.
- **2026-12-09 고정 평가셋 섀도 측정:** `configs/shadow-eval-20261209.json`으로 `data/shadow-measurements/55e33688e1a8` 생성. known_bad 2건(`673fcf41`·`e7bb2da12516`) 모두 `needs_revision`, known_good 0건, `8ead71646576`·holdout 입력 없음 → activation false. 역할별 모델·live는 미완료다.
- **2026-12-10 섀도 재실측(3건):** `data/shadow-measurements/9508d239758c`에서 known_bad 3건(`673fcf41`·`e7bb2da12516`·`8ead71646576`)을 NVIDIA 검증자로 실행했으나 18회 전부 `OpenAIPermissionDeniedError`로 실패했다. 표시된 `known_bad 3/3`은 fail-closed 결과일 뿐 실제 탐지가 아니다. known_good·holdout 입력이 없어 activation false. 검증자 호출 오류를 recall·오탐에서 제외하도록 측정 코드를 수정했다(`verifier_errors`·`verifier_error_count`, 오류 시 activation 차단).
- **2026-12-10 조기중단·예시 정규화:** 검증자 호출 실패가 나오면 섀도 측정이 남은 사례 호출을 중단한다(`aborted`·`aborted_case`). 온톨로지 피드백에서 검증 실패가 지목한 12자리 excerpt ID 예시를 `prune_examples`로 제거한 뒤 재생성하며 `feedback_pruned_examples`에 기록한다. 정규화는 검증자가 근거에 ID를 적을 때만 동작한다. 역할 프롬프트에 FAIL/UNKNOWN 근거의 excerpt_id(12자리) 명시를 추가했다. 신규 테스트 4개, `pytest` 179 passed.
- **2026-12-10 모델 probe·무효 실측:** OpenAI 429(no credits), Anthropic 400(low credit), DeepSeek 402(insufficient balance), NVIDIA 403(permission), Gemini·Ollama Cloud만 호출 가능했다. Gemini `e8df6037cfaf`는 `scope` FAIL(인도네시아 예시)·`causal_direction` FAIL 등 실제 탐지를 냈으나 2검사 누락·1오류로 invalid, Ollama `1ee1afcf8738`는 역할 출력이 비어 invalid였다. 측정 로직 보완: 필수 검사 누락·빈 역할 출력을 invalid로 처리, 호출 실패 시 조기 중단, 역할별 시간 예산을 첫 호출부터 계산, JSON 추출·빈 출력 오류 표시. 사용 가능한 모델로는 **유효한 shadow 측정 불가**.
- **2026-12-10 유효 섀도 측정:** Ollama Cloud `deepseek-v4.1-flash:1017`에 JSON 강제(`format=json`)·출력 8000토큰·빈 출력 1회 재요청·JSON 추출을 적용해 `data/shadow-measurements/e1a6b9f8c111` 생성. known_bad 3건 모두 `errors 0·missing 0`으로 **실제 FAIL**: `673fcf41`(scope·causal_direction·semantic·redundancy), `e7bb2da12516`(citation·semantic·modality), `8ead71646576`(citation·semantic·contradiction). activation false는 known_good 0/0 때문. `configs/verifier-roles.json`을 Ollama Cloud로 갱신.
- **2026-12-10 activation 판정:** 양성 통제 known_good(`c42add0a222d`, 5역할 PASS·red_team 0)를 만들어 유효 known_bad 3건과 합성했다. `data/shadow-measurements/combined-known-good-20261210`: known_bad 3/3·known_good 1/1·false_fail 0 → `activation_allowed=true`, `load_shadow_gate` 통과. 단 known_good는 **합성 양성 통제**이며 실제 품질 보장이 아니다(독립 holdout 필요). 합성 케이스 데이터는 Git 제외 `data/shadow-cases/`에 있다.
- **2026-12-10 holdout 계획:** `configs/holdout-20261210.json`(템플릿)과 `docs/01.설계/06-holdout-evaluation[설계].md`를 추가했다. 원문·후보는 Git 제외 `data/holdout/`, 매니페스트·라벨 결정(원문 인용 없이)만 Git에 둔다. 목표는 종류별 known_bad 50·known_good 30이며, 다른 PC 재현은 DB/archive의 `version_id`+`content_sha256` 대조 또는 비공개 번들로 한다.
- **2026-12-10 첫 실제 verified 후보:** 10건 subset `data/pilots/tariff-korea-db-10/ontology-run-5908b870`이 shadow 적대 검증에서 5검사 모두 PASS·red_team 0으로 `verified`(activation false, shadow). 6타입·6관계, 프로그램 오류 0, 생성 1회+검증 6회. 생성 Ollama Cloud(JSON 강제·출력 32000)와 검증 Ollama(16000)로 통과했다.
- **2026-12-10 provider 전환:** 로컬 `.env`의 `LLM_PROVIDER`를 `ollama_cloud`로 바꿨다(모델 `deepseek-v4.1-flash:1017`). OpenAI는 429 no credits로 사용 불가. 생성·검증이 같은 모델이라 `self_check=true`이며, 독립 검증에는 다른 검증 모델이 필요하다. `.env`는 Git 제외다.
- **2026-12-10 검증자 후보:** `gemma4`는 known_bad 3/3을 FAIL시켰지만 합성 known_good의 `causal_direction`을 FAIL("결과로 변화" 인과 단정)해 `false_fail 1`이었다. default는 검증된 `deepseek-v4.1-flash:1017`로 유지한다. `glm-5.3-flash`를 후보로 추가했고 1회 JSON probe는 통과했다(섀도 회귀는 미실행). 후보 목록은 `configs/verifier-roles.json`의 `candidates`에 기록했다.
- **2026-12-10 gemma4 재검증:** 이전 gemma4 실패는 모델 문제가 아니라 **합성 known_good의 관계 문구("결과로 변화")가 인과 단정**이었기 때문이다. 문구를 서술형(보도 연결)으로 고친 뒤 gemma4로 known_bad 3/3·known_good 1/1 → `activation_allowed=true`(`data/shadow-measurements/fbe281e5945b`). gemma4를 검증자 기본으로 승격했다. deepseek는 오염된 known_good에서 통과했으므로 clean known_good 재검증이 필요하다.
- **2026-12-10 검증자 후보 최종:** clean known_good 기준으로 `gemma4`(known_bad 3/3·known_good 1/1, `fbe281e5945b`, 기본)와 `deepseek-v4.1-flash:1017`(3/3·1/1, `2d568fe0bc8e`)은 교체 가능하다. `glm-5.3-flash`는 역할 checks 누락이 반복돼(`18bd2a9124a2`, causal/modality) invalid이므로 교체 불가다.
- **2026-12-10 실제 holdout 선별(400건):** PostgreSQL read-only로 2025-09-01~10-31·oid 009/011/015·관세 키워드 pool 7,098건에서 파일럿 49키를 제외하고 400건(oid 134/133/133, 40그룹)을 선별했다. 비공개 번들 `data/holdout/20261210-tariff/`(SHA-256 `1436562b...`, Git 제외), Git 매니페스트 `configs/holdout-20261210.json`(`status: selection`, 400 식별자·해시, `cases: []`). 라벨은 후보 생성 후 독립 adjudicator가 `pending`에서 확정한다.
- **2026-12-10 holdout batch1 생성·검증:** 400건 중 80건(8그룹×10)으로 온톨로지 후보를 생성(생성 Ollama Cloud deepseek 9회)하고 gemma4 역할 검증 48회를 실행했다. 판정은 `verified` 1(g0), `needs_revision` 7(FAIL 1 또는 red_team). 비공개 산출물 `data/holdout-pilots/20261210-batch1/g0~g7`, 라벨링 패킷 `data/holdout/labeling/20261210-batch1.md`. 잠정 라벨 known_bad 7·known_good 1은 검증자 지적을 원문 구간과 사실 대조한 **제안**으로, 2026-12-10 사용자가 확정해 `configs/holdout-20261210.json` `cases`에 기록했다(status `labeled`).
- **2026-12-10 holdout batch2 생성:** g8~g15(80건)를 생성(생성 8회)하고 gemma4 검증 48회를 실행해 `verified` 1(g10)·`needs_revision` 7을 얻었다. 잠정 라벨 known_bad 7·known_good 1과 패킷 `data/holdout/labeling/20261210-batch2.md`를 `pending_cases`로 기록했고, 2026-12-10 사용자가 확정해 `cases`로 승격했다. 누적 16케이스(known_good 2·known_bad 14, status `labeled`).
- **2026-12-09 gpt-4o 비교:** 온톨로지 `ontology-run-0b504031`은 4타입·4관계, scope/modality FAIL·causal/semantic/redundancy PASS로 `needs_revision`. 보고서 `report-runs/692e25b475db`은 `observed_support_requires_review` 1건으로 `blocked`, 검증 미실행. 모델 교체만으로는 미통과다.
- **2026-12-09 결정적 수정:** observed supported 전망을 partial로 낮추고, 원문에 없는 필수 발언자는 insufficient로 낮춘다. red_team은 구체적 근거가 있을 때만 findings를 남긴다.
- **2026-12-09 수정 후 gpt-4o:** 보고서 `report-runs/a3cc352281dc`은 프로그램 오류 0으로 검증 단계 진입, `needs_revision`(modality·contradiction·coverage FAIL, citation·semantic PASS). 온톨로지 `ontology-run-21d55e9c`은 scope FAIL, causal/semantic/redundancy/modality PASS, red_team findings로 `needs_revision`. 둘 다 미통과.
- **2026-12-09 온톨로지 피드백 루프:** `--verification-attempts 2`로 `ontology-run-d0415b6a` 실행. 1차 findings를 다음 제안 오류로 넘겼고, 2라운드 모두 `needs_revision`, 검증 12회(6+6), 메인 2회.
- **2026-12-09 보고서 피드백 루프:** `report-runs/ab48be888944`에서 수정 1회+검증 2라운드(12회), 둘 다 `needs_revision`. observed·assessment_b가 insufficient로 낮아져 프로그램 오류 0이 됐지만 modality/coverage/red_team 지적이 남았다.
- **2026-12-09 프롬프트·범위 강화:** 보고서 `f3a6088eba55`는 5개 역할 모두 PASS, red_team 소견만 남아 `needs_revision`. 온톨로지 `7fb9f42d`는 domain-specific 4타입·4관계, 5개 역할 모두 PASS, red_team 소견만 남아 `needs_revision`. 온톨로지는 max_attempts 2 소진으로 피드백 2라운드는 실행되지 않았다.
- **2026-12-09 추가 피드백:** 온톨로지 `01ee0c2b`는 2라운드 모두 modality FAIL·red_team 소견으로 `needs_revision`. 보고서 `415f36f03169`는 2차 수정이 notice `policy_scope` 회귀를 만들어 `blocked`였고, 1차 수정 후 후보(5역할 PASS·red_team만)가 여전히 최선이다. 수정 회귀 방지가 필요하다.
- **2026-12-09 수정 회귀 가드:** 보고서 `fd2299bd8651`에서 수정 1회가 `needs_review`(커버리지 회귀)로 떨어져 폐기됐고, 직전 후보가 유지됐다. 최종 `needs_revision`이며, 현재 최선 후보는 여전히 `f3a6088eba55`(5역할 PASS·red_team만)다.
- **2026-12-09 red_team 지적 보강:** 온톨로지 `80ed5d71`은 5역할 PASS·red_team 소견 4건, 피드백은 BudgetExceeded로 폐기됐다. 보고서 `2e39310dbc69`은 modality FAIL·red_team 소견, 수정 1회는 needs_review로 폐기됐다. 프롬프트 보강만으로 red_team을 통과시키지 못했다.
- **2026-12-09 역할별 검증 모델:** `configs/verifier-roles.json`으로 역할별 provider/model과 `verification-calls-{role}.json` 기록을 연결했다. 온톨로지 `e4e14551`은 gpt-4o-mini 역할 5개 모두 FAIL·red_team(gpt-4o) 소견 3건으로 `needs_revision`; `self_check`는 mini 역할 false·red_team true로 기록됐다. mini 검증자는 너무 약해 독립 모델 선택을 다시 해야 한다.
- **2026-12-09 Anthropic 검증자:** `.env` 모델 `claude-haiku-4-5-20251001`은 유효하지만 **Anthropic API 크레딧 부족(400 invalid_request_error)** 으로 구조화 출력·JSON fallback이 모두 실패했다. `ontology-run-4e4bc786`은 fail-closed `needs_revision`, verification error만 기록됐다. 크레딧 충전 또는 다른 provider/model 전환이 필요하다.
- **2026-12-09 gpt-4o-mini 생성·검증:** `ontology-run-a53ca932`은 생성·검증 모두 gpt-4o-mini, self_check=true. 5개 역할 모두 FAIL·red_team 소견 1건, 2라운드 모두 `needs_revision`. mini는 생성·검증 양쪽에서 gpt-4o의 5역할 PASS 수준에 도달하지 못했다.
- **2026-12-09 gpt-4o 생성 + mini 검증:** `ontology-run-33e132d6`은 생성 gpt-4o, 검증 gpt-4o-mini(self_check=false). 5개 역할 모두 FAIL·red_team 1건, feedback BudgetExceeded 폐기, `needs_revision`. mini 검증자는 이 파일럿에서 사용할 수 없는 수준이다.
- **2026-12-09 gpt-4o 검증자 복귀:** `ontology-run-af9453b6`은 5역할 PASS·red_team 소견 3~4건으로 `needs_revision`(self_check=true). 보고서 `7ce7afe9e452`는 초기 modality/red_team, 수정 1회는 blocked로 폐기되어 초기 후보 유지. 최선 보고서는 여전히 `f3a6088eba55`(5역할 PASS·red_team만)다.
- **2026-12-09 3라운드 시도:** `ontology-run-e864c37e`은 gpt-4o, verification-attempts 3으로 실행했으나 **OpenAIRateLimitError** 로 result 없이 `failed_or_budget_stopped`. 최선 온톨로지는 `af9453b6` 유지.
- **2026-12-09 보고서 근거-주장 보정:** `normalize_policy_scope`(notice/agreement/market)와 `normalize_generic_actors`를 추가했다. 선택 구간 문맥에 범위·발언자 표현이 없으면 partial/unspecified 또는 근거 표현으로 낮춘다. `ruff` 통과, `pytest` **168 passed**. live 재실행 `report-runs/1baa56584c53`은 **OpenAIRateLimitError** 로 result 없이 `failed_or_budget_stopped`; red_team 개선 효과는 미확인이다.
- **2026-12-09 rate limit 재시도:** 70초 대기 후 `report-runs/7df80ddd2d88`도 `OpenAIRateLimitError`(호출 1, usage 0)로 중단됐다. 짧은 대기로 해소되지 않아 OpenAI quota·키·rate limit 상태 확인 전 추가 재시도는 중단한다.
- **2026-12-09 NVIDIA NIM 검증 통과:** `f3a6088eba55`에 `normalize_quote_span`·`normalize_policy_scope`·`normalize_generic_actors`를 적용하고, 행별 check_id를 상위 검사로 집계한 뒤 `nvidia/nemotron-3-ultra-550b-a55b`로 검증했다. 6개 검사 모두 PASS·red_team 0·`verified`, activation false(shadow). live는 known_good·8ead/holdout 부재로 미완료다.
- **2026-12-09 온톨로지 NVIDIA 검증:** `af9453b6`의 modality 지적 2건(`TariffImplementation`의 예정 발표 예시 `f2b64f8cc8c4`, `TariffInterpretation`의 단순 보도 예시 `193c88a5ac8b`)을 제거한 후보가 6검사 PASS·red_team 0·`verified`(shadow)를 기록했다. 예시 제거는 현재 수동 후보 보정이며 온톨로지 생성 파이프라인에는 자동 반영되지 않았다.
- **2026-12-09 live 게이트 확인:** `load_shadow_gate(data/shadow-measurements/55e33688e1a8/shadow-measurement.json)`는 `shadow gate did not allow activation`으로 차단됐다. known_good 0/0, `8ead71646576`·holdout 부재가 원인이다.
- **2026-12-09 NVIDIA end-to-end:** 현재 코드로 NVIDIA 생성자+검증자를 실행했다. `dd9d378a9b57`(glm)은 8000토큰 전부 reasoning으로 응답이 비었고, `3a432922dbad`(nemotron)은 3호출 후 `market time_not_in_article`·assessment_a/b insufficient로 검증 전 `blocked`. 생성자 출력 8000·ReportCaller 600초·NVIDIA HTTP 600초로 늘렸다.
- **2026-12-09 assessment 인용 보강:** 선택 단계의 assessment_a/b는 supported였지만 quotes가 여러 발언자를 쉼표로 합쳐 정규화에서 탈락했다. `_first_quote_in`을 선택 구간 `text` 기준으로 바꾸고 가장 긴 단일 발언자/시점을 고르게 했다. `3a432922dbad` 정규화 후보는 프로그램 오류 0·커버리지 0, 검증에서 citation·semantic·modality·contradiction·coverage PASS·red_team 0, causal만 UNKNOWN으로 `needs_revision`이었다. `ruff` 통과, `pytest` 173 passed.
- **2026-12-09 NVIDIA NIM provider:** `LLM_PROVIDER=nvidia`, `NVIDIA_API_KEY`, `NVIDIA_MODEL`을 지원하고 기본 base URL을 `https://integrate.api.nvidia.com/v1`로 추가했다. OpenAI 호환 `ChatOpenAI`를 쓰고 구조화 출력은 JSON 텍스트 fallback으로 처리한다. `.env`는 수정·출력하지 않았고, 실제 NVIDIA 호출은 키 입력 후 미실행이다. `ruff` 통과, `pytest` **170 passed**.
- **2026-12-11 report event holdout:** 07-08월 사건 완결 창에서 600건·30기사×20케이스를 별도 선별했다. event r0 `b329a7ddb055`는 6검사 `verified`(shadow), report 완전 입력 `874252dcc2e4`도 `verified`. 09-10월 랜덤 30기사 r0는 notice/order 부족으로 `needs_review`. `자동차·부품` scope와 automobile validator를 보정했다.
- **2026-12-11 blind 평가 준비:** ontology+report `blind-10`, P1 ontology 5건 패킷을 만들었다. 기존 라벨은 non-blind이며 사람 blind 라벨·`run_shadow` 전이다.
- **2026-12-11 질문 보고서 MVP 기획 문서:** 질문 중심 보고서·활용 사례·서비스·판단 이력 문서 4건과 `docs/index.md`를 추가했다. 구현은 아직 없다.
- **2026-12-11 질문 보고서 MVP 코드 검토:** 관세 기사 번들 로더와 원문 구간 생성 로직을 재사용할 수 있다. 기존 보고서 CLI는 모델 호출과 건별 적대 검증을 전제로 하므로 기사 중심 개인 보고서 작성·저장과 한시 추적 경로는 구현이 필요하다. [임시 기획](docs/02.기획_계획/07-question-report-mvp[임시기획].md) · [후속 인계](docs/handoff/20261211-0128.md)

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
| 문서·설계 | 진행 | `README.md`, `AGENTS.md`, `docs/`, ADR 001~015; 코드 규칙은 `docs/05.가이드/04-code-conventions.md` |
| DB | 이관·검증 완료 | MariaDB 원본 484,297건 → PostgreSQL `newscontext.articles` 484,297건, oid 11종 분포 일치, `langgraph` 체크포인트 테이블 생성 |
| Crawler | 코드 있음, 통합 재검증 전 | `src/crawler/load_news.py` (psycopg) |
| 공통 계약·archive | 시제품 | `contracts.py`, `archive.py` |
| 보고서 파이프라인 | 책임별 분리 + 2단계 추출 | `report_contracts/search/validation/orchestration/render.py`, `run_report`의 select→quotes→patch; select에 후보 evidence 포함 수정 |
| 커버리지 게이트 | 동작 확인 | `coverage_gaps`: supported≥2·non-insufficient≥4·observed/scheduled 중 1개·평가 1개; 최신 실행 gaps 0, 미달 시 `needs_review` |
| 적대 검증·섀도 측정 | CLI shadow·섀도 측정·피드백·역할별 모델 배선 | `verification_*.py`·`run_shadow_measurement.py`·`configs/verifier-roles.json`; 166 테스트 통과; known_bad 2/2 `needs_revision`, 역할별 mini 검증자 한계 확인; live 미완료 |
| Part A 온톨로지 | DB 재구성 후보 보류 | `ontology-run-673fcf41`: 6타입·6관계, 호출 1, 0 오류, 사람 검토 `held`; 원본 `ec8abc24` 검토는 산출물 없어 미완료 |
| Part B 보고서 | 파이프라인 수정·재실행 완료 | `report-runs/e7bb2da12516`: 5 supported·3 partial·0 insufficient, gaps 0; order/observed/assessment_a 3건으로 `blocked` |
| 구조화 출력 | 부분 적용 | openai·anthropic·gemini는 `with_structured_output(include_raw=True)`, 그 외는 JSON 텍스트 |
| FastAPI·React PWA | 미착수 | `src/api`, `frontend` 없음 |
| HITL·checkpoint | **제거(2026-12-10)** | `review_*`·`checkpointing` 삭제, 핵심 루프를 일반 Python 루프로 변경; 적대 검증·섀도 게이트로 대체 |
| 백업·복원 | 범위 제외 | `docs/13` 삭제 |
| CI | 문서만 | `.github/workflows` 없음 |
| 임베딩 | 미착수 | `EMBEDDING_ENABLED=false` |

## 3. 프롬프트 상태

- 정본: `src/newscontext/com/prompts.py` (도메인 중립)
  - 시스템: `# 역할`, `# 규칙`, `# 출력`
  - 사용자: `render_user_prompt`로 `## 한국어 소제목` + `<tag>` 조립
- 파일럿 전용:
  - `run_ontology.py`: `PILOT_QUESTION`, `PILOT_DOMAIN_RULES`
  - `run_report.py`: `PILOT_DOMAIN_RULES`(policy_scope 매핑)
- 가이드: `docs/05.가이드/02-prompt-engineering[가이드].md`
- 실행 기록마다 시스템+사용자 `prompt_hash`가 남는다. 프롬프트 변경 시 이전 실행과 동일 조건이 아니다.

## 4. 최신 실행 결과 (참고)

| 실행 | 상태 | 비고 |
|---|---|---|
| `ontology-run-ec8abc24` | `awaiting_human_review` | 호출 1, 18,188토큰, 오류 0, 타입 6·관계 5 |
| `ontology-run-673fcf41` | `held` | DB 재구성, 호출 1, 오류 0, 타입 6·관계 6; 사전 점검 승인 후보 2·보류/거절 후보 10, `review-worksheet.md` |
| `ontology-run-cda7a800` | `awaiting_human_review` → verification `needs_revision` | 10건 subset, 제안 1회+검증 6회, 검증 예약 112,432, activation false |
| `shadow-measurements/55e33688e1a8` | activation false | known_bad 2/2(needs_revision), known_good 0/0, 8ead·holdout 미확인 |
| `ontology-run-0b504031` | `needs_revision` (gpt-4o) | 4타입·4관계, scope/modality FAIL, causal/semantic/redundancy PASS, red_team findings |
| `report-runs/692e25b475db` | `blocked` (gpt-4o) | observed_support_requires_review 1건, 검증 미실행 |
| `report-runs/a3cc352281dc` | `needs_revision` (gpt-4o, 검증 실행) | 프로그램 오류 0, modality/contradiction/coverage FAIL, citation/semantic PASS |
| `ontology-run-21d55e9c` | `needs_revision` (gpt-4o, 검증 실행) | scope FAIL, 나머지 4검사 PASS, red_team findings |
| `ontology-run-d0415b6a` | `needs_revision` (gpt-4o, 피드백 2라운드) | 제안 2회+검증 12회, 1·2차 모두 needs_revision |
| `report-runs/ab48be888944` | `needs_revision` (gpt-4o, 수정1+검증2) | revision 1회, 검증 12회, observed·assessment_b insufficient, modality/coverage/red_team 지적 |
| `report-runs/f3a6088eba55` | `needs_revision` (gpt-4o, 범위 강화) | 5역할 PASS, red_team 소견 4건만 잔존 — 현재 최선 |
| `ontology-run-7fb9f42d` | `needs_revision` (gpt-4o, 범위 강화) | domain-specific 4타입·4관계, 5역할 PASS, red_team 소견 4건만 잔존 |
| `ontology-run-01ee0c2b` | `needs_revision` (gpt-4o, 피드백 2라운드) | 2라운드 모두 modality FAIL·red_team 소견 |
| `report-runs/415f36f03169` | `blocked` (gpt-4o, 수정 2회) | 2차 수정이 notice policy_scope 회귀로 blocked, 1차 후보가 더 나음 |
| `report-runs/fd2299bd8651` | `awaiting_human_review` → needs_revision (gpt-4o) | 수정 1회가 needs_review로 폐기, 직전 후보 유지. 최선은 `f3a6088eba55` |
| `ontology-run-80ed5d71` | `needs_revision` (gpt-4o, red_team 보강) | 5역할 PASS, red_team 4, 피드백 BudgetExceeded 폐기 |
| `report-runs/2e39310dbc69` | `needs_revision` (gpt-4o, red_team 보강) | modality/red_team 지적, 수정 needs_review 폐기 |
| `ontology-run-e4e14551` | `needs_revision` (역할별 모델) | gpt-4o-mini 역할 5개 FAIL, red_team gpt-4o 소견 3건, self_check false/true 기록 |
| `ontology-run-4e4bc786` | `needs_revision` (Anthropic 검증자) | 400 credit balance too low, 구조화 출력·JSON fallback 실패, fail-closed |
| `ontology-run-a53ca932` | `needs_revision` (gpt-4o-mini 생성·검증) | 5역할 모두 FAIL·red_team 1, self_check true, 2라운드 |
| `ontology-run-33e132d6` | `needs_revision` (gpt-4o 생성 + mini 검증) | 5역할 모두 FAIL·red_team 1, self_check false, feedback 예산 폐기 |
| `ontology-run-af9453b6` | `needs_revision` (gpt-4o 생성·검증) | 5역할 PASS, red_team 3~4건, self_check true |
| `ontology-run-e864c37e` | `failed_or_budget_stopped` | OpenAIRateLimitError, result 없음, 3라운드 재시도 불가 |
| `report-runs/7ce7afe9e452` | `needs_revision` (gpt-4o 생성·검증) | modality/red_team, 수정 1회 blocked 폐기, 최선은 `f3a6088eba55` |
| `f3a6088eba55` normalized / `verification-nvidia-fixed-2` | `verified` (shadow) | 6검사 PASS, red_team 0, activation false; NVIDIA nemotron |
| `af9453b6` fixed / `verification-nvidia-fixed` | `verified` (shadow) | 6검사 PASS, red_team 0, activation false; 잘못 분류된 예시 2건 제거 |
| `shadow-measurements/55e33688e1a8` live gate | `blocked` | shadow gate did not allow activation; known_good 0/0 |
| `report-runs/dd9d378a9b57` | `blocked` (NVIDIA glm 생성) | 8000토큰 전부 reasoning, Selection 응답 빈 문자열 |
| `report-runs/3a432922dbad` | `blocked` (NVIDIA nemotron 생성) | 3호출, market time_not_in_article, assessment_a/b insufficient |
| `3a432922dbad` normalized / `verification-nvidia-assessment-fixed` | `needs_revision` (assessment 보강) | 프로그램 오류 0·커버리지 0, citation/semantic/modality/contradiction/coverage PASS, red_team 0, causal UNKNOWN |
| `report-runs/1baa56584c53` | `failed_or_budget_stopped` | OpenAIRateLimitError, result 없음, 근거-주장 보정 후 live 재검증 미완료 |
| `report-runs/7df80ddd2d88` | `failed_or_budget_stopped` | 70초 후 재시도도 OpenAIRateLimitError, 호출 1·usage 0 |
| `report-runs/8ead71646576` | `awaiting_human_review` | select+quotes+patch 3호출, 31,999토큰, 오류 0, supported 0·partial 3·insufficient 5 → 새 게이트에서는 `needs_review` |
| `report-runs/947032437d88` | `needs_review` | DB 재구성 30건, select+quotes 2호출, 5,087토큰, 전부 insufficient; select evidence 누락 원인 |
| `report-runs/93a37db94187` | `blocked` | 5 supported·3 partial, gaps 0; observed evidence 20→19자리 복사 오류 1건 |
| `report-runs/2a97779d4a09` | `blocked` | 5 supported·3 partial, gaps 0; observed 전망을 시행으로 표시한 의미 오류 1건 |
| `report-runs/e7bb2da12516` | `blocked` | 5 supported·3 partial, gaps 0; order 근거 불일치·observed 전망·assessment_a 인용 3건 |
| `report-runs/135d1547b460` | `blocked` | 기사 단위 검증 후 `actor_not_in_article` 1건 |
| `report-runs/b9a8f386c09d` | `blocked` | 2단계 후 `observed` 시점 1건 |
| `report-runs/57290f3210dc` | `blocked` | 2단계 후 `observed` 시점 1건 |
| `report-runs/61999e9ea037` | `blocked` | patch_shape |
| `report-runs/3f500ce7f9ef` | `blocked` | patch_shape |
| `report-runs/1826207dcd29` | `blocked` | 이전 프롬프트 |
| `report-runs/386460dc420e` | `blocked` | 이전 프롬프트 |

2026-12-08 통합 검증:
- 임시 `postgres:16-alpine`: `PostgresSaver.setup()`, ontology/report interrupt, 별도 프로세스 CLI `--resume` 승인·거절, `run.json`·`review-decision.json` 갱신 확인.
- 실제 프로젝트 DB(`newscontext-pg`): MariaDB/PostgreSQL oid별 건수 일치, `langgraph` 체크포인트 테이블 생성, 합성 스레드 interrupt→별도 프로세스 재개→`delete_thread` 확인.
- 빈 보고서는 `needs_review`와 coverage gaps를 반환하고 review interrupt를 열지 않음 확인.
- 온톨로지 DB 재구성(`ontology-run-673fcf41`): 6타입·6관계 후보를 생성하고 사람 검토를 `held`로 기록. 예시가 한미 범위 밖이거나 인과 방향이 의심되는 항목 다수. `review-worksheet.md`·`review-decisions.json` 보존.
- DB 재구성 실행(`947032437d88`): 슬롯별 후보 12개에도 전부 `insufficient`. 선택 프롬프트가 `candidates` ID만 보내고 `evidence` 원문을 빼먹은 것이 원인.
- 수정 후 재실행(`2a97779d4a09`): 커버리지 통과(5 supported·3 partial·0 insufficient, gaps 0). 남은 차단은 `observed`에 “발효 시 우려” 전망을 실제 시행으로 표시한 의미 오류 1건.
- observed 프롬프트·검증 보강 후 재실행(`e7bb2da12516`): 커버리지 통과는 유지했지만 order 근거 슬롯 불일치·observed 전망 오분류·assessment_a 인용 불일치 3건으로 `blocked`.
- 함께 수정: OpenAI `function_calling`, quotes 부분 행 허용, 12자리 evidence ID와 유일 접두사 보정, 구조화 응답 기록.
- 미확인: 원본 `8ead71646576` 산출물 분석(`data/` 없음), 상위 모델 비교 또는 슬롯별 후보 제약 강화.

`awaiting_verification`(구 `awaiting_human_review`)은 승인·의미 검증 완료가 아니다. 검증 결과는 `verified`/`needs_revision`/`blocked`다. 2026-12-10에 코드·테스트의 상태명을 `awaiting_verification`으로 변경했다(위 표의 과거 실행 기록은 당시 상태명을 유지).

## 5. 핵심 기능 통과 기준

1. 온톨로지: 프로그램 오류 0 + 사람이 원문 excerpt 대조
2. 보고서: 프로그램 오류 0 + 주요 주장 인용 일치 + 사실/전망/정정 구분 + 상충·한계 표시 + 초안 비공개
3. 커버리지: `supported≥2`, `non-insufficient≥4`, `observed`/`scheduled` 중 1개 이상, 평가 슬롯 1개 이상(미달 시 `needs_review`)
4. 둘 다 + 커버리지 통과해야 핵심 기능 체크로 본다. **현재 판정: 미통과(게이트 추가 후 새 실행 전).**

## 6. 실행 명령 (예산 상한 준수)

```powershell
# 온톨로지 (호출 ≤3, 예약 ≤250k)
uv run --no-sync python -m newscontext.ontology.run data/pilots/tariff-korea-20250707-20250807-7e26ad34 --env-file .env --live

# 보고서 (select+quotes+patch ≤4, 예약 ≤250k)
uv run --no-sync python -m newscontext.report.run data/comparisons/raw-vs-web-20261207/stored/input.private.json --env-file .env --live --question "한미 상호관세의 통보·합의·명령·시행 경과와 평가·시장 반응을 회고 분석하라."
```

- 유료 호출은 사용자 승인 후에만 실행한다. 산출물 승인·공개는 LLM 적대 검증 통과 시에만 자동 처리하며(ADR-015), 사람 승인 필수 게이트는 없다. 검증 실패 시 비공개가 기본이다.
- 검증 모드는 기본 shadow다. `--verification off`는 기존 사람 검토 경로, `--verification live`는 통과한 `--shadow-gate`가 필요하다.
- 산출물은 Git 제외 `data/`에 보존된다.

### HITL·체크포인트 제거 (2026-12-10)

- 사람 승인·`interrupt()`·`PostgresSaver`·`--checkpoint/--resume/--decision/--reviewer`를 제거했다. 핵심 루프는 일반 Python 루프로 실행한다.
- 검증은 `--verification shadow|live`와 `--shadow-gate`로 수행한다. `off`(사람 검토) 선택지는 없다.

## 7. 다음 우선순위

**이전 시연 후보(범위 축소 전)**은 관세 번들로 8월 1일자 개인 자료 보고서를 저장하고, 같은 질문에서 8월 2~8일 자료를 이어 읽는 흐름이다. 입력은 목록 날짜 기준 회고 자료이며, 8월 1일 2건과 이후 7건을 로컬에서 읽었다. 8월 8일 자료는 번들에 없다. 이 시연은 모델·검증 게이트·공개 게시를 호출하지 않는 별도 경로로 제안했다.

> 2026-12-09: CLI shadow 게이트·10건 subset·고정 평가셋 섀도 측정(known_bad 2/2) 완료. 다음은 8ead·holdout 확보, 역할별 모델 구성, live 게이트다.

1. (코드 완료, 재실행 대기) **커버리지 게이트**: 기존 0 supported 실행을 `needs_review`로 차단. 실제 보고서 1회 재실행으로 판정 확인
2. 구조화 출력 실제 공급자(openai·anthropic·gemini) 검증, DeepSeek·Ollama 대안 검토
3. (완료) 영속 PostgresSaver + `interrupt()`/`Command(resume=...)` + CLI 재개 경로 — 임시 PG 16에서 setup·별도 프로세스 재개 확인
4. (재실행 완료) 프롬프트 보강 후에도 order/observed/assessment_a 3건 잔존. 상위 모델 비교 또는 행별 후보 제약 강화가 다음 후보
5. `create_agent` Part B는 1~4 이후, 읽기 전용 도구·예산 하네스·고정 baseline 비교를 거쳐 핵심으로 승격
6. DB·Crawler 통합: PostgreSQL 쓰기 실검증 → `article_versions`·해시 스키마 → 그래프/snapshot DDL
7. 이후 FastAPI·PWA·CI
8. **holdout 측정**: 16케이스(batch1·batch2) 라벨 확정 완료. 다음은 **blind 독립 재라벨 + 새 검증 실행(유료)** 으로 activation 근거를 만들고, 필요하면 그룹을 늘린다. 보고서 후보는 별도다.

## 8. 로컬 산출물 (Git 제외, 다른 PC로 복사 필요 시)

- `data/pilots/tariff-korea-20250707-20250807-7e26ad34/ontology-run-*`
- `data/pilots/tariff-korea-db-20261208-small/ontology-run-*` (shadow 실측 subset)
- `data/shadow-measurements/55e33688e1a8/` (고정 평가셋 섀도 측정)
- `data/report-runs/` (기존 blocked 2건 외 `haiku-*`, `ollama-cloud-*` 등 추가 실행 존재)
- `data/comparisons/` (raw-vs-web, deepseek-web)
- `data/temporal-probes/`, `data/temporal-holdout-20261208/`, `data/temporal-frozen-holdout-20261208/`
- `data/holdout/20261210-tariff/` (400건 비공개 번들·매니페스트·워크시트)
- `data/holdout-pilots/20261210-batch1/`·`data/holdout-pilots/20261210-batch2/` (16그룹 후보·검증)
- `data/holdout/labeling/` (batch1·batch2 라벨링 패킷)

- 현재 PC에서 확인한 7일 시연 입력은 `data/pilots/tariff-korea-db-20261208/`의 매니페스트와 기사 번들이다. 다른 PC에서는 Git에 포함되지 않은 로컬 자료를 별도로 가져와야 한다.

일부 산출물은 다른 작업에서 생성되었으며 이 문서에서 상세를 검증하지 않았다.

## 9. 주의

- `.env`, dump, `data/`는 Git에 넣지 않는다. 비밀값을 출력하지 않는다.
- Docker 볼륨은 external이다. 이 PC에서 `newscontext-pgdata`를 새로 만들어 사용 중이며, 새 PC에는 자동 복제되지 않는다.
- 동시에 다른 작업이 파일을 수정할 수 있으므로 커밋 전 `git status`, `git diff`를 확인한다.
- 이 저장소의 `AGENTS.md`는 GitHub 계정·공식 문서 확인 규칙을 포함해 단독으로 동작한다. 상위 `D:\_GIT_PWA\AGENTS.md`가 없는 PC에서도 동일하게 적용된다.
- 리뷰·결정에서는 `AGENTS.md`의 "비판적·적대적 검토" 규칙을 따른다.

## 10. LangChain/LangGraph 공식 지침 준수 점검 (2026-12-08)

공식 문서: [Structured output](https://docs.langchain.com/oss/python/langchain/structured-output), [Checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers), [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [Models](https://docs.langchain.com/oss/python/langchain/models)

| 항목 | 공식 지침 | 현재 구현 | 판정 |
|---|---|---|---|
| 모델 초기화 | `init_chat_model` 권장(직접 클래스도 허용) | `llm.py`에서 공급자 클래스 직접 생성 | 부분 |
| 구조화 출력 | `with_structured_output` 또는 `create_agent(response_format=..., ProviderStrategy/ToolStrategy)` | openai·anthropic·gemini는 `with_structured_output(include_raw=True)`, 그 외는 JSON 텍스트 | **부분 준수** |
| 출력 스키마 | 모델 API가 스키마를 강제 | 지원 공급자는 API 강제, 그 외는 프롬프트에 텍스트 포함 | 부분 |
| StateGraph | `StateGraph`·`add_node`·`add_edge`·`add_conditional_edges`·`compile().invoke` | ontology/report는 일반 루프, temporal 실험만 `StateGraph` | 부분(핵심 경로 미사용) |
| 상태 | `TypedDict`, reducer는 병렬일 때만 | `PilotState`/`RunState`; reducer 없음(병렬 없음) | 준수 |
| Checkpointer | `compile(checkpointer=...)`+`thread_id` | `InMemorySaver`/`PostgresSaver` 제거 | 미사용(제거) |
| Interrupt | `interrupt()`+checkpointer+`Command(resume=...)` | `interrupt()`/`Command(resume=...)` 제거 | 미사용(제거) |
| Agent | `create_agent`+tools+`response_format` | Part B Agent 미구현 | 미구현(범위) |
| 재시도 | SDK retry 기본, 필요 시 조정 | `max_retries=0`+파이프라인 상한 | 준수(의도) |
| recursion limit | 루프 그래프에 상한 | ontology/report 16 | 준수 |
| tracing | LangSmith 선택 | `tracing_context(enabled=False)` | 준수 |

요약: **LangGraph 그래프 구성·구조화 출력·영속 PostgresSaver·`interrupt()`/`Command(resume=...)` 경로는 구현했고, 임시 PostgreSQL 16에서 ontology/report CLI 재개를 별도 프로세스로 확인했다.** 실제 코퍼스·모델 보고서 재실행과 `create_agent`는 여전히 미적용·미확인이다. 실무 주의점은 [docs/19](docs/05.가이드/03-langchain-langgraph-pitfalls[가이드].md)를 따른다.

## 2026-12-11 관심 주제 추적 범위 축소

- 현재 대상은 사용자 지정 기준일 이후의 개인 관심 주제 추적이다. 공개 홈·주요 이슈 검색·가져오기는 향후 범위다.
- 오늘 보고서 선행 없이 주제·기준일·종료 시각으로 등록한다. 상세 범위는 07번 임시 기획과 05번 질문 추적 연구에 반영했다.
- 기준일 포함·종료 시각 미포함, 발행 시각 미확인 별도 표시, 버전 보존·중복 방지·실행 실패 구분을 제안했다. 구현·실행 검증은 아직 하지 않았다.

- 개인 추적 화면 기획: `08-expectation-observation-screen[화면기획].md`에 자료 확보 상태와 비교 판정 분리, 유형별 비교 카드, 변화 이력, 모바일·종이 출력 구성을 제안했다. UI 구현·사용성 검증은 미실행이다.

## 2026-12-18 온톨로지 학습 기록

- `docs/ontology/`에 기존 학습 원문과 대화 10~17을 누적하고 체크포인트를 갱신했다. 현재는 개념화 도입의 발표·계획된 건설 구분 질문에 답변 대기다.
- 주요 용어 표는 유지하며 이후 학습은 온톨로지에 한정한다. 지식그래프·구현 기술 확장은 보류한다.
- 연구 문서 06에 3차 검토와 실제 기사 3건 수작업 비교·검증 한계를 기록했다. 성능 우위를 입증한 실험은 아니다.
- 문서 변경만 커밋 대상으로 선정했다. 기존 검증 코드·설정·테스트 변경은 제외했다.

## 2026-12-18 종료 검증

- `uv run --no-sync ruff check .`: 통과.
- `uv run --no-sync pytest -q --basetemp=.pytest_tmp_close_20261218`: 195 passed (41.63s). 기존 미커밋 코드도 포함한 작업 트리 검사이며 해당 코드는 커밋에서 제외한다.
- `uv run --no-sync newscontext-pilot schemas`: 과거 newscontext.cli 진입점 오류 후 `uv sync --locked --offline --inexact --reinstall-package newscontext`로 로컬 설치 갱신, 재실행 통과. 소스·lock 변경 없음.
- 학습 재개: docs/ontology/learning_status.md → 대화 17의 발표/계획된 건설 구분. 대화 18은 종료 기록이다.
- 제외·보존: com/llm.py 변경, labeling/objective 모듈·테스트·holdout-objective 설정.

## 2026-12-18 학습 지침 정본 병합

- AGENTS.md에 온톨로지 학습 원문 누적·체크포인트 갱신·재개 규칙을 병합했다. 기존 규칙은 보존하고 동적 체크포인트를 기준으로 삼았다.
- 부록은 위치 안내로 전환하고 INSTALL.md·학습 목차를 갱신했다. 대화 20 기록, 실제 학습 재개는 대화 17이다.
- 문서 작업으로 링크·추가 보존·형식 검사를 수행했다. 기존 소스 변경은 제외한다.

## 2026-12-19 온톨로지 학습과 작업 지침 정리

- AGENTS.md에 공통 원칙과 문서 색인을 남기고 개발·협업·온톨로지 학습 지침을 docs/05.가이드/06~08 문서로 분리했다. 학습 지도자의 역할, 답변 전 적대적 검토, 오타 교정과 원문 자동 기록 절차를 명시했다.
- docs/ontology/의 12단계 계획을 통일하고 대화 21~52를 기록했다. STEP 07 의미론의 기초 학습을 마치고 STEP 08-1 공리에서 전제의 채택과 검증을 구분했다.
- 다음 학습은 [체크포인트](docs/ontology/learning_status.md)와 [대화 52](docs/ontology/09.Axiom_and_Constraint.md)를 읽고 구매팀의 의도에 맞게 공리의 조건을 다시 쓰는 질문에서 재개한다. 사용자 답변은 아직 없으며 제약조건은 다루지 않았다.
- 문서 검증으로 로컬 링크와 앵커, 대화 01~52의 연속성, 로드맵과 체크포인트, 비밀값 패턴 및 `git diff --check`를 확인했다. 코드 변경이 없어 코드 테스트·DB·수집·LLM 호출은 실행하지 않았다.

## 2026-12-20 온톨로지 학습 종료

- 대화 53~65에서 공리의 필요조건·충분조건, 제약조건의 충족·위반·미확인, 계약 시점과 검증 시점을 검토했다.
- 대화 66에서 STEP 09-1 추론을 도입했다. 다음 세션에는 [체크포인트](docs/ontology/learning_status.md)를 따라 STEP 09-1 도입부터 다시 시작한다.
- `uv sync --locked`, Ruff, pytest 184개, 스키마 출력 검증을 통과했다.
