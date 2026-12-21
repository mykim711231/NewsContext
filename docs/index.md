# NewsContext 문서 색인

이 폴더의 문서를 **유형별 하위폴더**로 정리했다. 파일명 앞 번호(`NN-`)는 그 폴더 안에서의 순서일 뿐 전역 ID가 아니다. 문서 간 연결은 번호가 아니라 링크로 한다.

> 작성일: 2026-12-10 · 상태: 색인 초안. 폴더·번호는 이 문서와 `README §3 폴더 구조`가 함께 관리한다.

## 1. 정본 우선순위

문서가 충돌하면 다음 순서로 판단한다.

1. [README](../README.md) — 업무 단계명·상태값·범위의 정본
2. [PROGRESS](../PROGRESS.md) — 현재 상태·검증·우선순위의 정본
3. [AGENTS](../AGENTS.md)·[CLAUDE](../CLAUDE.md) — 작업·협업 규칙
4. 이 폴더의 설계·기획 문서 — 위 정본을 보조·상세화한다

`01.설계/`의 설계 문서는 구현 계약 초안이며, 세부 필드·API·클래스는 구현하며 확정한다. 구현 완료를 뜻하지 않는다.

## 2. 폴더 구조

| 폴더 | 성격 | 문서 수 |
|---|---|---|
| `00.메타/` | 문서 체계·하네스·폴더 구조 | 2 |
| `01.설계/` | 시스템·파이프라인 설계 | 6 |
| `02.기획_계획/` | 기획서·검증계획·참조 구현 계획·보고서 실험 | 10 |
| `03.연구_분석/` | 연구 방법론·기술 스택·활용 가능성·서비스 설계 | 6 |
| `04.결정_감사/` | 결정 기록(ADR)·소스 감사 | 2 |
| `05.가이드/` | 개발·검증·협업·학습 지침과 코드 규칙 | 8 |
| `06.다이어그램/` | 시퀀스 다이어그램 | 1 |
| `07.운영_실험/` | CI/CD·모의 실험 | 2 |
| `handoff/` | 세션별 인수인계(이력) | - |
| [ontology/](ontology/README.md) | 온톨로지 학습 원문과 체크포인트 | - |

## 3. 문서 목록

### 00.메타
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-하네스엔지니어링](00.메타/01-하네스엔지니어링.md) | AGENTS·문서 체계(하네스) 메모 |
| 02 | [02-폴더구조](00.메타/02-폴더구조.md) | 현재 저장소·src·tests·templates 구조 |

### 01.설계
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-part-a-planning[설계]](01.설계/01-part-a-planning[설계].md) | Part A: LLM 온톨로지·분석 계약·KG 구축 |
| 02 | [02-embedding-retrieval[설계]](01.설계/02-embedding-retrieval[설계].md) | 조건부 임베딩·하이브리드 검색 설계 |
| 03 | [03-report-output[설계]](01.설계/03-report-output[설계].md) | Part B: 보고서 출력·검토·공개 계약 |
| 04 | [04-agent-runtime-design[설계]](01.설계/04-agent-runtime-design[설계].md) | 실행 구조: 공유 상태·노드·도구·하네스 |
| 05 | [05-interactive-research-report[설계]](01.설계/05-interactive-research-report[설계].md) | 질문 기반 Agent·인터랙티브 리서치 지도 |
| 06 | [06-holdout-evaluation[설계]](01.설계/06-holdout-evaluation[설계].md) | holdout 평가·재현 템플릿 |

### 02.기획_계획
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-통합-기획서[기획]](02.기획_계획/01-통합-기획서[기획].md) | README+설계서2 통합 요약(정본 아님) |
| 02 | [02-corpus-feasibility[검증계획]](02.기획_계획/02-corpus-feasibility[검증계획].md) | corpus 규모·기준선 성과·임베딩 판정·실행 기록 |
| 03 | [03-reference-implementation-plan[계획]](02.기획_계획/03-reference-implementation-plan[계획].md) | 논문·GitHub 참조 구현·실험·학습 계획 |
| 04~06·기타 | [Claude](02.기획_계획/04-claude-market-report[실험].md) · [ChatGPT](02.기획_계획/05-chatgpt-market-report[실험].md) · [Google](02.기획_계획/06-google-market-report[실험].md) · [Perplexity](02.기획_계획/perplexity.md) | 다른 AI의 시장 변화 보고서 예시 |
| 07 | [07-question-report-mvp[임시기획]](02.기획_계획/07-question-report-mvp[임시기획].md) | 관심 주제 보고서 첫 버전의 화면·공개 범위·구현 순서 |
| 08 | [08-expectation-observation-screen[화면기획]](02.기획_계획/08-expectation-observation-screen[화면기획].md) | 개인 추적의 예상·관측 카드·자료 상태·변화 이력 |
| 09 | [09-shared-draft-transparency[임시기획]](02.기획_계획/09-shared-draft-transparency[임시기획].md) | 공유 초안의 표시·공유 안전장치·평가 재정의 |

