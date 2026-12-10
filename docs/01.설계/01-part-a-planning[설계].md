# Part A 기획·설계: LLM 기반 온톨로지와 지식그래프

> **현재 진행 기준(2026-12-07):** 큰 흐름과 최소 원칙을 먼저 구현하고 작은 기사 표본의 실패 사례로 보강한다. 아래 세부 필드·API·클래스·분기는 구현 후보이며 모두를 선행 확정하지 않는다. 근거·시간·버전·권한 경계는 유지하되, 온톨로지·보고서의 사람 승인 게이트는 [ADR-015](../04.결정_감사/01-implementation-decisions[결정기록].md)의 LLM 적대 검증으로 대체한다. 기준은 [README](../../README.md)의 “현재 진행 기준”이다.

상태: 구현 전 설계. 이 문서는 전문 에이전트의 기획·방법론·아키텍처 검토를 반영하는 문서이며, 실행 앱의 전문가 검색·팀 편성 시스템을 정의하지 않습니다.

## 1. 3단계 책임과 목표

| 단계 | 책임 | 산출물 |
|---|---|---|
| Crawler | 경제뉴스 수집·파싱·정규화·불변 원문 버전 저장 | 기사·원문 버전·시간·수집 이력 |
| Part A | LLM 온톨로지 설계와 KG 추출·검증·정합화·적재 | 승인 온톨로지·분석 계약·검증된 KG와 manifest |
| Part B | Part A 자료로 근거 탐색·분석·심층 리서치 보고서 작성 | 문장별 출처가 연결된 보고서·Markdown |

Part A는 Part B가 보고서를 작성할 수 있는 지식 기반을 만드는 단계입니다. Part B는 KG를 새로 추출·적재하거나 승인된 온톨로지를 자동 수정하지 않습니다. 미추출 정보는 Part B가 허용 원문에서 기존 계약 안으로 제한 보강할 수 있습니다. 원문 부재·새 스키마 필요·KG 오류는 Part A 보완으로 구분하며, snapshot 변경이 필요하면 새 보고서 작업을 시작합니다.

## 2. 요구사항과 업무 질문

경제뉴스만으로 이슈·기업·기관·업종·사건·기사에 보도된 반응을 표현하고 가격 원천은 수집하지 않습니다. 임베딩은 스키마·동일 대상 후보 검색에 조건부 도입하며 pgvector와 프로그램 검증을 사용합니다. [검색 설계](02-embedding-retrieval[설계].md). 초기 업무 질문은 다음과 같습니다.

- 어떤 이슈가 어떤 기업·업종과 언제 연결되어 보도되었는가?
- 기사에 관측된 움직임·전망·해석이 어떻게 표현되었는가?
- 사건 전후 어떤 후속 보도·상충 주장이 존재하는가?
- 기사에서 누가 무엇을 원인·배경으로 설명하는가?
- 어떤 원문 구간이 각 주장을 지지하며 무엇을 확인할 수 없는가?

시간·맥락·보도된 인과 설명을 우선 지원하고 규칙 도출·관계 가설은 후속 기능으로 구분합니다. 실제 개입 효과 추정은 뉴스만으로 지원하지 않습니다.

## 3. Part A 내부 흐름

현재는 작은 표본과 대표 질문으로 `AI 최소 온톨로지 제안 → LLM 적대 검증 → 최소 베이스 KG 구축`을 먼저 연결합니다. 모든 타입·필드·관계를 미리 확정하거나 전량 원문을 모두 KG로 추출하지 않습니다. Agent는 필요한 개념과 추출 범위를 제안하고, 적대 검증기가 사례·근거로 인과 방향·범위·의미를 판정합니다(ADR-015). 제안 출력과 기사 추출 출력은 구분하되 구체적인 클래스 필드는 표본 구현에서 보강합니다.

### 적대 검증기가 판단할 수 있는 근거 제공

