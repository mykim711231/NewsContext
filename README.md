# NewsContext 프로젝트 기획서

경제뉴스의 이슈·사건·기업·업종·보도된 시장 반응을 구조화하고, 시간 흐름과 관계를 분석하여 원문 근거를 추적할 수 있는 **심층 리서치 보고서**를 작성하는 AI Agent 시스템입니다. 현재는 오프라인 스키마·근거·archive 검증 도구를 구현한 단계이며, Crawler·Agent·API·PWA 본체는 구현 전입니다.

> 작성일: 2026-11-13 · 상태: 기초 검증 도구 구현, 본 파이프라인 설계. 아래 폴더·스키마·API·일정은 구현 계획이며, 기술 버전과 성능은 구현 과정에서 검증합니다.

## 현재 진행 기준 — 큰 흐름부터 구현 (2026-12-07)

**원문 수집 → AI의 최소 온톨로지 제안 → LLM 적대 검증 → 베이스 KG 구축 → 사용자 질문 → 필요한 원문 보강 → 보고서·지도 제공**

- 모든 의미 정보를 처음부터 KG에 만들지 않는다. 공통 핵심 정보부터 시작하되 구체적 타입·필드·사전 추출 범위는 작은 기사 표본으로 검증하며 보강한다.
- AI에게 목적·근거 보존·중복/과잉 정의 방지 지침을 주고 후보를 받는다. LLM 적대 검증기가 원문과 비교한 핵심 근거로 판정하며, 모든 클래스·필드의 선행 확정을 구현 진입 조건으로 삼지 않는다.
- 검증에는 판단 대상, 제안/변경 차이, 원문 문맥·출처, 실제 검사 결과, 반례·미확인, 적용 영향을 자동으로 모아 제시한다. 적대 검증기가 항목별 `PASS`/`FAIL`/`UNKNOWN`과 근거를 남기며, 사람 승인·거절·보류 단계는 두지 않는다(ADR-015). AI의 설명을 검증 통과로 대신하지 않는다.
- 질문에 부족한 정보는 고정된 허용 원문과 기존 계약 안에서 제한 추출·검증해 보고서 입력으로 보존한다. 새 원문·새 의미 정의가 필요할 때 Part A 보완을 요청한다.
- 클래스 세부 필드, 상세 DDL·API·자동 통과 임계값은 구현하면서 정한다. 별도 보강 KG·유사도 병합·자동 승격은 실측 필요성이 확인될 때까지 보류한다.
- 기존 근거·시간·버전·권한·안전한 재처리 원칙은 유지한다. 아래 세부 설계는 구현 후보/검증 항목으로 읽으며 구현 완료를 뜻하지 않는다.
- 다음 작업은 작은 표본으로 위 흐름을 한 번 연결하고 소요시간·비용·근거 정확성·답변 충족도를 확인하는 것이다. 온톨로지·보고서는 LLM 적대 검증을 통과할 때만 자동 승인·공개하고, 실패·미확인 시 비공개를 유지한다(ADR-015).

첫 종단 실험은 **관세 정책 변화 1개·기존 기사 약 20건·보고서 1편·간단한 지도**로 확정했습니다. 구체적 정책·기간은 후보 기사 확인 후 정합니다. [실험 범위](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)를 따르며 현재는 선정·실행 전입니다.

기본 온톨로지/베이스 KG와 검토 지원은 [Part A 설계](docs/01.설계/01-part-a-planning[설계].md), 질문별 보강과 지도는 [사용자 질문 기반 설계](docs/01.설계/05-interactive-research-report[설계].md)를 참조한다.

## 1. 목적과 범위

기사 단위 검색에서 한 걸음 나아가 “어떤 기관이 언제 무엇을 했으며, 어느 기사가 이를 뒷받침하는가?”를 확인할 수 있도록 합니다. 원문 저장과 지식그래프(노드·관계 테이블) 모두 로컬 PostgreSQL이 담당하고 LangChain과 LangGraph를 이용해 추출·검증·재처리 흐름을 구성합니다.

최종 산출물은 **이슈 하나·분석 기간 하나에 대한 근거 기반 심층 리서치 보고서**입니다. KG·검색·타임라인은 보고서 작성과 검증을 지원합니다. MVP는 로컬 Agent가 보고서를 생성하고 LLM 적대 검증 통과 시 자동 공개한 뒤 PWA에서 열람·Markdown 다운로드하도록 합니다. PDF는 후속 확장입니다. 구성·생성 흐름·공개 기준은 [리서치 보고서 출력 설계](docs/01.설계/03-report-output[설계].md)를 기준으로 합니다.

주요 사용자는 경제 뉴스를 조사하는 학습자와 리서치 담당자입니다. MVP는 로컬 환경의 본체(수집·Part A·Part B·관리자 조작)를 구현합니다.