### 03.연구_분석
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-research-approach[연구]](03.연구_분석/01-research-approach[연구].md) | 여섯 분석 축·근거 수준·범위 |
| 02 | [02-tech-stack-analysis[분석]](03.연구_분석/02-tech-stack-analysis[분석].md) | 기술 스택 역할·제약·통합 검증 |
| 03 | [03-project-use-cases[분석]](03.연구_분석/03-project-use-cases[분석].md) | 대화 주제별 정리·주간 보고서·다른 활용 방향과 비교 실험 |
| 04 | [04-question-report-service[분석]](03.연구_분석/04-question-report-service[분석].md) | 내 질문·보고서 생성과 저장·날짜별 추적·기간별 열람 |
| 05 | [05-question-tracking-and-judgment-history[분석]](03.연구_분석/05-question-tracking-and-judgment-history[분석].md) | 질문별 추적·품목표에 따른 판단 변경·보고서 이력 |
| 06 | [06-single-article-ontology-topic-density[연구]](03.연구_분석/06-single-article-ontology-topic-density[연구].md) | 기사 단위 온톨로지·주제 signature·밀집도·유의성 연구 초안 |

### 04.결정_감사
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-implementation-decisions[결정기록]](04.결정_감사/01-implementation-decisions[결정기록].md) | 구현 착수 결정·ADR |
| 02 | [02-source-audit[감사기록]](04.결정_감사/02-source-audit[감사기록].md) | 참조 GitHub 실제 파일·함수·license 확인 |

### 05.가이드
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-postgres-vscode-connect[가이드]](05.가이드/01-postgres-vscode-connect[가이드].md) | PostgreSQL VS Code 접속 |
| 02 | [02-prompt-engineering[가이드]](05.가이드/02-prompt-engineering[가이드].md) | 프롬프트 작성·수정 기준 |
| 03 | [03-langchain-langgraph-pitfalls[가이드]](05.가이드/03-langchain-langgraph-pitfalls[가이드].md) | LangChain·LangGraph 실무 주의점 |
| 04 | [04-code-conventions](05.가이드/04-code-conventions.md) | 모듈 분해·docstring 코드 규칙 |
| 05 | [05-langchain-langgraph-starter](05.가이드/05-langchain-langgraph-starter.md) | LangChain·LangGraph 시작 템플릿·의사결정표 |
| 06 | [06-development](05.가이드/06-development.md) | 설계 참조, 구현 원칙, 데이터 보호, 검증 명령 |
| 07 | [07-collaboration](05.가이드/07-collaboration.md) | 문서 작성, 적대적 검토, GitHub 계정, 인계·종료 |
| 08 | [08-ontology-learning](05.가이드/08-ontology-learning.md) | 온톨로지 실무 전문가 역할, 학습 검토·재개·원문 자동 기록 |

### 06.다이어그램
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-sequences[다이어그램]](06.다이어그램/01-sequences[다이어그램].md) | 대단위·하위 기능별 시퀀스 다이어그램 |

### 07.운영_실험
| 번호 | 문서 | 요약 |
|---|---|---|
| 01 | [01-ci-cd[구현]](07.운영_실험/01-ci-cd[구현].md) | GitHub 형상관리·자동 검증(로컬 전용) |
| 02 | [02-deepseek-simulation-prompt[실험]](07.운영_실험/02-deepseek-simulation-prompt[실험].md) | 딥시크 시뮬레이션·모델 의존성 검증 프롬프트 |

## 4. 권장 읽기 순서

1. [README](../README.md) → [PROGRESS](../PROGRESS.md)
2. `02.기획_계획/01-통합-기획서[기획]` — 전체 흐름 파악
3. `03.연구_분석/01-research-approach[연구]`·`02-tech-stack-analysis[분석]` — 방법론·기술
4. `01.설계/01~06` — Part A→B·실행 구조·지도·holdout
5. `02.기획_계획/02-corpus-feasibility[검증계획]`·`03-reference-implementation-plan[계획]` — 검증·참조
6. `04.결정_감사/` → `06.다이어그램/` → `07.운영_실험/`
7. 작업 규칙이 필요하면 `05.가이드/`

## 5. 유지 규칙

- 새 문서는 유형 폴더에 넣고, 그 폴더의 마지막 번호 +1을 붙인다.
- 문서를 옮기거나 번호를 바꾸면 이 색인과 참조 링크(`README`, `AGENTS`, `CLAUDE`, `PROGRESS`, `src/newscontext/README.md`)를 같은 변경에서 갱신한다.
- 폐기한 번호는 재사용하지 않는다(예: 과거 `13-backup-restore` 삭제분).
- `handoff/`는 세션 이력이며 현재 상태의 정본이 아니다.