시스템은 판단 대상·변경 전후·필요 이유·원문 구간과 문맥/출처·실제 검사 결과·반례/미확인·영향을 검증 카드로 모읍니다. LLM 적대 검증기는 이 카드를 입력으로 항목별 `PASS`/`FAIL`/`UNKNOWN`과 근거 문장을 남기며, 사람의 승인·거절·보류 대신 자동 판정을 낸다. 검사 미실행을 통과로 표시하지 않고, 근거 없는 후보는 `FAIL`/`UNKNOWN`으로 둔다. 자동 통과/적대 검증의 세부 기준은 실험으로 조정하되 실패 시 기본값은 비공개·비적재다.

### 최소 베이스와 원문 인계

ready는 선택한 베이스 구축 범위의 검증 완료이지 원문의 모든 정보 추출 완료가 아닙니다. corpus manifest가 허용하는 원문 범위와 실제 KG 추출 범위를 구분하여 미추출 원문도 검색할 수 있게 합니다. 구체적 최소 타입 목록·필드·저장 방식은 표본 결과로 보강합니다.

구현 참조는 [논문·GitHub 계획](../02.기획_계획/03-reference-implementation-plan[계획].md)의 A01~A08이며 실제 파일·license 확인은 [소스 감사](../04.결정_감사/02-source-audit[감사기록].md)를 따릅니다. LLMs4OL의 타입/계층/관계 분해, EDC의 Extract/Define/Canonicalize, CQ4OE·Text2KGBench의 분리 평가를 기본으로 둡니다. Multi-Agent·AutoSchemaKG·KGGen·OntoExtend는 후보 생성·역할 분리·정합화·기존 스키마 확장의 비교 실험입니다. OWL/SHACL 원형과 우리 property graph 계약을 동일하게 취급하지 않습니다.

### A1. 온톨로지·분석 계약 설계

`define_questions → select_samples → propose_ontology → normalize_schema → validate_schema → adversarial_verify_ontology → approve_ontology`

LLM은 표본·업무 질문으로 타입·관계·속성·제약 후보를 생성합니다. 프로그램은 타입·참조·관계 domain/range·단위·필수 근거·질문 표현 가능성을 검증합니다. 이어 적대 검증기가 인과 방향 일치·범위 포함·의미 지지·중복 경계·양태/시간을 판정하고, 모든 필수 항목이 `PASS`일 때만 `approve_ontology`로 자동 승인합니다(ADR-015). 사람 승인 단계는 두지 않습니다. 승인된 기존 스키마를 재사용할 수 있으며 매 기사마다 스키마를 재설계하지 않습니다.

`ontology_version`은 데이터 모델 버전, `analysis_contract_version`은 질문 범위·근거 정책·보고서 절·허용 도구·예산·평가를 포함하는 버전입니다. 승인 시 두 버전과 내용 해시를 고정합니다. 새 후보와 승인된 버전을 구분합니다.

### A2. 지식 추출·검증

`load_article_version → load_approved_contract → filter_topic → split_article → extract_candidates → validate_candidates`

고정 구조 추출에는 LangChain 모델의 구조화 출력을 우선 사용합니다. Pydantic 형식 검증과 실제 근거·단위·시간 의미 검사는 별개입니다. 추출 결과는 reported/derived/hypothesis, 관측 보도/전망/해석, 긍정/부정/불확실성을 보존합니다. 알 수 없는 값은 null과 unresolved로 남깁니다.

문단의 offset을 원문 전체 offset으로 변환하고 특정 normalization_version의 `[start,end)`와 인용이 일치하는지 검사합니다. 기사 지시문을 시스템 명령으로 실행하지 않습니다. 근거 없는 후보는 KG 확정 결과에 넣지 않습니다.

### A3. 정합화·검토·적재