**저장소 기준(2026-11-17 정리):** 정본(source of truth)은 **로컬 PostgreSQL**(원문·버전·작업 이력·체크포인트·지식그래프)과 로컬 파일 archive입니다. 지식그래프는 같은 로컬 PostgreSQL의 그래프 테이블과 고정 SQL 조회로 읽습니다([그래프 저장 방침](#그래프-저장-방침-postgresql-테이블-2026-11-17-결정)).

대상 corpus는 네이버의 매일경제·서울경제·한국경제 **2년치 뉴스**를 후보로 검토합니다. 정확한 기간·섹션·실제 접근 가능성·전체 기사량은 표본으로 먼저 확인합니다. 임베딩은 선행 필수 기능이 아니라 **임베딩 없는 KG·보고서의 성과와 검색 누락을 측정한 뒤** 도입 여부를 결정합니다. 2년 전량의 무료 DB 적재는 보장하지 않으며 선별된 활성 분석 집합으로 MVP를 시작합니다. 저장 구조는 **로컬 본체(전량 원문·전체 파이프라인)** 하나로 구현합니다. 수집량·용량·시간의 가정과 실험 단계는 [corpus 타당성 검토](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)에 정리했습니다.

| 구분 | MVP 범위 | 후속 확장 |
|---|---|---|
| 수집 | 지정 언론사·날짜·페이지 범위의 뉴스 수집 | 정기 수집, 추가 매체·공식 데이터 연동 |
| 주제 | 경제 이슈·관련 기업/업종·기사에 보도된 시장 반응 | 주제별 추출 범위 확대 |
| 저장 | 기사 원문·수정 버전·처리 이력 보존 | 장기 보관 정책, 대량 처리 |
| 지식그래프 | 이슈·기관·기업·업종·사건·시장 반응 주장·원문 근거 연결 | 시간·규칙·다중 경로 분석 고도화 |
| 조회 | 기사 검색·사건 타임라인·전후 맥락·보도된 인과 설명 | 규칙 추론·관계 후보·그래프 근거 요약 |
| 최종 산출물 | 출처가 연결된 심층 보고서·PWA 열람·Markdown 다운로드 | PDF·보고서 비교·주기적 갱신 |

기사만으로 실제 인과효과나 투자 판단을 확정하지 않습니다. 기사에 없는 날짜·의도·관계는 추측해 채우지 않으며, 불명확한 값은 미확정으로 남깁니다.

분석 개념은 **Temporal Analysis / Context Awareness / Logical Reasoning / Knowledge Discovery / Causal Relation Analysis / Causal Inference**의 여섯 축으로 정의합니다. 앞의 다섯 축은 뉴스 기반 분석의 구현 범위로 단계적으로 접근하고, Causal Inference는 별도 관측·개입 데이터와 식별 가정이 필요한 후속 연구로 둡니다. 구현 방법·근거 수준·평가 기준은 [연구 접근과 분석 개념](docs/03.연구_분석/01-research-approach[연구].md)에 정리했습니다. Temporal Analysis는 우선 뉴스 사건의 시간 변화이며 수치 시계열 예측을 뜻하지 않습니다.

### 핵심 사용자 시나리오

1. 관리자가 언론사와 수집 기간을 지정하면 기사가 저장되고 수집 결과를 확인합니다.
2. Part A에서 LLM과 표본 기사를 활용해 온톨로지·분석 계약을 설계·검증하고, 적대 검증 통과 시 자동 승인합니다.
3. Part A가 기사에서 이슈·대상·사건·보도 반응·근거를 추출하고 검증·정합화·KG 적재를 완료하여 ready snapshot을 발행합니다.
4. 관리자가 연구 질문·대상·기간·정보 기준 시점을 지정하면 Part B의 Agent가 근거를 탐색·비교하고 보고서를 작성합니다.
5. 보고서의 인용·주장·상충 정보·한계를 검증하고 LLM 적대 검증 통과 시 자동 공개합니다. 사용자는 PWA에서 보고서와 원문 근거를 확인하고 Markdown을 내려받습니다.
6. 실패한 작업은 실패 단계에서 재개하고, 수정된 기사·분석 설정은 새 보고서 버전으로 처리합니다.

## 2. 전체 구성

프로젝트의 업무 프로세스는 **Crawler → Part A → Part B의 3단계**로 정의합니다. DB·API·관리자 화면·평가는 이 3단계를 지원하는 공통 기능입니다.

| 단계 | 목적 | 함수 파이프라인 | 산출물·다음 단계 진입 조건 |
|---|---|---|---|
| 1. Crawler | 뉴스 원문 수집·정제·버전 저장 | 범위 검증 → 목록 수집 → 본문 파싱 → 정규화 → 버전 저장 | 로컬 PostgreSQL 원문 버전·수집 이력 |
| 2. Part A | LLM 기반 온톨로지 설계·KG 구축·검증 | 질문/분석 계약 → 온톨로지 후보·적대 검증·승인 → 기사 추출 → 근거 검증 → 정합화 → KG 적재 → manifest 확정 | 검증된 분석 계약·온톨로지·KG·ready snapshot |
| 3. Part B | Part A KG 기반 심층 보고서 작성 | 계약·snapshot·개별 질문 확인 → 근거 탐색·비교 → 분석 → 작성 → 인용 검증 → 적대 검증·자동 공개 | 근거 기반 심층 보고서·Markdown·실행 이력 |

Part A는 **LLM을 활용해 온톨로지를 설계하고 실제 지식그래프까지 구축·검증**합니다. Part B는 그 지식 기반을 읽어 **심층 리서치 보고서**를 작성합니다. A→B 인계는 `analysis_contract_version`·`ontology_version`·`kg_snapshot_id`와 원문/근거 manifest로 고정합니다. KG snapshot은 그래프 DB 물리 백업이 아니라 사용할 원문·주장·근거·적재 버전을 고정한 논리 manifest입니다. 상세 책임·함수·검증·재작업 설계는 [Part A 기획·설계](docs/01.설계/01-part-a-planning[설계].md)를 따릅니다.

Part A의 온톨로지/분석 계약은 재사용하고 새 기사는 검증된 계약으로 KG에 추가합니다. Part B는 미추출 정보를 허용 원문에서 제한적으로 보강하며 KG를 자동 수정하지 않습니다. 원문 부재·스키마 미지원·KG 오류는 Part A 보완 요청으로 구분합니다. 보완된 새 snapshot으로 Part B의 새 보고서 작업을 시작합니다. 온톨로지 적대 검증·자동 승인은 Part A에서, 보고서 적대 검증·자동 공개는 Part B에서 각각 관리합니다. 전문 에이전트의 문서 검토 작업은 개발 협업 방식이며 실행 앱의 전문가 검색·카탈로그·팀 편성 기능은 범위에 포함하지 않습니다.

```mermaid
flowchart TD
    S[뉴스 수집 대상] --> C[크롤러: 목록·본문 수집]
    C --> R[(로컬 PostgreSQL: 기사·원문 버전·작업 이력)]
    R --> PA[Part A: LLM 온톨로지·분석 계약 설계]
    PA --> O[검증된 온톨로지·분석 계약]
    R --> W[Part A: LangGraph KG 생성·검증 워크플로]
    O --> W
    W --> L[LangChain: 구조화 추출]
    L --> V[타입·근거·수치·참조 검증]
    V --> H[정합화·적대 검증]
    H --> N[(로컬 PostgreSQL 그래프 테이블: 검증된 지식그래프)]
    H --> R
    N --> KS[Part A: 검증된 KG snapshot·근거 manifest]
    KS --> RP[Part B: 근거 탐색·비교·보고서 작성 Agent]
    R --> RP
    RP --> RV[보고서 인용 검증·적대 검증]
    RV --> R
    R --> A[FastAPI 조회 API]
    N --> A
    A --> U[React PWA: 심층 보고서·원문 근거·Markdown 다운로드]
    A --> M[React PWA 관리자: Crawler·Part A·Part B]
```

LangChain은 모델·도구 연결 및 구조화 추출에, LangGraph는 상태와 조건 분기·중단·재개 흐름에 사용합니다. LangGraph의 실행 그래프와 PostgreSQL 그래프 테이블에 저장하는 뉴스 지식그래프는 별도 구성 요소입니다. 역할 구분은 [LangChain 공식 개요](https://docs.langchain.com/oss/python/langchain/overview)와 [LangGraph 공식 개요](https://docs.langchain.com/oss/python/langgraph/overview)를 참고했습니다.

## 3. 폴더 구조

다음은 구현할 목표 구조입니다. 현재 실제 구조는 [docs/00.메타/02-폴더구조](docs/00.메타/02-폴더구조.md)를 따른다. 2026-12-10 현재 `src/newscontext/verification/holdout.py`(실제 기사 holdout 선별)가 추가됐다.

```text
NewsContext/
├─ README.md                       # 프로젝트 기획 및 구현 안내
├─ pyproject.toml                  # 의존성·실행·검사 설정
├─ .env.example                    # 비밀값 없는 환경변수 예시
├─ .gitignore
├─ .github/workflows/ci.yml         # PR·main 검증, 구현 단계에서 생성
├─ Dockerfile                      # React 빌드 + FastAPI 이미지, 구현 예정
├─ .dockerignore                   # 비밀값·dump·로컬 데이터 빌드 제외, 구현 예정
├─ scripts/                        # 정기 dump·복원·복원 검증 실행 스크립트
├─ configs/
│  ├─ sources.yaml                 # 언론사·요청 간격·페이지 제한
│  ├─ pipeline.yaml                # 재시도·토큰·시간 예산
│  ├─ analysis_contracts/v1.yaml    # Part A 분석·보고서·근거·평가 계약
│  ├─ references.yaml              # 논문·저장소·commit·재사용 범위·실험 추적, 구현 예정
│  ├─ retrieval.yaml               # lexical/graph/embedding 검색 정책·profile, 구현 예정
│  └─ ontology/v1.yaml             # 타입·관계·단위·필수 근거 계약
├─ prompts/
│  ├─ extraction_v1.md             # Part A 추출 프롬프트
│  └─ report_v1.md                 # Part B 보고서 작성 프롬프트
├─ src/newscontext/
│  ├─ config.py                    # 환경변수 로딩 및 설정 검증
│  ├─ cli.py                       # 초기화·수집·추출·재처리 명령
│  ├─ db/
│  │  ├─ connection.py             # PostgreSQL 연결·트랜잭션(local_admin: 로컬 DB)
│  │  ├─ repositories.py           # 기사·버전·작업 저장 및 조회
│  │  ├─ integrity.py              # FK 없는 논리 참조 검사·삭제 제한
│  │  └─ migrations/               # 데이터 보존형 순차 마이그레이션(그래프 노드·관계·membership 테이블 포함)
│  ├─ crawler/
│  │  ├─ client.py                 # 요청 간격·타임아웃·오류 처리
│  │  ├─ naver.py                  # 목록·본문·발행 시각 파싱
│  │  ├─ normalize.py              # URL·본문 정규화 및 해시
│  │  └─ service.py                # 수집 범위·중복·재수집 제어
│  ├─ ontology/
│  │  ├─ design.py                 # Part A: 업무 질문·스키마 후보 생성
│  │  ├─ approval.py               # Part A: 검증·승인·버전 발행
│  │  ├─ reset.py                  # Part A 삭제·초기화·재생성
│  │  ├─ contracts.py              # Pydantic 출력 모델
│  │  ├─ validators.py             # 타입·근거·단위·ID 검사
│  │  └─ canonicalization.py       # 기관 별칭·전역 ID 정합화
│  ├─ analysis/
│  │  ├─ contracts.py              # analysis_contract_version·ontology 연결
│  │  ├─ validation.py             # 질문·근거·보고서 목차·평가 계약 검증
│  │  └─ snapshots.py              # Part A ready KG manifest 생성·상태·영향
│  ├─ extraction/
│  │  ├─ model.py                  # LangChain 모델 연결
│  │  └─ extractor.py              # 문단 분할·구조화 추출
│  ├─ retrieval/
│  │  ├─ embeddings.py             # 선택 embedding adapter·profile·차원 검증
│  │  ├─ repository.py             # FK 없는 명시적 pgvector SQL·버전별 저장
│  │  └─ hybrid.py                 # 키워드·그래프·벡터 후보 결합·snapshot 필터
│  ├─ workflows/
│  │  ├─ state.py                  # 입력·후보·오류·버전·예산 상태
│  │  ├─ nodes.py                  # 업무 함수를 호출하는 얇은 노드 함수
│  │  ├─ graph.py                  # StateGraph 조립·분기·검토·재개
│  │  └─ checkpoints.py            # 영속 체크포인트 설정
│  ├─ graph/
│  │  ├─ writer.py                 # PostgreSQL 그래프 테이블 멱등 적재·주장 상태 이벤트 추가
│  │  └─ queries.py                # 매개변수 고정 SQL 조회(hop·행 수 상한, snapshot 필터)
│  ├─ research/
│  │  ├─ contracts.py              # 연구 질문·보고서·필드별 인용 계약
│  │  ├─ tools.py                  # 기간·경로·기사·근거 조회 도구
│  │  ├─ agent.py                  # 제한된 계획·도구 선택·근거 보완
│  │  ├─ writer.py                 # 구조화 보고서·Markdown 생성
│  │  └─ validators.py             # 인용·주장 수준·시간 범위 검증
│  └─ api/
│     ├─ main.py                   # FastAPI 앱·상태 확인
│     ├─ schemas.py                # 요청·응답 계약
│     └─ routes/                   # 인증·기사·사건·작업·검토 API
├─ frontend/                       # React·TypeScript 기반 단일 PWA
│  ├─ package.json                # 프런트엔드 의존성·빌드 명령
│  ├─ package-lock.json           # 검증된 npm 의존성 고정
│  ├─ vite.config.ts              # Vite dev 서버·/api 프록시·PWA 빌드 설정
│  ├─ public/icons/               # 설치 아이콘·maskable 아이콘
│  ├─ src/
│  │  ├─ main.tsx                 # React 진입점
│  │  ├─ app/                     # 라우터·레이아웃·권한·연결 상태
│  │  ├─ pages/                   # 기사 검색·사건·근거 상세
│  │  ├─ admin/                   # Crawler·Part A·Part B·관리 현황
│  │  ├─ components/              # 표·폼·타임라인·후보 비교
│  │  ├─ api/                     # 타입화된 API 호출·상태 조회
│  │  └─ pwa/                     # Service Worker·오프라인·업데이트 안내
│  └─ tests/                      # 화면·캐시·인증·PWA 동작 검증
├─ tests/
│  ├─ fixtures/                    # 고정 HTML·기사·모델 응답
│  ├─ unit/                        # 파서·근거·단위·정합화 검증
│  ├─ integration/                 # DB·그래프·체크포인트 검증
│  └─ e2e/                         # 수집부터 근거 조회까지
├─ evaluation/
│  ├─ datasets/                    # 개발용·보류용 정답 데이터
│  └─ reports/                     # 품질·비용·실패 유형 보고서
├─ data/                           # 재생성 가능한 로컬 캐시, Git 제외
└─ docs/
   ├─ index.md                       # 문서 색인·읽기 순서·정본 우선순위
   ├─ 00.메타/
   │  └─ 01-하네스엔지니어링.md              # AGENTS·문서 체계(하네스) 메모
   ├─ 01.설계/
   │  ├─ 01-part-a-planning[설계].md         # LLM 온톨로지·KG 구축을 위한 Part A 설계
   │  ├─ 02-embedding-retrieval[설계].md     # 조건부 임베딩·pgvector·용량·재색인 설계
   │  ├─ 03-report-output[설계].md           # Part B 심층 보고서 출력·검토·공개 계약
   │  ├─ 04-agent-runtime-design[설계].md    # 공유 상태·노드·엣지·도구·하네스 실행 구조
   │  ├─ 05-interactive-research-report[설계].md # 질문 기반 Agent·인터랙티브 리서치 지도
   │  └─ 06-holdout-evaluation[설계].md      # holdout 평가·재현 설계
   ├─ 02.기획_계획/
   │  ├─ 01-통합-기획서[기획].md             # README+설계서2 통합 요약
   │  ├─ 02-corpus-feasibility[검증계획].md  # 2년·3매체 수집·용량·기준선·임베딩 판정
   │  └─ 03-reference-implementation-plan[계획].md # 논문 18편→참조 구현·실험·학습 계획
   ├─ 03.연구_분석/
   │  ├─ 01-research-approach[연구].md       # 여섯 연구 축·근거 수준·분석 범위
   │  └─ 02-tech-stack-analysis[분석].md     # 기술별 역할·제약·통합 검증
   ├─ 04.결정_감사/
   │  ├─ 01-implementation-decisions[결정기록].md # 구현 착수 결정·ADR
   │  └─ 02-source-audit[감사기록].md        # GitHub 실제 파일·함수·license 확인 기록
   ├─ 05.가이드/
   │  ├─ 01-postgres-vscode-connect[가이드].md # PostgreSQL VS Code 접속
   │  ├─ 02-prompt-engineering[가이드].md    # 프롬프트 작성·수정 기준
   │  ├─ 03-langchain-langgraph-pitfalls[가이드].md # LangChain·LangGraph 실무 주의점
   │  ├─ 04-code-conventions.md             # 모듈 분해·docstring 코드 규칙
   │  ├─ 05-langchain-langgraph-starter.md # LangChain·LangGraph 시작 가이드
   │  ├─ 06-development.md                  # 구현·데이터 보호·검증
   │  ├─ 07-collaboration.md                # 문서·검토·GitHub·인계
   │  └─ 08-ontology-learning.md            # 학습 지도·자동 기록
   ├─ 06.다이어그램/
   │  └─ 01-sequences[다이어그램].md          # 대단위·하위 기능별 시퀀스 다이어그램
   ├─ 07.운영_실험/
   │  ├─ 01-ci-cd[구현].md                   # GitHub 형상관리·검증(로컬 전용)
   │  └─ 02-deepseek-simulation-prompt[실험].md # 딥시크 시뮬레이션·모델 의존성 프롬프트
   └─ handoff/                       # 세션별 인수인계 문서
```

문서 목록·읽기 순서·정본 우선순위는 [docs/index.md](docs/index.md)를 참고한다.

데이터 모델(ERD·ID·시간 규칙)은 이 README의 5장에 있으며 별도 `data-model.md`는 아직 만들지 않았습니다. 설계 결정 이력은 별도 `decisions.md` 없이 각 문서의 확정 표기와 `archive/` 스냅샷으로 추적합니다.

## 4. 필요 기술 스택

경제뉴스만으로 이슈·보도된 단기 시장 반응을 분석하는 역할·대안·무료 환경 제약·검증 우선순위는 [기술 스택 심층 분석](docs/03.연구_분석/02-tech-stack-analysis[분석].md)에 정리했습니다. Part A에서 KG를 구축하고 Part B가 보고서를 작성하는 책임 분리를 기준으로 의존성·권한·실행 진입점을 구성합니다.

| 영역 | 기술 | 사용 목적 및 선택 이유 |
|---|---|---|
| 언어·환경 | Python, uv, pyproject.toml | 기존 Python 참조 코드 활용 및 의존성 고정 |
| 설정 | pydantic-settings, python-dotenv | 환경변수 타입 검증, 설정 분리 |
| 뉴스 수집 | requests, BeautifulSoup4 | 기존 크롤러의 HTTP·HTML 파싱 구조 활용 |
| 관계형 저장 | 로컬 PostgreSQL(정본), psycopg 3 | 기사·버전·작업 상태를 트랜잭션으로 관리 |
| 스키마 변경 | 버전 SQL 마이그레이션 | 기존 데이터를 유지하며 스키마 변경 |
| 추출 계약 | Pydantic | LLM 출력과 검증 오류를 구조화 |
| LLM 연동 | LangChain, 선택 공급자 연동 패키지 | 구조화 출력과 모델 교체 지원 |
| 후속 검색 실험 | LangChain embedding adapter, PostgreSQL pgvector | 임베딩 없는 성과·실패 분석 후 필요 시에만 구현·비교·선택 활성화 |
| 실행 흐름 | LangGraph | 상태 기반 분기·검증 대기·재개 |
| 체크포인트 | langgraph-checkpoint-postgres, psycopg 3 | 로컬 PostgreSQL에 실행 상태 영속 저장·중단/재시작 복구 |
| 그래프 저장 | 로컬 PostgreSQL 그래프 테이블(노드·관계·snapshot membership), 고정 SQL 조회 | 기관·사건·주장·근거 탐색. [그래프 저장 방침](#그래프-저장-방침-postgresql-테이블-2026-11-17-결정) |
| API | FastAPI, Uvicorn | 수집·검색·검토 기능의 공통 인터페이스 |
| 화면 | React, TypeScript, Vite, React Router | 반응형 사용자·관리자 화면과 경로 분리 |
| PWA | vite-plugin-pwa, Web App Manifest, Service Worker | 설치·정적 파일 캐시·업데이트 안내 |
| 프런트엔드 환경·검증 | Node.js, npm, Vitest, Playwright | 의존성 고정·화면 검사·브라우저 시나리오 검증 |
| 검증 | pytest, Ruff | 핵심 데이터 계약·복구 시나리오·정적 검사 |
| 로컬 인프라 | 로컬 PostgreSQL 17(Docker 컨테이너 `newscontext-pg`, 2026-12-03 구축), PostgreSQL 클라이언트 도구, Git | dump·복원 및 변경 이력 관리. |
| 실행 기록 | Python logging, 실행별 지표 저장 | 실패 단계·토큰·비용·지연 추적 |

Python은 3.11 이상을 초기 후보로 두고 전체 의존성 호환성을 확인한 뒤 버전을 고정합니다. Node.js는 선택한 Vite 버전이 지원하는 LTS를 검증해 고정합니다. LLM은 공급자 연결 계층으로 분리합니다. 화면은 React PWA로 구현하며 Streamlit은 사용하지 않습니다. 기본 검색은 PostgreSQL의 조건·키워드 및 그래프 테이블의 제한된 관계 탐색이며, 사용자 변경 지시에 따라 **필요한 구간의 임베딩을 조건부 허용**합니다. 별도 벡터 서버보다 기존 PostgreSQL의 pgvector를 우선 사용하고 품질·용량 검증 후 기능별 활성화합니다. [임베딩 설계](docs/01.설계/02-embedding-retrieval[설계].md)

### 논문·GitHub 참조 구현 방침

Part A는 **LLMs4OL의 과제 분해 + CQ4OE의 CQ coverage + EDC의 추출/정의/정합화 + Text2KGBench의 분리 평가**를 기본 참조로 사용합니다. AutoSchemaKG·KGGen·OntoExtend 및 산출물 중심 다중 역할 설계는 비교 실험과 확장 후보로 둡니다. Part B는 **ToG식 제한 경로 탐색 + GraphRAG식 부분 분석/종합 + MIRAI식 시간 제한 도구 계약**을 현재 LangChain·LangGraph로 재구성합니다.

참조할 파일·함수, 적용/변형/보류 범위, 원본 과제와 우리 평가의 차이, 라이선스·의존성, 1~11주 학습 순서를 [참조 구현 계획](docs/02.기획_계획/03-reference-implementation-plan[계획].md)과 [소스 감사](docs/04.결정_감사/02-source-audit[감사기록].md)에 정의했습니다. AutoSchemaKG의 잘못된 arXiv 링크와 Text2KGBench 저장소도 교정했습니다. 외부 repo 전체를 제품 의존성에 추가하거나 원 논문의 성능을 우리 성능으로 기재하지 않습니다.

#### 환경변수 목록 (로컬 기준, 2026-12-07 정리)

실제 접속 정본은 `.env`이며 예시는 `.env.example`이다. `src/db/postgres.py`는 PG*를 사용하고 이미 설정된 프로세스 환경변수가 우선한다. Docker는 `docker compose --env-file .env up -d db`로 같은 PGPASSWORD를 사용하며 기존 외부 볼륨을 유지한다. `.env.local`은 이전 호환용으로 보존한다. 비밀값은 출력·커밋하지 않는다.

| 변수 | 용도 | 구현 상태 |
|---|---|---|
| `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE` | 로컬 PostgreSQL 접속 | 현재 코드 사용. 업무 schema는 newscontext로 고정 |
| `MARIADB_HOST/PORT/USER/PASSWORD/DATABASE` | 원본 MariaDB 이관 도구 전용 | 도구 구현, 일반 앱 실행에는 불필요 |
| `LLM_PROVIDER` 및 공급자별 `*_MODEL`·`*_API_KEY`·`*_BASE_URL` | 선택 공급자 연결 | 연결 준비 중, 유료 호출 미실행 |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | 호출 제한 | 어댑터 연결 시 적용 검증 |
| `APP_MODE`, `APP_TIMEZONE`, `LOG_LEVEL`, `DATA_DIR` | 로컬 앱·로그·데이터 경로 | 후속 앱 구현용 |
| `ARCHIVE_DIR`, `CHECKPOINT_DATABASE_SCHEMA` | 원문 archive·동일 로컬 DB의 langgraph schema | 경로 로더·영속 체크포인터 후속 구현 |
| `BACKUP_DIR`, `BACKUP_COPY_DIR`, `BACKUP_STATE_DIR`, `BACKUP_RETENTION_DAYS` | dump·별도 사본·백업 이력 | 백업 예약/스크립트 미구현 |
| `EMBEDDING_ENABLED` | 기본 false | 임베딩 도입 보류 |
| `WORKER_*`, `API_HOST/PORT`, `APP_ORIGIN`, `SESSION_*`, `ADMIN_API_TOKEN` | 로컬 Worker·API·인증 | 후속 구현용, 현재 서버 없음 |

`DATABASE_URL`과 존재하지 않는 프롬프트/설정 파일 경로는 현재 템플릿에서 제외했다. 후속 기능에서 필요하면 실제 소비 코드와 함께 추가한다. 환경파일 변경만으로 앱·백업·체크포인트가 실행되지는 않는다.

참조 코드의 기본 계정은 복사하지 않고 비밀값은 Git에서 제외합니다.

`LLM_PROVIDER` 하나로 여섯 실행 대상을 선택합니다. 공통 LLM_MODEL 대신 공급자별 모델 변수를 사용합니다. 모델 식별자는 사용자 설정이며 가용성·구조화 출력·도구 지원은 실행 전에 검증합니다. 여섯 선택값의 설정 검사·클라이언트 초기화 코드를 구현했습니다. 실제 네트워크 호출은 openai/gpt-4o-mini만 수행했으며 다른 공급자의 실사용 검증은 미완료입니다.

| 표시 이름 | LLM_PROVIDER | 모델 | 인증·접속 |
|---|---|---|---|
| GPT | `openai` | `OPENAI_MODEL` | `OPENAI_API_KEY` |
| Claude | `anthropic` | `ANTHROPIC_MODEL` | `ANTHROPIC_API_KEY` |
| DeepSeek | `deepseek` | `DEEPSEEK_MODEL` | `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` |
| Gemini | `gemini` | `GEMINI_MODEL` | `GEMINI_API_KEY` |
| Ollama 로컬 | `ollama_local` | `OLLAMA_LOCAL_MODEL` | `OLLAMA_LOCAL_BASE_URL=http://127.0.0.1:11434`, 기본 API 키 불필요 |
| Ollama 클라우드 | `ollama_cloud` | `OLLAMA_CLOUD_MODEL` | `OLLAMA_API_KEY`, `OLLAMA_CLOUD_BASE_URL=https://ollama.com` |

선택한 대상의 값만 검사하며 빈 모델·필수 인증 누락·미지원 기능은 명시적으로 거부하도록 구현합니다. Ollama는 별도 OLLAMA_MODE 없이 공급자 선택값으로 구분하며 로컬/클라우드를 자동 전환하지 않습니다. local은 실제 설치한 로컬 모델만 사용하도록 제한합니다. cloud는 공식 문서 기준 structured output 미지원이므로 동일 기능을 보장하지 않습니다. 처리 이력에는 선택 대상·모델을 기록하고 비밀값은 남기지 않습니다. Gemini·Ollama의 미정 모델은 빈 값으로 두며 실제 계정/설치 환경에서 선택합니다.

참조: [Gemini 인증](https://ai.google.dev/gemini-api/docs/api-key), [Ollama Cloud](https://docs.ollama.com/cloud), [Ollama 인증](https://docs.ollama.com/api/authentication).

설정 예시는 [.env.example](.env.example)에 현재 DB 사용값·LLM 연결 준비·후속 구현용 값을 나눠 정리했다. 새 환경에서만 예시를 `.env`로 복사하고 실제 비밀번호를 입력한다. 기존 환경에서는 API 키를 보존해 필요한 항목만 병합한다. `.env.example`에는 실제 비밀값을 넣지 않는다. 백업/체크포인트 접속도 후속 구현 시 동일 PG* 설정을 사용하도록 연결한다. APP_MODE는 local_admin 단일 모드다.

### PostgreSQL 및 dump 백업 방침

관계형 저장소의 정본은 **로컬 PostgreSQL**입니다(로컬 본체 우선, 2026-11-13 결정). 로컬 PostgreSQL은 17 버전을 Docker 컨테이너 `newscontext-pg`(볼륨 `newscontext-pgdata`, 127.0.0.1:5432)로 구동합니다(2026-12-03). 사용할 확장(pg_trgm·pg_bigm 가용성)은 구현 전 확인합니다. 앱·Worker는 psycopg 3로 연결하며, 기존 MariaDB의 `articles` 484,297건은 PostgreSQL 문법·자료형으로 변환해 이관을 마쳤습니다(건수·본문/제목 길이 합계 일치 확인, 원본 MariaDB는 유지). 업무 테이블은 `newscontext` 스키마에 모으고 FK 없이 PK·고유 인덱스·일반 인덱스만 생성합니다. PWA는 FastAPI만 호출하고 DB 접속 정보는 서버에서만 사용합니다.

**백업은 직접 정기적으로 dump 파일을 만들어 별도 보관하는 방식**으로 구성합니다. 플랫폼의 자동 백업·복구 기능에 의존하지 않습니다. 일 1회(Asia/Seoul 03:00)를 초기 정책으로 두고 Windows 작업 스케줄러 또는 서버 스케줄러가 백업 스크립트를 실행하도록 구현합니다. Part A 삭제·재생성이나 스키마 변경 전에는 추가 dump를 만듭니다. 현재 문서는 정책만 정의하며 실제 스케줄 등록은 하지 않습니다. MVP의 dump 대상은 로컬 PostgreSQL입니다.

기본 경로는 PostgreSQL `pg_dump`의 custom format으로 `newscontext`와 `langgraph` 스키마의 구조·데이터·시퀀스를 한 snapshot에 저장하고 `pg_restore`로 복원하는 방식입니다. 역할·서버 설정·클러스터 전체를 복제하는 백업으로 간주하지 않습니다. 사용한 확장·외부 의존성·권한 설정은 마이그레이션과 백업 문서로 관리하고 복원 대상에 준비합니다. 지식그래프 테이블은 `newscontext` 스키마에 있으므로 이 dump에 함께 포함됩니다. 로컬 파일 archive는 포함되지 않습니다.

파일은 `newscontext_YYYYMMDD_HHMMSS.dump`로 구분하고 서버 시간대가 달라도 파일명·기록 시간대가 명확하도록 합니다. 완료 전에는 임시 파일로 저장한 뒤 성공 시 최종 이름으로 변경합니다. 실행 로그·SHA-256·파일 크기·스키마/코드 버전·도구 버전·접속 대상 식별자를 기록하고 비밀번호는 명령줄·로그에 노출하지 않습니다. 도구는 서버 버전과 호환되는 PostgreSQL 클라이언트를 고정합니다.

성공 dump는 `BACKUP_DIR`에 보관하고 별도 장치(`BACKUP_COPY_DIR`)에 추가 복사합니다. 로컬 PC 한 대의 디스크에만 두지 않습니다. 보존 기간 초기값은 14일이며 새 dump 생성과 별도 사본 확인 후 오래된 파일을 정리하고 마지막 정상 사본은 유지합니다. 저장소는 접근 제한·암호화를 적용하고 Git·PWA 빌드 산출물에서 제외합니다. 별도 사본의 경로와 스케줄러 실행 권한은 구현 시 확정합니다.

월 1회 및 백업 절차 변경 시 격리된 PostgreSQL 검증 환경에서 `pg_restore`를 수행해 테이블·행 수·인덱스·논리 참조와 Crawler/Part A 조회 및 체크포인트 재개를 검사합니다. 정본 DB를 대상으로 자동 덮어쓰기 복원하지 않습니다. 백업 실패·별도 복사 실패·복원 검증 실패는 관리 화면에 기록합니다. 일 1회 정책은 마지막 정상 dump 이후 변경분을 잃을 수 있으므로 중요한 변경 전 추가 백업을 사용합니다. PostgreSQL 체크포인트와 지식그래프 테이블은 같은 dump에 포함되어 한 시점으로 복원됩니다. KG는 보존된 원문·추출 결과로도 재구축할 수 있습니다.

백업 함수 흐름은 `load_backup_config → verify_target → dump_database → verify_archive → copy_backup → record_success → prune_old_backups`로 구성합니다. `verify_archive`의 목록 확인·해시 검사는 실제 복원 검증을 대체하지 않습니다.

### 그래프 저장 방침 (PostgreSQL 테이블, 2026-11-17 결정)

지식그래프 모델(엔티티·관계·주장·근거·snapshot)은 유지하되, **저장은 로컬 PostgreSQL `newscontext` 스키마의 그래프 테이블**로 합니다. 근거: MVP 조회는 hop·행 수 상한이 있는 1~2 hop 탐색이고, 그래프는 PostgreSQL 정본에서 재구축 가능한 파생 데이터입니다.

- **테이블(설계안):** 노드 테이블(엔티티·사건·주장·근거 등 `node_type`, 정규 ID, 속성 JSONB, 유효 기간), 관계 테이블(`src_id`, `dst_id`, `rel_type`, 근거 ID, 유효 기간, 상태), `kg_snapshot_items`(`kg_snapshot_id` ↔ 노드·관계 버전 ID, 스냅샷 시점의 유효 Claim 상태 포함). Claim 상태는 `claim_status_events`(추가 전용)에 쌓고 Claim 버전은 수정하지 않습니다. 다른 테이블과 마찬가지로 FK 없이 프로그램에서 논리 참조를 검사하고, 고유 제약·조회 인덱스는 SQL 마이그레이션으로 만듭니다.
- **조회:** `graph/queries.py`의 매개변수 고정 SQL(조인 또는 깊이 상한을 둔 재귀 CTE)만 사용하며 hop 수·행 수 상한과 `kg_snapshot_id` 필터를 항상 적용합니다. 공개 사용자 입력으로 SQL을 조립하지 않습니다. Part B와 LangGraph 노드는 SQL을 직접 쓰지 않고 그래프 도구 함수(예: 이웃 조회, 경로 조회, 주장·근거 조회)를 호출하므로 저장소를 바꿔도 호출부는 유지됩니다.
- **적재:** 검증된 추출 결과를 같은 PostgreSQL 트랜잭션 안에서 멱등 upsert합니다. 원문·작업 상태와 그래프가 한 DB에 있으므로 부분 실패 시 롤백되고, 백업도 같은 dump에 포함됩니다.
- **분석:** Community Detection 등 그래프 알고리즘이 필요하면 snapshot 범위 부분 그래프를 PostgreSQL에서 읽어 Python(예: networkx)으로 계산하고 결과를 다시 테이블에 저장합니다. 새 라이브러리 도입은 사용 시점에 승인을 받습니다.

## 5. 데이터 설계

### PostgreSQL (로컬 정본)

| 테이블 | 주요 필드·키 | 역할 |
|---|---|---|
| articles | PK `(oid, article_id)`, 고유 `article_url`, title, base_date, page, latest_version_id | 기사 식별과 최신 버전 연결 |
| article_versions | PK version_id, 논리 참조 `(oid, article_id)`, content, content_hash, normalization_version, published_at, collected_at, available_at | 변경되지 않는 원문 버전 보관 |
| crawl_runs | run_id, source, date_range, status, fetched_count, saved_count, failed_count | 수집 범위·결과·재개 지점 |
| processing_jobs | job_id, version_id, schema_version, prompt_version, extractor_version, model, status, attempt, error_code | 단계별 처리·재시도·중복 제어 |
| extraction_results | result_id, job_id, candidate_json, validation_errors, token_usage, estimated_cost | 후보와 검증 결과 보존 |
| review_items | review_id, result_id, candidate_hash, decision, reason, reviewed_at | 승인·거절과 대상 버전 기록 |
| ontology_versions | schema_version, candidate_hash, schema_json, status, created_at | Part A 후보·승인 버전 보존 |
| ontology_reviews | review_id, schema_version, candidate_hash, decision, reason, reviewed_at | Part A 승인 이력; 논리 참조 검사와 인덱스 적용 |
| analysis_contract_versions | analysis_contract_version, ontology_version, contract_json, content_hash, status | Part A 질문 유형·분석·근거·보고서·평가 계약 |
| analysis_contract_reviews | review_id, analysis_contract_version, content_hash, decision, reason | 분석 계약 승인·변경 검토 |
| kg_snapshots | kg_snapshot_id, project_id, analysis_contract_version, ontology_version, manifest_hash, status | Part A building/validating/ready/withdrawn/failed 인계 자료 |
| kg_snapshot_items | kg_snapshot_id, item_type, item_version_id, content_hash | 원문·Claim·근거·적재 버전을 고정하는 논리 manifest |
| claim_status_events | event_id, claim_version_id, status(`active`/`superseded`/`retracted`), reason, created_at | Claim 상태 이력; 추가 전용(설계안, 2026-12-03 확정) |
| claim_quantities | claim_version_id, subject_entity_ref, metric_code(null 허용), label_raw, value_raw, value_norm, unit_norm, qualifier, period_start, period_end, basis | 수치·지표 구조화 부속 테이블; Metric 노드는 두지 않음(설계안) |
| metric_dictionary | metric_code, 표준명, 허용 단위, 별칭, dictionary_version | 지표 정규화 사전; 미해결 지표는 검토 큐(설계안) |
| entity_mentions | mention_id, article_version_id, start, end, surface, mention_type, entity_ref(null 허용), link_method, link_confidence, resolver_version | 기사 속 표기와 Entity 사이의 언급 층(설계안) |
| entity_aliases | alias, entity_ref, valid_from, valid_to, source | 약어·별칭 사전; 모호 별칭은 연결하지 않음(설계안) |
| time_expressions | expr_id, article_version_id, start, end, raw, type, anchor_at, interval_start, interval_end, granularity, resolution_method, ambiguity_flag, resolver_version | 상대·비표준 시간 표현의 결정적 해소 결과(설계안) |
| research_jobs | job_id, question, scope_json, cutoff_at, analysis_contract_version, ontology_version, kg_snapshot_id, status | Part B 보고서 생성·예산·재개 관리 |
| report_versions | report_version_id, report_id, version, job_id, content_json, markdown, content_hash, status | 초안·검토·공개 버전과 생성 설정 보존 |
| report_citations | citation_id, report_version_id, statement_id, claim_version_id, evidence_id, article_version_id | 보고서 문장과 불변 원문 근거의 논리 참조·인덱스 |
| embedding_profiles | profile_version, provider, model_revision, dimensions, metric, normalization, status | 선택 임베딩 공간·모델·재색인 버전 계약 |
| text_chunks / text_embeddings | source_type, source_version_id, chunk_hash, offset, profile_version, vector, status | 조건부 검색 후보, 원문·snapshot 논리 참조; pgvector 명시적 마이그레이션 |
| search_index_manifests | search_index_manifest_id, kg_snapshot_id 또는 승인 스키마 범위, profile_version, manifest_hash, status | KG와 별도인 검색 파생물 버전; 재색인 시 새 버전 생성 |

PostgreSQL은 **FK(FOREIGN KEY)를 생성하지 않고 PK·UNIQUE INDEX·일반 INDEX로 구성**합니다. 테이블 간 ID는 논리 참조 컬럼으로 유지하며, 참조 무결성과 삭제·변경 제한은 프로그램 로직이 담당합니다. DB의 FK·ON DELETE CASCADE·ON UPDATE CASCADE는 사용하지 않습니다.

위 계약의 `ontology_version`은 기존 추출 저장 모델의 `schema_version`과 같은 온톨로지 버전을 가리킵니다. `analysis_contract_version`은 별도 분석 계약 버전이며 두 값을 혼용하지 않습니다. 최종 물리 컬럼명은 마이그레이션 설계에서 통일합니다. snapshot 항목은 프로젝트·상태·버전 소속을 같은 트랜잭션에서 검사하고 `(kg_snapshot_id, item_type, item_version_id)` 고유 인덱스를 둡니다. report→snapshot→근거 논리 참조도 프로그램에서 검증합니다.

`article_versions`에는 `(oid, article_id, content_hash, normalization_version)` UNIQUE INDEX를 둡니다. 처리 작업도 원문 버전·스키마·프롬프트·추출기·모델 설정을 조합한 고유 처리 키를 사용하며, 별도 재평가 실행은 실행 ID로 구분합니다. 관계 조회에 필요한 논리 참조 컬럼에는 일반 INDEX를 생성하고, 기존 복합 인덱스의 선두 컬럼으로 조회할 수 있으면 중복 인덱스는 추가하지 않습니다.

| 논리 관계 | 프로그램 검증 | 인덱스 계획 |
|---|---|---|
| article_versions → articles | 버전 생성 전 기사 존재·기사 키 일치 확인 | `(oid, article_id)` 선두 복합 인덱스 활용 |
| articles.latest_version_id → article_versions | 해당 버전의 존재와 동일 기사 소속 확인 | articles의 PK, article_versions의 PK로 검증; 역조회 수요에 따라 인덱스 추가 |
| processing_jobs → article_versions | 작업 등록 시 원문 버전 존재·처리 가능 상태 확인 | processing_jobs(version_id) |
| extraction_results → processing_jobs | 결과 저장 시 작업 존재·실행 상태 확인 | extraction_results(job_id) |
| review_items → extraction_results | 검토 등록·결정 시 결과 존재·후보 해시 확인 | review_items(result_id) |
| admin_actions → 작업·원문 버전 | 조작 시 대상 존재·허용 상태 확인 | 대상 유형·ID, 대상 버전별 조회 인덱스 |

등록·변경·삭제의 실행 함수는 같은 연결·트랜잭션 안에서 참조를 검사한 후 저장합니다. 동시 삭제·수정과의 경합은 동일 부모 행에 대한 `SELECT ... FOR UPDATE` 등 공통 잠금 규칙으로 제어하며, 모든 쓰기 경로(CLI·API·Worker·마이그레이션 데이터 처리)가 이를 따르도록 합니다. 여러 행을 잠글 때는 정해진 순서를 사용하고 deadlock은 제한적으로 재시도합니다. 단순 존재 조회 후 별도 트랜잭션에서 저장하는 방식은 사용하지 않습니다.

부모의 물리 삭제는 참조 데이터가 있으면 프로그램에서 거부하는 것을 기본으로 하고 상태 전환·논리 삭제를 우선합니다. 보존 정책에 따른 물리 삭제가 필요한 경우에는 전용 함수가 자식부터 명시적으로 처리하고 같은 잠금 규칙을 적용합니다. 기사 최초 생성은 기사 행 생성 → 원문 버전 생성 → latest_version_id 갱신을 한 트랜잭션으로 처리합니다. 참조 무결성 대조 작업은 고아 레코드·잘못된 최신 버전 소속을 탐지해 보고하며 자동 삭제하지 않습니다.

기존 `articles`의 `(oid, article_id)`, URL 고유 제약, 언론사·날짜·페이지 조회 인덱스는 출발점으로 활용합니다. 본문은 버전 테이블로 분리합니다. `base_date`는 수집 목록 기준일이며 실제 발행 시각으로 간주하지 않습니다. 발행 시각을 파싱할 수 없으면 `published_at`을 null로 유지합니다. 사건일·발행 시각·수집 시각·서비스 사용 가능 시각을 구분하고 시각은 UTC 저장·Asia/Seoul 표시를 기본으로 합니다.

### 지식그래프와 온톨로지

```text
Claim ─SUPPORTED_BY→ Evidence ─FROM→ Document
Claim ─ABOUT→ Event ─ACTOR→ Entity
```

| 노드 | 주요 속성 | 규칙 |
|---|---|---|
| Document | source_id, version_id, content_hash, published_at | 로컬 PostgreSQL 원문 버전과 연결 |
| Entity | entity_id, type, kind(`named`/`anonymized`), canonical_name, scope_version_id(가명만) | 기업·기관·업종·기사에 언급된 지수 등 대상. 별칭은 `entity_aliases`, 기사 속 표기는 `entity_mentions`로 분리. 가명 Entity는 문서 범위이며 `canonical_id`가 없음 |
| Event | event_id, kind, event_time_start/end, time_precision | 경제 사건·발표·계획·시장 반응 보도를 구별 |
| Issue | issue_id, topic, scope | 기사/사건을 연결하는 이슈; 자동 인과 단정 금지 |
| Claim | claim_key, claim_version_id, field_values, schema_version, extractor_version | 추출된 보도 내용을 보존; 충돌하는 값은 덮어쓰지 않음. 버전은 불변이고 상태는 `claim_status_events`에 둠 |
| Evidence | evidence_id, article_version_id, field_path(Claim 쪽 필드), quote, start, end, content_hash, support_label | 주장 필드별 원문 근거 연결. 위치는 `content`만 가리키며, `support_label`은 `supports`/`contradicts`/`unclear`, null은 미판정 |

시장의 관측 보도·전망·해석은 서로 다른 주장으로 저장하고 target·direction·metric·기사 내 value/unit·reported_period를 기록합니다. 기사에 없는 수익률은 계산·생성하지 않습니다. 수치·단위는 원문과 정규값을 함께 보존하고 `%`와 `%포인트`를 구별합니다. 명시된 원인 설명은 발화자·양태·부정 여부와 함께 `REPORTED_CAUSE`로 표현하며 실제 인과효과로 승격하지 않습니다.

기관 식별은 표준명·별칭 사전부터 시작합니다. 동명 기관은 자동 병합하지 않습니다. 사건은 기사 내부 후보 ID로 시작하며 기관·사건일·종류·수치를 비교한 뒤 병합합니다. 날짜나 기관이 불명확하면 별도 후보로 유지합니다. 주장 충돌이 해소되지 않은 사건은 단일 확정값으로 노출하지 않습니다.

`claim_key`는 논리 주장(정규화된 주장 내용)의 안정 해시이고, `claim_version_id`는 원문 버전·내용 해시·추출 버전이 더해진 불변 버전 ID입니다. 둘 다 다른 기사의 동일 사건을 판단하는 `event_id`와 분리합니다. 근거 offset은 정규화된 원문의 Python 코드포인트 기준 `[start, end)`로 고정하며 `content[start:end] == quote`를 검사하고, 쓰기 시점에 해시가 다르면 쓰기를 거부합니다(FK가 없으므로 프로그램 검사). 제목은 `articles.title`에 있고 버전 관리되지 않아 Evidence는 `content`만 가리킵니다.

**함의 판정(단계형):** ① 결정적 검사(offset·해시 일치, 부정·전망 표지 정규식), ② 추출기와 다른 모델·프롬프트가 `support_label` 산출, ③ `contradicts`·`unclear` 전수와 표본의 사람 검수. 비용은 미측정이므로 보고서 조립 시 인용되는 Claim만 지연 판정하고 평가 표본은 전수 판정합니다.

**수치·지표:** Metric은 노드로 만들지 않고 `claim_quantities`와 버전이 있는 `metric_dictionary`로 정규화합니다. 사전에 없는 지표는 `metric_code = null`로 저장하고 검토 큐로 보냅니다.

**언급 층과 해소기:** 기사 속 표기는 `entity_mentions`(`mention_type`: `named`/`abbrev`/`nickname`/`anonymized`/`neologism`)에 먼저 저장하고 Entity에 연결합니다. 모호한 별칭(삼성, 현대 등)은 연결하지 않고 언급만 남기며, 사전에 없는 별칭은 자동 병합하지 않고 후보 큐로 보냅니다. 신조어는 Entity 노드로 만들지 않습니다. 가명(A검사·A양·B군 등)은 같은 기사 안에서만 병합하고 문서 간 비교·허브 통계·Issue 소속에서 기본 제외하며, 다른 기사나 외부 정보를 이용한 재식별은 금지합니다. 시간 표현은 LLM이 원문 표현·오프셋·유형만 추출하고, 코드의 결정적 해소기가 `published_at`(KST) 기준 반개구간 UTC `[start, end)`와 `granularity`로 변환합니다. 모호한 표현은 넓은 구간과 낮은 granularity에 모호 플래그를 달며, 해소기 버전을 기록합니다.

**시간·양태 분리(2026-12-07 확정):** 보도 사실·전망·해석은 원문 표현과 문맥으로 판정하고 근거를 보존합니다. 사건 시간은 구간·정밀도·모호성으로 별도 저장하며, 구간 끝이 `available_at` 또는 cutoff 이후라는 이유만으로 전망으로 변경하지 않습니다. 과거 가용 자료 재현에서 사용할 기사 버전은 발행 시각과 시스템 가용 시각이 각각 해당 cutoff를 만족하는지 검사합니다. 사건 시간과 원문 표현이 충돌하면 검토 대상으로 남기고 양태를 자동 변경하지 않습니다. “다음 달 회의를 개최하기로 결정했다”는 현재의 결정과 미래의 개최를 별도 주장/사건으로 구분하며, 개최 완료로 승격하지 않습니다.

**관계 보강(설계안):** Event–Entity는 `role`을 가진 Participation 관계로 표현하고, Claim은 Event·Entity·`claim_quantities` 중 하나에는 반드시 연결합니다. Issue 소속은 `IN_ISSUE`로 표현합니다. 근거와 세부는 [통합 기획서 §3.3.1](docs/02.기획_계획/01-통합-기획서[기획].md)을 참고합니다.



### 정책 진행 축: 발표·확정·시행 — 2026-12-07 확정

정책의 발표일·확정일·시행일은 기사 정정이 아니라 정책 진행 과정의 서로 다른 사건 시각이다. 기사 원문 버전, 정책 진행 사건, 프로그램 처리 번호를 독립적으로 관리한다.

- 같은 정책을 연결하는 `policy_id` 아래 `announcement`(발표), `confirmation`(확정), `implementation`(시행) 사건을 구분한다. 이는 온톨로지의 논리 식별자·사건 유형 계약이며 물리 테이블은 후속 스키마 작업에서 정한다. 정책 식별이 모호하면 자동 병합하지 않는다.
- 각 단계의 날짜는 원문 Claim·Evidence와 연결하고 시간 구간·정밀도·예정/발생 보도 구분을 보존한다. 기사 발행일·수집일을 단계 날짜로 대입하지 않는다. 모르는 날짜나 아직 보도되지 않은 단계는 미확인으로 둔다.
- “내년 1월 시행 예정”은 시행 계획 보도이며 시행 완료가 아니다. “시행 확정”도 확정 사건과 예정 시행 시각을 구분하고, 확정이라는 말만으로 실제 시행으로 승격하지 않는다.
- 예정일 연기·내용 변경·취소는 새 진행 사건/주장으로 연결하고 이전 계획과 날짜를 보존한다. 모든 정책에 세 단계가 각각 존재하거나 날짜가 서로 다르거나 순서대로 관측된다고 강제하지 않는다. 동시 발표·확정, 단계 누락, 부분·단계적 시행을 허용하며 복수 사건으로 보존한다.
- 정책의 후속 진행을 과거 기사의 오류·정정으로 자동 분류하지 않는다. 원문이 실제 변경되거나 명시적 정정 보도가 있는 경우만 해당 원문 변경/정정 관계를 별도로 기록한다.
- Part B는 고정 snapshot·cutoff 안의 발표 전후·확정 전후·시행 전후 반응 보도를 구분해 비교한다. 단계 구분이나 시간적 선후만으로 실제 시장 영향·인과효과·독자 인지 수준을 단정하지 않는다. 이후에 알게 된 확정·시행을 과거 시점 분석에 넣지 않는다.

## 6. 기능별 구현 계획

전체 처리와 하위 기능의 호출 순서는 [시퀀스 다이어그램](docs/06.다이어그램/01-sequences[다이어그램].md)에 정리합니다. 아래 함수 이름은 구현할 계약이며 현재 실행 코드는 아닙니다.

### 함수 중심 파이프라인 설계

프로세스 기능은 `함수 → 함수 → 함수`로 연결합니다. 파싱·정규화·검증·적재 데이터 생성은 순수 함수로 만들고 HTTP·LLM·DB 호출은 별도 입출력 함수로 분리합니다. 복잡한 서비스 클래스 계층 대신 모듈 함수와 명시적인 입력·반환 타입을 기본으로 채택합니다. Pydantic 데이터 모델과 외부 라이브러리 클라이언트는 필요한 범위에서 사용합니다.

```text
Crawler: make_list_url → fetch_html → parse_links → normalize_url
      → fetch_html → parse_article → normalize_article → save_article_version

Part A-온톨로지: define_questions → select_samples → propose_ontology
        → normalize_schema → validate_schema → adversarial_verify_ontology → approve_ontology

Part A-KG: load_article_version → load_approved_contract → filter_topic → split_article
      → extract_candidates → validate_candidates
      → load_aliases → canonicalize_entities → resolve_event_candidates
      → revalidate_references → adversarial_verify_ontology
      → build_graph_batch → write_graph_batch
      → verify_graph_batch → freeze_kg_manifest → validate_report_readiness → publish_kg_snapshot

Part B: create_research_job → validate_part_a_handoff → freeze_kg_snapshot_and_scope
      → plan_questions → retrieve_evidence → assess_coverage → compare_claims
      → build_report_outline → draft_report → validate_citations_and_claims
      → save_draft → adversarial_verify_report → publish_version → render_markdown
```

#### 단계명·상태값 정본

위 코드 블록의 함수 이름과 아래 상태값 표를 **정본**으로 둡니다. [Part A 계획](docs/01.설계/01-part-a-planning[설계].md)·[보고서 출력](docs/01.설계/03-report-output[설계].md)·[시퀀스](docs/06.다이어그램/01-sequences[다이어그램].md)·[기술 스택 분석](docs/03.연구_분석/02-tech-stack-analysis[분석].md)은 이 이름을 따르고, 분기(근거 부족 시 snapshot 내부 추가 조회, Part A 보완 요청, 제한된 repair, 적대 검증 게이트)만 각 문서에서 설명합니다. 사람 승인 게이트는 [ADR-015](docs/04.결정_감사/01-implementation-decisions[결정기록].md)로 제거되었습니다. 이름이나 상태값을 바꿀 때는 이 절을 먼저 고칩니다.

| 대상 | 상태값 | 비고 |
|---|---|---|
| Part B 작업(`research_jobs.status`) | queued / running / verifying / waiting_part_a / completed / failed / cancelled | `verifying`은 LLM 적대 검증 실행 중, waiting_part_a는 `request_part_a_enrichment` 후 보완 대기 |
| 보고서 버전(`report_versions.status`) | draft / needs_revision / verified / published / withdrawn | 적대 검증 전 항목 통과(`verified`) 시 자동 `published`; 실패는 비공개 |
| KG snapshot(`kg_snapshots.status`) | building / validating / ready / withdrawn / failed | Part B는 ready만 사용 |

**그래프 적재 트랜잭션 경계:** `write_graph_batch`는 실행 토큰 확인, 그래프 노드·관계 upsert, 같은 원문 버전·처리 범위의 대표 결과 비교·교체와 처리 상태 이벤트 추가(`claim_status_events`; 기존 Claim 버전은 수정하지 않음), `graph_batch` 완료 기록을 **한 PostgreSQL 트랜잭션**으로 커밋합니다. 완료 기록만 따로 커밋하는 단계는 두지 않습니다. COMMIT 전에 중단되면 전체가 롤백되고, lease 만료 후 같은 멱등 키로 재실행합니다. 멱등 키(`graph_batch_id`, 노드·관계 고유 키)의 UNIQUE 제약은 그래프 테이블 마이그레이션에 포함합니다([시퀀스 7](docs/06.다이어그램/01-sequences[다이어그램].md)).

| 함수 유형 | 대표 함수 | 설계 규칙 |
|---|---|---|
| 순수 변환 | parse_links, normalize_article, split_article, build_graph_batch | 같은 입력이면 같은 출력; 원본 인자를 수정하지 않고 새 값 반환 |
| 순수 판정 | validate_candidates, evaluate_verification_gate | 검증 오류와 분기 결과를 값으로 반환; DB·모델 호출 금지 |
| 외부 조회·호출 | fetch_html, load_article_version, extract_candidates | 클라이언트·설정을 명시적으로 주입; 타임아웃·비용 기록 |
| 외부 저장 | save_article_version, write_graph_batch, save_draft | 트랜잭션·고유 키·멱등성 보장; write_graph_batch는 완료 기록까지 한 트랜잭션 |
| 실행 조립 | run_crawl, build_processing_graph | 순서·분기·재시도 정책 구성; 업무 규칙은 하위 함수에 배치 |

기관 별칭 조회와 실제 정합화도 `load_aliases → canonicalize_entities`로 분리합니다. 현재 시각·랜덤 ID는 실행 경계에서 생성하여 인자로 전달하고, DB 연결·모델 객체는 체크포인트 상태에 넣지 않습니다. 상태에는 직렬화 가능한 ID·버전·결과·오류만 보관하고 실행 의존성은 조립 시 주입합니다.

각 함수는 업무 단위의 타입 계약을 사용합니다. 예를 들어 `normalize_article(ParsedArticle) → NormalizedArticle`, `validate_candidates(CandidateBatch, ArticleVersion, Ontology) → ValidationResult`, `build_graph_batch(ValidatedBatch) → GraphBatch`로 구성합니다. 빈 결과·주제 제외·검토 필요는 명시적 상태로 반환하며 네트워크·저장 실패는 분류된 예외로 전달합니다. 정상적인 기사 한 건의 제외가 전체 배치를 실패시키지 않도록 집계합니다.

단순 구간은 명시적인 지역 변수로 연결하고, 조건 분기·중단·복구가 필요한 구간은 LangGraph가 조립합니다. 모든 기능을 하나의 범용 `pipe()`나 거대한 상태 딕셔너리로 강제하지 않습니다. 함수 자체를 직접 테스트할 수 있도록 LangGraph 노드는 업무 함수 호출과 상태 변경분 반환만 담당합니다.

### LangChain·LangGraph 현재 구현 방식 적용

2026-11-13 공식 문서 확인 기준의 설계입니다. “최신”은 설치할 때마다 자동 업그레이드한다는 의미가 아니라, 현재 권장 공개 API를 사용하고 검증한 패키지 조합을 lock 파일로 고정한다는 의미입니다.

| 영역 | 적용 방식 | 이 프로젝트의 결정 |
|---|---|---|
| 모델 초기화 | `from langchain.chat_models import init_chat_model` | 설정에서 공급자·모델을 읽어 실행 시작 시 구성 |
| 고정 추출 | `model.with_structured_output(CandidateBatch)` | 도구 선택이 필요 없는 MVP의 기본 추출 경로 |
| 도구 사용 에이전트 | `from langchain.agents import create_agent` | Part B 추가 근거 탐색의 제한된 읽기 도구 Agent에 사용([실행 구조 설계](docs/01.설계/04-agent-runtime-design[설계].md)); Part A 추출에는 쓰지 않음 |
| 에이전트 구조화 출력 | `response_format`, `ProviderStrategy`, `ToolStrategy` | 공급자 기능에 맞게 선택; 결과는 `structured_response`에서 읽음 |
| 프로세스 조립 | `StateGraph`, `START`, `END`, 함수 노드·조건부 edge | 신규 처리 흐름의 기본 구현 |
| 검증·재개 | `interrupt`, `Command(resume=...)`, 영속 checkpointer | 같은 `thread_id`로 재개; 적대 검증·검증 대상 해시 확인 |
| 상태 계약 | `TypedDict` 실행 상태, Pydantic 업무 데이터 | 노드는 상태를 직접 수정하지 않고 변경분 반환 |
| 확장 | `Send`와 reducer | 문단 병렬 추출이 필요할 때만 도입; 병합·중복 규칙을 먼저 정의 |

상태 필드·노드 분기·도구 레지스트리·하네스 정의는 [실행 구조 설계](docs/01.설계/04-agent-runtime-design[설계].md)에 둡니다.

고정 추출은 [모델 API](https://docs.langchain.com/oss/python/langchain/models#structured-output)를 사용하며, 에이전트가 필요한 경우에는 [구조화 출력 API](https://docs.langchain.com/oss/python/langchain/structured-output)를 적용합니다. 출력 타입 검증 이후에도 근거·단위·참조 검증은 별도 업무 함수가 수행합니다. 공급자별 지원 방식과 모델의 도구·구조화 출력 동시 지원 여부는 통합 검사로 확인합니다.

[Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)는 일반 Python 함수를 노드로 연결하므로 함수 중심 설계와 함께 사용할 수 있습니다. [Functional API](https://docs.langchain.com/oss/python/langgraph/functional-api)의 `@entrypoint`, `@task`도 검토했으나, 현재 공식 안내는 신규 워크플로에 Graph API를 권장하므로 기본 경로는 StateGraph로 확정합니다. Functional API는 기존 함수 흐름을 그대로 감싸는 별도 요구가 생길 때 재검토하며 같은 프로세스를 두 방식으로 중복 구현하지 않습니다.

구현 시에는 동기 `invoke`를 로컬 worker의 출발점으로 사용합니다. 비동기 경로를 추가할 경우 HTTP·모델·DB·체크포인터까지 비동기 지원을 맞추고 `ainvoke`를 사용합니다. 재개될 수 있는 노드의 외부 쓰기는 한 트랜잭션으로 묶어 부분 완료 상태를 남기지 않습니다(`write_graph_batch`는 적재와 완료 기록을 함께 커밋). 서로 다른 저장소에 걸치는 쓰기는 한 노드에 섞지 않고 노드를 나눕니다. [interrupt 문서](https://docs.langchain.com/oss/python/langgraph/interrupts)에 따라 검토 노드의 재실행을 고려하고 중단 신호를 일반 예외 처리로 삼키지 않습니다.

버전 적용 완료 기준은 Python·LangChain·LangGraph·공급자 패키지·체크포인터의 호환 버전을 `uv.lock`에 고정하고, 구조화 출력·조건 분기·검토 재개·프로세스 재시작·중복 적재 검사를 통과하는 것입니다. 아직 패키지 설치나 호환성 실행 검증은 수행하지 않았습니다.

| 순서·기능 | 구현 내용 | 주요 산출물 | 완료 기준 |
|---|---|---|---|
| F01 구현 환경 | 패키지·로컬 PostgreSQL 접속(그래프 테이블 포함)·로그 구성(`APP_MODE=local_admin`) | pyproject.toml, scripts/, .env.example | 로컬 DB 연결·그래프 테이블 마이그레이션 및 설정 누락 오류 확인. |
| F02 DB 생성 | FK 없이 PK·인덱스 구성, 논리 참조 검사·잠금·삭제 제한 구현 | db/, integrity.py, migrations/ | 데이터 보존, FK 미생성, 잘못된 참조·삭제 거부, 동시 쓰기 경합 검증 |
| F03 뉴스 수집 | 목록→URL 정규화→본문·발행 시각 파싱→저장 | crawler/, 수집 CLI | 고정 HTML 파싱 통과, 지정 범위 수집 결과·오류 집계 |
| F04 중복·수정 처리 | 기사 키와 본문 해시 비교, 변경 시 새 원문 버전 생성 | 버전 저장·재수집 로직 | 동일 입력 재수집은 버전 불변, 본문 변경은 새 버전 생성 |
| F05 Part A 분석 설계 | 질문·표본·온톨로지·분석/보고서/근거 계약 생성·검증·적대 검증·자동 승인 | ontology/, analysis/, 검증된 계약 | 질문 표현 가능, 미검증 계약의 KG 생성·보고서 사용 차단 |
| F06 Part A 구조화 추출 | 주제 필터, 문단 분할, LangChain 출력 모델·프롬프트 구현 | extraction/, prompts/ | 후보 JSON 생성, 근거 원문 구간 유지, 긴 기사 누락 평가 |
| F07 Part A 검증·정합화 | 참조·근거·단위·시간 검사, 기관 별칭 및 사건 후보 매칭 | validators.py, canonicalization.py | 근거 없는 주장 차단, 부정·동명기관·단위 오류 사례 통과 |
| F08 워크플로 | 단계 상태·조건 분기·제한 재시도·적대 검증 대기·재개 구현 | workflows/ | 중간 실패 후 복구, 검증 실패 후보 미적재, 무한 수정 루프 방지 |
| F09 Part A KG 인계 | 고유 제약·멱등 적재·버전 manifest·ready snapshot 확정 | graph/, analysis/snapshots.py | 중복·부분 적재 방지, ready 자료만 B 사용, 입력 근거 재현 |
| F10 조회 API | 기사·기관 사건·근거·작업 상태·검토 API 구현 | api/, API 문서 | 원문 버전까지 추적, 필터·페이지 처리·오류 응답 검증 |
| F11 PWA 화면 | 반응형 사용자·관리자 화면, 인증·설치·캐시·업데이트 구현 | frontend/, 관리자 API 의존성 | 근거 탐색·관리 기능, 미인증 변경 차단, 설치·오프라인·업데이트 검증 |
| F12 품질·백업 | 고정 평가셋·정기 dump·별도 보관·복원 검증·비용 보고 | scripts/, tests/, evaluation/, 백업 문서 | 정기 dump·별도 사본·실제 복원 및 재실행·정정 검증 통과 |
| F13 Part B 보고서 | 검증된 계약·ready snapshot 확인·질문별 근거 탐색·비교·작성·적대 검증·자동 공개 | research/, 보고서 API·PWA | A→B 버전 일치, 주요 주장 근거 연결, 검증 실패 초안 미공개, 버전 고정 다운로드 |
| F14 참조·검색 실험 | 원본 source/commit/license 기록, schema/정합화/보고서 retrieval embedding 비교 | references.yaml, retrieval/, evaluation/ | baseline 대비 검색/최종근거 개선·snapshot 필터·차원/용량/비용 검증 후 기능별 활성화 |

### 크롤러 구현 세부 방침

- 참조 코드에 지정된 매일경제 `009`, 서울경제 `011`, 한국경제 `015`를 초기 수집 후보로 두고 설정 파일에서 선택합니다. 실제 수집 가능 여부는 구현 시 확인합니다.
- 언론사·시작일·종료일·최대 페이지를 명시하고 전체 이력 무제한 수집을 기본값으로 두지 않습니다.
- 참조 코드의 요청 간격 3초·타임아웃 20초를 초기 설정으로 활용하고, 사이트 정책과 응답에 맞춰 조정합니다.
- 빈 본문·필수 요소 누락을 정상 완료로 표시하지 않고 재수집 대상으로 기록합니다. 저장은 단순 `INSERT IGNORE` 대신 중복·변경·무결성 오류를 구별합니다.
- 403은 수집을 중단하고, 429는 `Retry-After`를 존중하며, 503·네트워크 오류는 제한된 backoff 후 실패 상태로 남깁니다. 접근 제한을 우회하지 않습니다.
- 수집 허용 범위와 이용 조건을 확인한 출처만 활성화합니다. HTML 구조 변경은 고정 fixture 검사와 본문 누락률로 감지합니다.

### 추출 워크플로

이 추출·검증·정합화·KG 적재 워크플로는 **Part A** 소속입니다. Part B는 ready snapshot을 읽는 보고서 작업만 수행합니다.

```text
load_version → filter_topic → split_text → extract → validate
  ├─ 유효 → canonicalize → 필요시 review → persist → complete
  ├─ 수정 가능 → 제한된 repair → validate
  ├─ 지원하지 않는 타입·모호한 값 → review 또는 보류
  └─ 예산 초과·복구 불가 → failed
```

상태에는 `job_id`, 원문 버전, 후보, 검증 오류, 스키마·프롬프트·모델 버전, 재시도 횟수, 사용 토큰, 경과시간을 둡니다. 일시 오류 재시도와 의미 수정 재호출은 별도로 집계하고 최대 횟수·총 토큰·총 시간을 제한합니다. 검증 통과 시 후보 해시를 저장하고 후보가 변경되면 재검증합니다.

영속 checkpointer와 동일 실행 식별자로 재개합니다. 그래프 테이블 반영과 작업 완료 표시는 같은 PostgreSQL 트랜잭션으로 묶고, 재실행에 대비해 그래프 쓰기는 멱등 upsert로 구성합니다. 트랜잭션이 실패하면 롤백 후 같은 작업을 재실행합니다. 기사 정정은 원문 버전 사이의 변경 관계로 기록하고 수정 전·후 주장과 근거를 함께 보존합니다. 새 원문 버전이라는 이유만으로 이전 주장을 분석에서 제거하거나 모두 철회하지 않습니다. 단순 본문 변경과 명시적 정정·철회는 구분하고, 명시적 정정도 해당 주장·필드에 근거를 연결합니다. `claim_status_events`의 처리 대체 상태는 같은 원문에 대한 대표 추출 결과 선택과 구분하여 기록하며, 보도 이력 조회를 현재 `active` 결과만으로 제한하지 않습니다.

**원문 이력과 처리 번호 분리(2026-12-07 확정):** 원문 버전은 관측한 보도 이력이고 처리 번호는 같은 원문을 재처리할 때 올리는 단조 증가 번호입니다. 대표 결과 선택 범위는 `(project_id, article_version_id, analysis_contract_version, ontology_version)`로 고정합니다. 선택 범위마다 목표 처리 번호와 대표 결과 ID를 관리하며, 목표 번호는 작업 등록 시 같은 부모 행 잠금 안에서 증가시킵니다. 유효 실행 토큰을 가진 작업 결과는 이력으로 보존하되, 대표 포인터는 목표 처리 번호 일치·필수 검증(적대 검증 포함) 통과 시에만 같은 잠금·트랜잭션 안에서 교체합니다. 같은 작업 재시도는 처리 번호를 유지하고, 새 재처리는 새 번호를 부여합니다. 실행 토큰 또는 초기화 세대가 무효인 Worker의 쓰기는 기존 규칙대로 거부합니다. 새 처리가 실패하면 기존 대표 결과를 보존하고 이전 처리 기준임을 표시하며 자동으로 과거 작업을 승격하지 않습니다. 원문 v1·v2는 각각 대표 결과를 가질 수 있고 완료 순서로 서로 대체하지 않습니다. snapshot은 선택한 원문 버전·결과 ID·처리 번호를 불변으로 고정합니다.

체크포인트는 **로컬 PostgreSQL의 `langgraph` 스키마**로 통일합니다. `langgraph-checkpoint-postgres`의 `PostgresSaver`를 사용하고 비동기 경로에는 `AsyncPostgresSaver`를 적용합니다. 라이브러리 연결의 search_path를 전용 스키마로 고정하고 초기화 단계에서 `setup()`을 실행하도록 설계합니다. 설치 버전의 실제 테이블·인덱스·FK 미생성 및 스키마 적용을 통합 검사로 확인합니다. 직접 psycopg 연결을 생성할 때 필요한 autocommit·row factory 설정도 해당 버전에 맞춰 검증합니다. 연결은 직접 연결 또는 session pooler를 사용하며 체크포인트 상태에 DB 연결 객체를 저장하지 않습니다. [공식 영속성 안내](https://docs.langchain.com/oss/python/langgraph/persistence)

원문과 작업 테이블이 같은 PostgreSQL에 있어도 체크포인트 저장과 업무 저장은 서로 다른 트랜잭션일 수 있으므로 자동 원자성을 가정하지 않습니다. thread_id와 작업 ID의 대응을 보존하고 재시작 후 검증 대기·실패 지점에서 재개합니다. 실행 중·검증 대기 체크포인트는 유지하고 완료 작업은 보존 정책에 따라 정리합니다. SQLite·임시 파일시스템은 영속 저장소로 사용하지 않습니다.

### API 및 화면 계획

| API 초안 | 기능 | 연결 화면 |
|---|---|---|
| `POST /crawl-runs` | 범위를 검증하고 수집 작업 등록 | 수집 실행 |
| `GET /crawl-runs/{id}` | 진행·저장·실패 건수 조회 | 수집 현황 |
| `GET /articles` | 언론사·기간·키워드 검색 | 기사 목록 |
| `GET /articles/{oid}/{article_id}` | 원문 버전·연결 사건 조회 | 기사 상세 |
| `POST /processing-jobs` | 추출·재처리 작업 등록 | 처리 실행 |
| `GET /processing-jobs/{id}` | 처리 단계·오류·비용 조회 | 처리 현황 |
| `GET /entities/{id}/events` | 기간별 사건·주장 조회 | 기관 타임라인 |
| `GET /claims/{id}/evidence` | 필드별 인용·원문 위치 조회 | 근거 상세 |
| `GET /verifications`, `POST /verifications/{id}/run` | 적대 검증 목록·실행·판정 | 검증 화면 |
| `POST /admin/analysis-contracts`, `POST /admin/analysis-contracts/{id}/verify` | Part A 분석 계약 생성·적대 검증(통과 시 자동 승인) | 계약 설계·검증 |
| `POST /admin/kg-snapshots`, `GET /admin/kg-snapshots/{id}` | Part A 인계 manifest 생성·검증·상태 조회 | KG 인계 |
| `POST /research-jobs` | Part B 브리프·ready snapshot 기반 보고서 생성 | 보고서 실행 |
| `GET /reports`, `GET /reports/{id}`, `GET /reports/{id}/markdown` | 공개된 보고서·고정 버전·다운로드 | 공개 보고서 |

표의 경로는 `/api` 접두사를 생략한 계약 초안입니다.

수집·추출은 요청 안에서 끝까지 실행하지 않고 로컬 PostgreSQL 작업 큐를 로컬 단일 Worker가 처리합니다. 작업 선점·실행 lease·만료 복구를 구현하여 재시작 후에도 미완료 작업을 찾을 수 있도록 합니다. MVP에서는 사용자 조회와 관리자 API·실행·검토·삭제 모두 로컬에서 동작합니다. 관리자 인증은 MVP에 포함하고 원격 관리·다중 사용자 역할은 후속 단계로 둡니다.

### 관리자 화면 구성

Part B 메뉴는 **리서치 보고서**를 중심으로 구성합니다. 개별 brief(질문·대상·기간·정보 기준 시점·분석 모드)와 Part A의 승인 분석 계약·온톨로지·ready snapshot을 지정하여 생성합니다. 문장별 근거·상충 보도·검증 오류를 LLM 적대 검증으로 확인한 뒤 자동 공개하고 재작성은 새 초안 버전으로 처리합니다.

사용자·관리자 화면은 하나의 React PWA로 제공합니다. `/`는 사용자 조회, `/admin` 아래는 관리자 기능으로 나눕니다. 모바일은 단일 패널·카드 중심, 데스크톱은 표와 원문/후보 비교 패널을 사용하고, 긴 표·스키마 편집은 작은 화면에서도 접근할 수 있도록 구성합니다.

관리자 주 메뉴는 **Crawler / Part A / Part B**이며 관리·백업은 공통 메뉴입니다. Crawler에는 수집·원문 버전, Part A에는 온톨로지/분석 계약·추출·근거/정합화 검토·KG 적재·snapshot 확정·초기화, Part B에는 snapshot 선택·보고서 생성·적대 검증·자동 공개·재작성을 배치합니다. Part A 수정은 새 후보 해시와 재검증을 요구하며 승인 버전·KG를 삭제하고 재작업할 수 있습니다.

#### Part A 삭제·초기화·재작업

프로그램·프롬프트·출력 계약을 반복 수정하는 구현 단계에서는 **기존 Part A 데이터를 물리 삭제하고 재생성**할 수 있어야 합니다. 승인된 버전도 초기화 대상에 포함할 수 있으며, 버전 보존 원칙의 예외로 명시합니다. 매번 수동 SQL이나 프로그램 수정으로 데이터를 비우지 않도록 관리자 기능과 공통 실행 함수를 제공합니다.

| 작업 | 동작 |
|---|---|
| 선택 삭제 | 지정 실험·후보·승인 버전과 관련 검토 결과 삭제 |
| Part A 초기화 | 지정 프로젝트의 계약·온톨로지·추출·검토·KG·snapshot 삭제 |
| 삭제 후 재생성 | 대상 삭제 완료 후 선택한 원문 표본·업무 질문·현재 코드·프롬프트로 새 작업 등록 |

Crawler 원문은 유지하고 재사용합니다. 초기화 시 질문·표본·모델·프롬프트 설정은 재생성 입력으로 별도 보관할 수 있도록 합니다. 새 실행 ID·후보 해시를 생성하며 삭제된 버전 ID는 재사용하지 않습니다. 실행 중인 Part A 작업은 중지 완료를 확인한 뒤 삭제합니다.

Part B 참조가 없는 Part A 데이터는 사용 중 작업을 확인한 뒤 삭제할 수 있습니다. Part B가 참조하면 보고서 버전·인용·작업·checkpoint·snapshot·KG 영향 범위를 표시하고 관련 공개 보고서를 먼저 철회합니다. 연결 결과를 함께 정리하는 초기화 경로를 제공하고 고아 참조를 남기지 않습니다. 다른 프로젝트/snapshot의 공유 Entity·Event·근거는 보존하며 고립된 전용 노드만 정리합니다. 프로젝트 잠금·작업 종료·실행 토큰으로 초기화 중 새 참조와 이전 Worker의 늦은 완료 쓰기를 차단합니다.

초기화는 `APP_MODE=local_admin`에서 관리자 인증 후 실행합니다. `POST /admin/part-a/reset-preview`는 삭제 범위·참조 관계를 계산하고, `POST /admin/part-a/reset`은 명시된 대상·연결 Part B 포함 여부·재생성 옵션으로 실행합니다. 미리보기와 실행 사이 대상이 바뀌면 재계산을 요구합니다. 관리자 조작·초기화 작업 이력은 삭제 범위에서 제외합니다.

함수 흐름은 `plan_part_a_reset → lock_reset_scope → stop_and_wait_jobs → backup_before_reset → verify_reset_backup → delete_linked_part_b → delete_part_a_data → verify_reset → enqueue_part_a_rebuild`로 구성합니다. 대상 작업이 멈춘 뒤 사전 dump를 만들고 dump 검증(파일 생성·크기·`pg_restore --list` 목록 확인)이 성공해야 삭제를 시작합니다. 사전 백업이나 검증이 실패하면 삭제하지 않고 잠금을 풀며, dump 경로·해시는 초기화 작업 이력에 기록합니다. 연결 Part B가 없으면 해당 삭제 단계는 건너뜁니다. PostgreSQL에는 FK가 없으므로 자식→부모 순서(그래프 테이블 포함)를 프로그램에서 제어하고, 부분 실패는 초기화 작업 단계 이력을 이용해 재실행합니다. 전체 삭제와 검증이 성공하기 전에는 재생성을 시작하지 않습니다. 초기화가 완료될 때까지 대상 범위는 일반 조회·실행에서 제외합니다.

완료 기준은 사전 dump 검증 실패 시 삭제 중단, 선택/전체 초기화, 승인 버전 삭제, 원문 보존, 연결 Part B 정리, 공유 그래프 보존, 삭제 중 실패 후 재개, 같은 입력을 이용한 재생성입니다.

관리자 화면을 MVP 필수 기능으로 포함합니다. 사용자 화면은 검색·사건·근거 조회에 집중하고 관리자 화면은 데이터 생성·검토·복구를 담당합니다. 같은 FastAPI와 업무 함수를 재사용하며 화면에서 DB에 직접 접근하지 않습니다.

| 메뉴 | 표시 정보 | 실행 기능·처리 규칙 |
|---|---|---|
| 관리 대시보드 | 수집 건수, 대기·실행·실패·검토 건수, Worker heartbeat, DB 연결 상태 | 상세 작업으로 이동; 비밀값 없는 상태 정보만 표시 |
| 뉴스 수집 | 출처·언론사·기간·페이지 제한, 수집 이력·실패 사유 | 수집 등록, 실패 범위 재수집, 중지 요청 |
| 처리 작업 | 원문 버전, 단계, 시도 횟수, 오류, 모델·프롬프트·스키마 버전 | 추출 등록, 실패 작업 재시도, 특정 버전 재처리 |
| 추출 검토 | 후보·필드별 원문 근거·단위·기관 후보·검증 오류 | 적대 검증 판정과 사유 기록; 변경된 후보는 재검증 |
| 기사·정정 이력 | 기사 버전, 내용 해시, 최신 여부, 연결 주장 상태 | 버전 비교, 정정 재처리; 원문 직접 수정은 제공하지 않음 |
| 품질·비용 | 실행별 토큰·추정 비용·지연, 평가 결과·실패 유형 | 기간별 집계, 평가 보고서 확인 |
| 설정·버전 | 활성 출처, 처리 정책, 모델·온톨로지·프롬프트 버전 | MVP는 비밀값을 제외한 조회만 제공; 설정 변경은 파일·검증·재시작 절차 사용 |

수집·작업 목록은 상태 필터·페이지 처리·상세 오류를 제공합니다. 실행 요청은 작업 ID를 즉시 반환하고 화면은 상태를 조회합니다. 중지는 `cancel_requested`를 기록하고 Worker가 기사·문단 등 안전한 경계에서 확인하는 협력적 중지로 구현합니다. 이미 commit된 데이터는 보존하며 실행 중인 외부 요청의 즉시 취소를 보장하지 않습니다. 재시도는 기존 입력·버전을 유지하고, 새 모델·프롬프트로 재처리할 때는 별도 작업과 계보를 기록합니다.

관리자 지원 API로 `GET /admin/overview`, `GET /crawl-runs`, `GET /processing-jobs`, `POST /crawl-runs/{id}/cancel`, `POST /processing-jobs/{id}/retry`, `POST /processing-jobs/{id}/cancel`, `GET /admin/settings`를 추가합니다. 수집·추출 등록, 재시도·중지, 검토 결정과 상세 조회는 관리자 인증을 요구합니다. 화면 메뉴 숨김에 의존하지 않고 API에서 검증하며, 허용되지 않은 상태 변경은 충돌 응답으로 거부합니다.

로컬 단일 관리자 MVP는 관리자 화면에서 입력한 토큰을 `POST /auth/login`으로 전송해 서버의 `ADMIN_API_TOKEN`과 비교한 뒤, 서버 측 만료 가능한 세션을 생성하는 방식으로 구성합니다. 브라우저는 HttpOnly·SameSite 세션 쿠키를 사용하고 HTTPS 환경에서 Secure를 적용합니다. 변경 API에는 CSRF 토큰·Origin 검증을 적용합니다. 원본 관리자 토큰은 프런트엔드 빌드·localStorage·캐시·로그에 저장하지 않습니다. `POST /auth/logout`은 세션을 폐기하고 화면의 관리자 조회 상태도 비웁니다. 미설정·불일치·세션 만료 시 관리 API는 거부합니다. 다중 사용자 환경에서는 인증 의존성을 개인별 인증·역할로 전환합니다.

관리자 조작은 `admin_actions` 테이블에 작업 ID·행위·대상 버전·변경 전후 상태·사유·시각·결과를 기록합니다. 단일 토큰 방식의 행위자는 공유 관리자 식별자로 기록하며 개인별 추적은 다중 사용자 인증 단계에서 제공합니다. 작업 변경과 감사 기록은 같은 PostgreSQL 트랜잭션으로 처리합니다. 적대 검증 결정은 별도 이력과 연결합니다.

완료 기준에는 미인증 변경 차단, 중복 실행 요청의 중복 작업 방지, 중지·완료 경합 처리, 실패 재시도, 승인 대상 해시 검증, 비밀값 비노출, 관리자 조작 이력 보존을 포함합니다. DB 전체 초기화·스키마 변경은 CLI 절차로 유지하고, 범위가 정해진 Part A 삭제·재생성은 관리자 화면에서 제공합니다.

### PWA 구현 범위

**로컬 본체를 먼저 구현합니다**(2026-11-13 결정). MVP의 PWA·FastAPI·Crawler·Part A·Part B Worker는 로컬 PC에서 `local_admin`으로 실행하고 결과(지식그래프 포함)를 로컬 PostgreSQL에 저장합니다. GitHub는 소스·빌드 이력을 관리합니다.


`APP_MODE`는 `local_admin` 하나만 사용합니다. 관리자·인증·작업 등록·검증·삭제 라우트는 이 모드에서 등록합니다.

로컬 관리자와 Worker는 `local_admin`으로 실행하고 쓰기·LLM·체크포인트 권한을 사용합니다. Worker는 PC가 켜져 있고 프로세스가 실행 중일 때만 처리하며 PC 종료 전 체크포인트를 저장하고 종료합니다.

dump는 **로컬 Windows 작업 스케줄러가 로컬 PostgreSQL(정본)에서 생성**하고 `BACKUP_DIR`과 별도 위치(`BACKUP_COPY_DIR`)에 보관합니다. PC 종료로 누락된 예약은 다음 실행 가능 시 보완하며, 마지막 정상 백업 시각과 실패를 확인합니다.

Web App Manifest에 앱 이름·아이콘·시작 경로·표시 모드를 정의하고 Service Worker는 정적 앱 파일만 캐시합니다. `/api` 요청과 인증·관리자 데이터는 캐시하지 않으며, API 응답은 `Cache-Control: no-store`를 적용합니다. 오프라인에서는 안내 화면을 표시하고 실행·검증·삭제·재생성을 비활성화합니다. 변경 요청의 오프라인 큐나 자동 재전송은 구현하지 않습니다.

크롤링·온톨로지 생성·KG 생성은 서버 Worker가 처리하므로 브라우저 종료와 독립적으로 진행합니다. 작업 상태는 온라인에서 polling으로 확인하고, 재접속 시 서버에서 다시 조회합니다. 연결이 끊긴 시점의 상태를 완료로 표시하지 않습니다. 요청 결과가 불명확하면 요청 식별 키로 기존 작업을 확인한 뒤 재시도합니다.

Service Worker 새 버전은 업데이트 가능 안내 후 사용자가 적용하도록 하며, 스키마 편집·검토 중 자동 새로고침을 하지 않습니다. 빌드별 캐시 버전을 바꾸고 활성화 시 이전 정적 캐시를 정리합니다. 프런트엔드와 API 계약의 호환성을 검증하고 불일치 시 갱신을 안내합니다.

로컬 실행은 Vite `127.0.0.1:5173`에서 `/api`를 FastAPI `127.0.0.1:8000`으로 프록시합니다. 정적 서빙은 PWA 정적 파일과 `/api`를 같은 HTTPS origin으로 제공하여 쿠키·경로 처리를 통일하고, SPA 경로 새로고침에는 index.html fallback을 설정하되 `/api` 오류는 fallback하지 않습니다. 브라우저로 전달되는 `VITE_*`에는 공개 값만 허용합니다. 모바일에서 PC 서버를 이용할 때는 localhost가 모바일 자신을 가리키므로 별도 접근 가능한 HTTPS 주소가 필요합니다.

설치 기능은 지원 브라우저에서 검증하고 미지원 환경도 일반 웹으로 사용할 수 있도록 합니다. 완료 기준은 manifest·아이콘, 설치·재실행, `/admin` 직접 접근·새로고침, 미인증 API 거부, 오프라인 변경 차단, API 비캐시, 재연결 상태 복구, 업데이트 적용과 편집 보호입니다. PWA 동작 원리는 [설치 조건](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable)과 [Service Worker](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API)를 참고합니다.

### GitHub 형상관리·자동 검증

소스·기획·마이그레이션·온톨로지·프롬프트는 GitHub 저장소에서 관리합니다. 작업은 `feat/*`, `fix/*`, `docs/*` 브랜치에서 수행하고 PR 검증 후 `main`으로 병합합니다. `uv.lock`·`package-lock.json`을 커밋하고 `.env`·dump·개인 데이터는 제외합니다.

GitHub Actions는 PR과 `main` push에서 Python 정적 검사·핵심 테스트·React 타입 검사·화면 테스트·PWA 빌드를 실행합니다. 실제 DB·LLM 자격 증명 없이 fixture와 테스트 대역으로 검증하고, 별도 격리 환경의 통합 검증 결과를 추가로 관리합니다. 필수 검사가 누락·실패하면 성공으로 처리하지 않습니다.

MVP는 GitHub Actions 검증만 구성하며 로컬에서만 실행합니다. 검증 설정은 [CI/CD 문서](docs/07.운영_실험/01-ci-cd[구현].md)에 정리합니다.

## 7. 구현 순서와 예상 일정

1인 구현·로컬 MVP 기준의 6주 초안입니다. 실제 일정은 수집 허용 범위와 모델 평가 결과에 따라 조정합니다.

사용자가 제시한 1~11주 논문·GitHub 학습 순서는 별도의 연구 로드맵으로 유지합니다. 6주 MVP 일정이 전체 논문 재현 완료를 뜻하지 않습니다. F14는 핵심 Part A/B 종단 동작을 먼저 완료한 뒤 source audit→격리 비교→채택 게이트 순서로 진행하며 인과추론·대규모 예측 실험은 후속으로 둡니다.

| 단계 | 기간 | 구현 기능 | 확인할 결과 |
|---|---|---|---|
| 1 | 1주차 | F01~F02 | 환경 재현·데이터 보존형 DB 생성 |
| 2 | 2주차 | F03~F04 | 제한 범위 수집·중복·정정 처리 |
| 3 | 3주차 | F05~F07 | Part A 온톨로지·분석 계약·LLM 추출·검증 |
| 4 | 4주차 | F08~F09 | Part A 검토·복구·멱등 적재·ready snapshot |
| 5 | 5주차 | F10~F11 | React PWA 사용자·관리자 화면·세션 인증·관리 기능 |
| 6 | 6주차 | F11~F13 및 통합 보완 | 심층 보고서 생성·인용 검증·공개·다운로드·복구 시연 |

구현 순서는 공통 DB → Crawler → Part A 온톨로지/분석 계약 → Part A KG 구축·snapshot → Part B 보고서 한 편 → 관리/공개 화면·백업·CI/CD 통합입니다. 재현 가능한 보고서와 근거 경로를 먼저 검증하고 실시간 공개 질의응답은 후속으로 둡니다.

## 8. 검증과 완료 기준

기능 동작과 추출 품질을 별도로 평가합니다. 아래 수치는 초기 목표이며 측정 결과가 아닙니다.

| 항목 | 검증 방법·초기 목표 |
|---|---|
| 평가 데이터 | 정답 기사 40건 이상, 개발·보류 각 20건 이상; 같은 사건은 한쪽에 배치 |
| 사건 정확성 | 보류셋에서 기관·종류·날짜·변화폭 완전 일치 precision 90% 이상, recall 80% 이상 목표 |
| 근거 추적 | 적재된 모든 주장에 유효한 원문 버전·구간 존재; 필드별 의미 지지는 사람이 별도 평가 |
| 오류 차단 | 근거 누락·끊어진 ID·지원하지 않는 타입·거절 후보의 그래프 적재 0건 |
| 수집·중복 | 동일 기사 재수집 시 기사·버전 수 불변, 수정 기사에는 새 버전 생성 |
| 복구·일관성 | 적재 전후 강제 중단·재실행·동시 실행에서 중복과 유실 여부 확인 |
| 시간·상태 | 발행일과 사건일 구분, 상대 날짜 불명확·부정·전망 사례의 오적재 차단 |
| 보고서 | 주요 주장 인용 연결·근거 의미 지지·상충 보도·한계 명시·cutoff 준수·비공개 초안 차단·Markdown 출력 검증 |
| 비용·응답 | 실행별 토큰·비용·p95 시간 기록; 파일럿 20건 후 예산·성능 기준 확정 |

TP·FP·FN과 판정 규칙을 함께 기록하며 분모가 0인 precision/recall은 N/A로 표시합니다. 모델·입력 해시·패키지·프롬프트·온톨로지 버전을 남겨 결과를 재현할 수 있도록 합니다. 모델 자체 평가만으로 완료를 판정하지 않습니다.

## 9. 주요 위험과 대응

| 위험 | 대응 |
|---|---|
| 뉴스 접근 제한·HTML 변경 | 출처별 활성화 설정, 오류 감지, 고정 HTML 회귀 검증 |
| 잘못된 사건·보도 반응·수치·시간 추출 | 관측/전망/해석 구분, 필드별 근거, 결정적 검증과 LLM 적대 검증 |
| 기관·사건 과잉 병합 | 모호한 항목은 보류하고 병합 이력·취소 경로 확보 |
| 기사 정정과 추출 재처리 혼동 | 수정 전·후 보도 이력·변경 관계 보존, 같은 원문의 대표 처리 결과만 번호 비교로 교체 |
| RDB·그래프 간 부분 완료 | 작업 상태·멱등 키·재처리 및 대조 작업으로 복구 |
| 모델 비용 증가 | 주제 필터·결과 캐시·입력 길이·호출 횟수·실행 예산 제한 |

## 10. 참조 자료와 적용 범위

| 참조 | 확인한 내용 | 이 프로젝트 적용 |
|---|---|---|
| `D:\_GIT\ML\01.Lesson\11.AI_Agent\MiniPrj\src\db` | create_tables.py, mariadb.py의 테이블·접속·트랜잭션 구조(MariaDB 기반) | 기사 식별 키와 연결 구조 활용; PostgreSQL(psycopg 3)로 재작성(`src/db/postgres.py`), DROP TABLE 초기화를 데이터 보존형으로 변경 |
| `D:\_GIT\ML\01.Lesson\11.AI_Agent\MiniPrj\src\crawler` | load_news.py, load_news_2.py의 수집 함수·요청 간격·중복 검사 | 목록·본문·정규화 구조 활용; 버전·정정·재개 처리 추가 |
| `D:\_GIT\ML\00.Docs\00.PDF_지식그래프\Research_News\backup` | 요구사항, KG 계약, 신뢰성, 저장, 평가 문서 | 질문 중심 온톨로지, 근거·주장·사건 분리, 안정 ID, 검토·복구·평가 원칙 반영 |
| [LangChain 공식 문서](https://docs.langchain.com/oss/python/langchain/overview) | 모델·도구·에이전트 구성 역할 | 구조화 추출 계층 설계 참고 |
| [LangGraph 공식 문서](https://docs.langchain.com/oss/python/langgraph/overview) | 상태·노드·분기·영속 실행 역할 | 처리 워크플로와 검토·재개 설계 참고 |

참조 폴더의 학습 예제를 검증이 끝난 구현으로 간주하지 않습니다. 이 기획서는 참조 자료를 바탕으로 작성한 신규 설계이며, PostgreSQL 구축과 기존 기사 데이터 이관은 완료했지만, 크롤러의 PostgreSQL 쓰기 경로 실검증·LLM 호출·그래프 적재는 아직 실행하지 않았습니다.

## 라이선스

Apache License 2.0 ([LICENSE](LICENSE)). 기사 본문·말뭉치 등 외부 데이터는 이 라이선스 대상이 아니며 저장소에 포함하지 않습니다.


## 2026-11-19 결정 사항 및 구현 범위

[구현 착수 결정 기록](docs/04.결정_감사/01-implementation-decisions[결정기록].md)에 로컬 PostgreSQL 기준, 후보 표본, 최소 스키마, archive·평가·백업 진입 조건을 정리했습니다. 실제 수집·LLM 호출·DB 생성·자동 백업은 아직 실행하지 않았습니다.

```powershell
uv sync --python 3.12
uv run pytest -q
uv run newscontext-pilot schemas
```

현재 구현 파일은 `src/newscontext/`와 `tests/test_foundation.py`, 후보 표본 설정은 `configs/pilot.json`입니다. 아래 표본은 실측 데이터가 아니며 테스트는 합성 문구를 사용합니다. 기존 폴더·API·LangGraph 설계는 후속 구현 계획입니다.


## 사용자 질문과 인터랙티브 보고서 설계

2026-12-08에는 전체 보고서 생성과 별도로 `temporal_probe.py`·`run_temporal_probe.py`에서 시행 상태 분류와 시간 표현 선택을 분리하는 작은 실험을 구현했습니다. 실제 2회 호출에서 상태 분류는 개선됐지만 시간-사건 관계 오류가 남아 최종 차단했습니다. 전체 미해결이 해소된 것으로 표시하지 않으며 [실측과 한계](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)를 따릅니다.

자연어 입력·범위 확인·LangGraph Agent 근거 탐색·유형별 보고서 구성·펼침/접기 지도·인쇄 요약은 [별도 상세 설계](docs/01.설계/05-interactive-research-report[설계].md)에 정리했습니다. 기존 Part B를 확장하는 설계 초안이며 실행·화면 구현은 아직 수행하지 않았습니다.


### 자료 부족 시 최소 보강 — 2026-12-07 결정

Part B는 베이스 KG에서 부족한 정보를 고정 snapshot의 corpus manifest가 허용하는 원문에서 추가 검색하고, 승인된 타입 안에서 제한 추출·검증해 보고서 입력으로 보존할 수 있습니다. 공통 KG·온톨로지는 수정하지 않습니다. 원문 부재·새로운 스키마 필요 시에는 자료 부족 표시 또는 Part A 보완 요청으로 처리합니다. 기존의 Part B 추출 금지는 KG 재구축·공통 적재를 뜻하며 이 제한된 보고서 입력 보강과 구분합니다. 동일 입력·설정의 검증 결과만 재사용하며 별도 보강 KG·유사도 병합·자동 승격은 보류합니다. 상세 기준은 [질문별 최소 보강 전략](docs/01.설계/05-interactive-research-report[설계].md)을 따릅니다.


### 검증·수정 Loop — 2026-12-07 결정

저장 원문·웹 재검토 결과를 반영해 **질문별 후보 탐색 → 원문 문맥 확인 → 근거표 고정 → 충돌 검사 → 오류 필드만 수정 → 수정 전후 비교 → 보고서/지도 구성**을 적용합니다. 근거 ID 존재·구조 검사 통과는 의미 정확성의 보장이 아닙니다. 정책 종류·대상·조건, 사건일·게시일·버전 가용시각, 직접 발언자를 구분합니다. 상세 기준과 미해결 항목은 [실행 설계](docs/01.설계/04-agent-runtime-design[설계].md), 실험 한계는 [검증계획](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)에 모읍니다. 웹 검색은 별도 비교 실험이며 운영 Part B의 허용 도구를 확장하지 않습니다. 설계 반영이며 운영 파이프라인 구현 완료를 뜻하지 않습니다.

유형별 웹 탐색 결과에 따라 발언·정책 단계·정정 대상·발언자·버전 시점·원출처를 분리하는 [판단 검증 기준](docs/01.설계/04-agent-runtime-design[설계].md)을 보강했습니다. `src/newscontext/com/research_checks.py`와 합성 시나리오 테스트는 독립 검증 시제품이며 운영 Agent 연결·실제 뉴스 정확도 검증은 아직 수행하지 않았습니다.

온톨로지 제안·추출/보강·보고서/지도는 생성→검증→오류 부분 수정→재검증으로 연결합니다. 최초 생성 포함 기본 상한 3회, 개선과 잔여 전체 예산이 확인될 때만 최대 5회를 허용합니다. 통과 시 즉시 종료하고 동일 오류 반복·개선 없음·예산 소진은 조기 종료합니다. 검증·재개 대기는 자동 반복하지 않으며 재개해도 횟수를 유지합니다. 검증 실패 결과를 자동 승인하지 않습니다. 구체적 운영 기준은 [실행 설계](docs/01.설계/04-agent-runtime-design[설계].md)의 공통 Loop 기준을 따릅니다.


### 2026-12-07 저장 원문 보고서 파이프라인 시제품

`report/` 모듈에 버전·offset 기반 구간 ID, 항목별 후보 검색, 고정 8행 근거표, 시간/발언자/정책 범위 검사, 허용 필드 부분 수정, 일반 루프 반복·조기 종료, 원문 기반 결정적 보고서 구성을 연결했습니다. 현재 항목은 관세 회고 질문용 최소 프로필이며 임의 질문·다른 사건의 일반화는 미검증입니다. `report/run.py`는 명시적 `--live`·모델별 설정·최대 3회·예약 예산·사용량/오류 기록을 담당합니다. 근거표 라벨의 의미 검증은 2026-12-09 LLM 적대 검증 shadow 게이트로 연결했고, 역할별 모델·live 실측·운영 snapshot/DB·PWA·웹 검색은 미완료입니다.

```powershell
uv run python -m newscontext.report.run data/comparisons/raw-vs-web-20261207/stored/input.private.json --env-file .env --live --question "한미 상호관세의 통보·합의·명령·시행 경과와 평가·시장 반응을 회고 분석하라."
```

결과는 Git 제외 `data/report-runs/<실행 ID>/`에 입력/응답·시도별 근거표·검사·보고서·모델/사용량으로 보존합니다. 자동 승인·공통 KG 쓰기는 없습니다. 파일 해시 고정은 `--expected-hash`로 요청할 수 있습니다. 두 CLI 모두 `--verification shadow|live`를 지원합니다. 기본은 shadow이고, live는 통과한 `--shadow-gate`가 필요합니다. 2026-12-10에 사람 검토·`--resume`·체크포인트 경로는 제거했습니다. 온톨로지·보고서 모두 `--verification-attempts N`으로 검증 findings를 다음 수정에 피드백해 재검증합니다(기본 1). 보고서는 `revision-*` 폴더에 수정 호출을 따로 기록합니다. 실제 `gpt-4o-mini` 실행 2건은 계약 오류 및 의미/부분 수정 오류로 차단했으며 정상 보고서 완성이나 딥시크 실행으로 기록하지 않습니다. 검증 상세는 [03 실험 기록](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)을 따릅니다.

### 2026-12-07 온톨로지 제안 워크플로 첫 실행

`src/newscontext/com/llm.py`는 여섯 공급자의 명시적 선택·필수값 검사·클라이언트 초기화를 담당합니다. `ontology/pilot.py`는 후보 계약·원문 검사·일반 제안 루프·검토 카드를, `ontology/run.py`는 명시적 실행·호출 예약/기록·로컬 산출물을 담당합니다. 이 단계는 고정 LLM 워크플로이며 자유 탐색 Agent·KG 적재는 아직 없습니다.

```powershell
# --live는 외부 모델 호출을 허용합니다. 기본 상한은 최초 생성 포함 3회입니다.
uv run python -m newscontext.ontology.run data/pilots/tariff-korea-20250707-20250807-7e26ad34 --env-file .env --live
```

첫 20건 실행은 openai/gpt-4o-mini 생성 3회 후 원문 인용 불일치 9건으로 차단됐습니다. 후보와 실패 근거를 검토 카드로 보존했고 승인·KG 적재는 하지 않았습니다. [실측 기록](docs/02.기획_계획/02-corpus-feasibility[검증계획].md)을 참고합니다. 다른 공급자는 모델/키를 설정해 별도 검증해야 하며 자동 fallback은 없습니다. Ollama cloud는 native structured output을 사용하지 않고 JSON 텍스트를 받아 Pydantic으로 사후 검사하는 경로입니다. local은 loopback·클라우드 태그 차단을 적용하지만 로컬 서버가 원격 프록시를 하지 않는 운영 구성도 확인해야 합니다.