선택 임베딩이 활성화되면 기존 별칭/키워드와 관계 정의 vector top-k로 후보를 찾고 EDC식 LLM 선택/거절 및 시간·domain/range·근거 검증을 수행합니다. AutoSchemaKG/KGGen의 병합 결과를 그대로 확정하지 않습니다. 후보 집합이 작은 경우 메모리 검색과 pgvector를 비교하고 전체 모델·FAISS stack을 무조건 도입하지 않습니다.

`load_aliases → canonicalize_entities → resolve_event_candidates → revalidate_references → adversarial_verify_ontology → build_graph_batch → write_graph_batch`

별칭·기간·참여자·수치를 비교하되 동명 대상과 모호한 사건은 보류합니다. 문서별 Claim과 공통 Event는 분리하고 다른 기사에 같은 문장이 있다는 이유만으로 독립 검증 사실로 승격하지 않습니다. 기사에 귀속된 원인 설명은 REPORTED_CAUSE로 표현합니다.

로컬 PostgreSQL은 원문·검증 결과·적재 입력의 정본이며 지식그래프도 같은 DB의 그래프 테이블(노드·관계·snapshot membership)에 둡니다([README 그래프 저장 방침](../../README.md), 2026-11-17). 논리 참조·소속·삭제 제한은 프로그램이 검사하고 FK를 생성하지 않습니다. 그래프 쓰기는 고유 ID·멱등 키로 제어하고, `write_graph_batch`가 그래프 upsert와 `graph_batch` 완료 기록을 한 트랜잭션으로 커밋합니다([README 단계명·상태값 정본](../../README.md)). checkpoint와 업무 쓰기의 자동 원자성은 가정하지 않습니다.

### A4. Part B 인계 자료 확정

`verify_graph_batch → freeze_kg_manifest → validate_report_readiness → publish_kg_snapshot`

인계는 `analysis_contract_version`, `ontology_version`, `kg_snapshot_id`와 corpus manifest·적재 버전·근거 상태를 포함합니다. snapshot은 그래프 DB의 물리 스냅샷이 아니라 **보고서 입력을 고정하는 논리 manifest**입니다. 각 구성요소의 ID·해시·버전을 PostgreSQL에 보관하며 조회는 snapshot의 허용 범위에 한정합니다. 입력을 재현할 수 없는 최신 속성 덮어쓰기는 피합니다.

상태는 building/validating/ready/withdrawn/failed로 두고 ready 자료만 Part B가 사용합니다. 공개 보고서가 참조한 원문·Claim·근거는 다른 프로젝트의 정정 작업으로 조용히 삭제되지 않도록 합니다. 정정 시 새 snapshot과 보고서 버전을 생성하고 기존 결과의 공개 유효성은 별도 검토합니다.

## 4. 최소 모델과 저장 계약

| 데이터 | 역할 |
|---|---|
| ArticleVersion·Document | 불변 원문·해시·발행/수집/사건 시각의 근거 |
| Entity·Event·Issue | 대상·사건·이슈의 정규 식별 |
| Claim·Evidence | 원문에 귀속된 주장·필드별 인용·양태·상태 |
| AnalysisContract·OntologyVersion | 추출·분석·보고서 작성 계약 |
| KGSnapshot·Manifest | 보고서에 사용 가능한 KG·원문·검증 결과 집합 |

PostgreSQL에는 analysis_contract_versions/reviews, ontology_versions/reviews, processing_jobs, extraction_results, kg_snapshots, kg_snapshot_items를 저장합니다. 참조 컬럼에는 일반/고유 인덱스를 두고 PK·프로젝트 소속·버전 존재를 공통 함수에서 검사합니다. Agent 역할 카탈로그나 ResearchPlan 저장소는 도입하지 않습니다.

## 5. LangGraph와 Agent 경계

A1 후보 생성·A2 구조화 추출은 LLM을 사용하는 단계이며 자동으로 자율 Agent라 부르지 않습니다. 등록된 도구 중 추가 표본·개체 조회나 근거 확인을 모델이 선택할 때에만 제한된 Agent로 정의합니다. 함수 파이프라인과 StateGraph가 순서·조건 분기·예산·검증 대기·재개를 제어합니다.

동일 작업의 thread_id와 입력 해시·코드/모델/프롬프트 버전을 보존합니다. 체크포인트는 로컬 PostgreSQL의 langgraph 스키마에 저장합니다. 검증 대상(후보·입력·모델·프롬프트)이 바뀌면 재검증하고 외부 쓰기는 재실행에도 중복되지 않도록 합니다. 프로그램 삭제·승인·공개는 Agent의 자유 도구로 제공하지 않습니다.

## 6. 관리자 기능과 API

Part A 화면은 온톨로지/분석 계약 설계, 표본 비교, 추출 실행, 근거 오류, 개체/사건 정합화·적대 검증 결과, 적재 상태, snapshot 확정, Part A 초기화로 구성합니다. 승인은 적대 검증 통과로 자동 처리하며 사람 승인 화면을 두지 않습니다. Part B는 ready snapshot 선택과 보고서 생성·적대 검증·자동 공개에 집중합니다.

| API 초안 (로컬 관리자 전용) | 목적 |
|---|---|
| POST /admin/analysis-contracts | 질문 범위·근거·평가 계약 후보 등록 |
| POST /admin/analysis-contracts/{id}/verify | 후보 해시·참조 확인 후 LLM 적대 검증 실행, 전 항목 통과 시 자동 승인 |
| POST /processing-jobs | 원문·검증된 계약 기준 KG 생성 작업 등록 |
| GET /processing-jobs/{id} | 추출·검증·정합화·적재 상태 |
| POST /admin/kg-snapshots | 특정 적재 결과·원문으로 manifest 생성·검증 |
| GET /admin/kg-snapshots/{id} | 상태·버전·보고서 영향 조회 |
| POST /research-jobs | Part B에서 검증된 계약·ready snapshot·개별 brief로 보고서 생성 |

관리 API는 `local_admin`에서만 등록합니다. 보고서 화면과 Markdown 출력은 검토된 인용과 방법 요약만 포함하며 내부 프롬프트·비밀값은 노출하지 않습니다.

### 원문 변경과 프로그램 재처리 구분 — 2026-12-07 결정

수정 전·후 원문과 각 Claim·Evidence는 보도 이력으로 함께 보존하고 관측한 버전 순서·변경 내용·명시적 정정 여부를 연결합니다. 수집 시각을 실제 수정 시각으로 단정하지 않습니다. 수정본이 나왔다고 이전 보도의 인지·영향이 사라졌다고 해석하지 않습니다.

같은 원문의 대표 추출 결과 선택은 README의 `(project_id, article_version_id, analysis_contract_version, ontology_version)` 범위와 목표 처리 번호로 제어합니다. 번호 증가는 작업 등록 시 부모 행 잠금 안에서 수행하고 재시도는 같은 번호를 유지합니다. 적재 시 유효 실행 토큰과 필수 검증(적대 검증 통과 포함)을 확인하며, 결과 이력 저장과 대표 포인터 교체를 구분합니다. 목표 번호 불일치 결과는 이력으로 보존하고 대표 포인터는 바꾸지 않습니다. 무효 실행 토큰·초기화 세대의 쓰기는 거부합니다. 비교·포인터 교체·완료 기록은 같은 트랜잭션에서 수행합니다. 새 처리 실패 시 기존 대표 결과를 이전 기준으로 표시하고 자동 승격하지 않습니다. snapshot은 결과 ID와 처리 번호까지 고정합니다.

## 7. 삭제·재작업·복구

선택 범위 또는 프로젝트의 Part A 후보·검증된 계약·추출·KG·snapshot을 삭제하고 재생성할 수 있습니다. 먼저 연결된 Part B 보고서·작업·공개 영향과 공유 노드 범위를 계산합니다. 관련 공개 보고서를 철회하고 A/B 작업을 중지한 뒤 자식부터 정리합니다. Crawler 원문과 삭제 범위 밖 공유 근거·소스 설정은 보존합니다.

삭제 중 실패는 재개 가능해야 하고 삭제 완료 전에 자동 재생성을 시작하지 않습니다. 상세 잠금·checkpoint 삭제·공개 철회는 시퀀스 설계를 따릅니다.

## 8. 구현 순서와 통과 기준

A1 최소 온톨로지·분석 계약 → 고정 표본 추출 → 근거 검증 → 정합화 → 멱등 적재 → ready snapshot → Part B의 보고서 한 편 순서로 구현합니다. 실패 재개·초기화는 실제 표본으로 검증합니다.

필수 검증은 미검증(적대 검증 실패·미실행) 계약 차단, 인용 offset·의미 지지, 부정/전망 구분, 날짜·단위, 잘못된 병합, 재실행 중복, 동시 저장/삭제, snapshot 재현, ready 이전 B 진입 차단, 원문 정정 영향, 공개 보고서 참조 무결성입니다. 정량 품질은 사람 정답 표본과 baseline 비교로 평가하고 현재 수치 성능을 주장하지 않습니다.

자동 승인·공개는 역할 분리 적대 검증(Scope·Causal·Citation·Modality·Red-team·Arbiter)이 사전 등록 지표를 **섀도 모드**에서 통과한 뒤에만 켭니다. 최소 조건은 알려진 나쁜 후보 `FAIL` 재현율 100%, 미사용 holdout 재현, fail-closed·롤백·kill switch 유지입니다(ADR-015).

관련 문서: [보고서 출력](03-report-output[설계].md), [분석 방법론](../03.연구_분석/01-research-approach[연구].md), [기술 스택](../03.연구_분석/02-tech-stack-analysis[분석].md), [시퀀스](../06.다이어그램/01-sequences[다이어그램].md), [CI/CD](../07.운영_실험/01-ci-cd[구현].md).


### 정책 진행의 세 날짜 — 2026-12-07 결정

Part A는 policy_id와 단계별 사건·Claim·Evidence를 연결한다. 같은 정책의 진행을 잘못된 기사 수정이나 중복 사건으로 병합하지 않는다. 예정/발생 보도를 구분하고 단계별 근거·정밀도를 보존한다. 연기·변경·취소 이력을 유지하며 미확인 날짜를 채우지 않는다. 세 단계의 존재·서로 다른 날짜·관측 순서를 강제하지 않고 단계적 시행도 허용한다. 보고서의 snapshot·cutoff를 유지하고 시간적 선후를 시장 인과효과로 해석하지 않는다. 상세 계약은 README의 “정책 진행 축: 발표·확정·시행” 및 ADR-003을 따른다.


전체 Agent 파이프라인 연결은 [09 실행 구조 설계의 첫 종단 실험](04-agent-runtime-design[설계].md)을 기준으로 관리한다. 이 문서는 해당 단계의 범위·책임만 설명하며 전체 흐름을 중복 정의하지 않는다.


### 온톨로지·추출 검증 Loop — 2026-12-07

[09 실행 설계의 공통 Loop 기준](04-agent-runtime-design[설계].md)을 따른다. 최초 생성 포함 기본 3회·최대 5회이며 통과 즉시 종료한다. 4~5회는 검사상 개선·수정 가능성·전체 예산이 모두 확인된 경우만 허용한다. 오류 부분만 수정하고 동일 오류 반복·개선 없음·예산 소진 시 조기 종료한다. LLM 적대 검증은 같은 Loop 예산 안에서 반복하며 재개해도 횟수를 초기화하지 않는다. 미해결·검증 실패 결과는 한계·보류/실패로 남기고 자동 승인·공개하지 않는다. 하위 호출도 전체 실행 예산에 합산한다.
