# GitHub 형상관리 및 자동 검증

상태: 기획. GitHub 저장소(mykim711231/NewsContext)는 연결했으나 실행 앱·패키지·Actions 설정은 아직 만들지 않았습니다. 아래 실행 파일은 앱 구현 단계에 생성합니다.

> **범위(2026-11-17 정리, 2026-12-03 조정):** 로컬 본체 우선 결정(2026-11-13)에 따라 MVP는 **형상관리와 자동 검증(GitHub Actions)**까지입니다. 배포(Render 등)와 공개 데모는 범위에서 제외합니다. 공개 데모 — 비목표 (필요하면 별도 결정으로 재도입). 저장소 기준과 환경변수 목록은 [README](../README.md)를 따릅니다.

최종 시연 산출물은 로컬 관리 화면에서 확인하는 검토된 심층 리서치 보고서입니다. CI에는 보고서 인용 계약·초안 비공개·Markdown 출력 검사를 포함합니다. 보고서 생성 Agent는 로컬에서 실행합니다.

문서를 수정·검토하는 전문가 에이전트는 구현 작업 방식이며 런타임 전문가 검색·카탈로그 서비스가 아닙니다. 앱은 Crawler 수집 → Part A LLM 온톨로지·KG 구축/검증 → Part B KG 활용 심층 보고서로 구성합니다. KG 추출·검증·정합화·적재는 Part A이며 Part B는 연구 브리프와 `analysis_contract_version`·`ontology_version`·`kg_snapshot_id`를 고정해 탐색·분석·작성·공개를 수행합니다. CI는 질문 유형·온톨로지·KG snapshot·보고서 절·허용 도구·예산/평가 계약의 호환성을 검사합니다.

## 형상관리

- `main`: 검증을 통과한 기준 코드(로컬 본체 기준).
- `feat/*`, `fix/*`, `docs/*`: 기능·수정·문서 작업 브랜치.
- PR에 변경 이유·사용자 동작·검증 결과를 기록하고 `main` 병합 전에 확인합니다.
- 가능한 저장소 보호 설정으로 PR과 필수 CI 검사를 요구하고 force push를 제한합니다. 사용 가능한 보호 기능은 저장소 공개 여부와 계정 요금제에서 확인합니다.
- 코드·SQL 마이그레이션·프롬프트·온톨로지 설정·의존성 lock 파일은 Git으로 관리합니다.
- 비밀값·원문 dump·캐시·로컬 실행 결과는 제외합니다. 샘플 데이터는 재배포 범위를 확인한 고정 fixture를 사용합니다.
- `.gitignore`는 이미 추적된 파일의 비밀값을 제거하지 않습니다. 첫 push 전에 tracked 파일·Git 이력·이미지 빌드 입력을 점검하고 노출된 비밀값은 폐기·재발급합니다. `.env.example`만 빈값 예시로 유지하며 `.env copy` 같은 복사본도 제외합니다.
- 구현 커밋 SHA를 버전 정보·로그에 남기고 안정 시연 버전은 태그로 표시합니다.

## 자동 검증

논문·GitHub의 [참조 구현 계획](11-reference-implementation-plan[계획].md)을 따라 source URL·commit·license/NOTICE·변형 범위·실험 ID를 기록합니다. 연구용 TLogic/MIRAI 등의 원본 의존성 환경은 제품 lock과 분리하고 원본 전체를 제품 환경에 설치하지 않습니다. 실제 파일을 확인하지 않은 upstream 경로·license는 확정 재사용 대상으로 표시하지 않습니다.

임베딩 변경은 [검색 설계](07-embedding-retrieval[설계].md)의 기능별 gate로 검증합니다. 일반 PR은 embedding API를 호출하지 않고 고정/대역 벡터로 dimension/profile 검증·snapshot/cutoff 필터·중복 키·금지 FK·원문 chunk offset을 검사합니다. pgvector 통합은 extension이 준비된 격리 PostgreSQL에서 수행하며 remote 모델의 품질/비용 평가는 별도 로컬 실험으로 기록합니다. CI에는 embedding 가중치·API 키·자동 재색인을 넣지 않고, 로컬 기본 설정(`EMBEDDING_ENABLED=false`)에서 보고서 조회가 임베딩 없이 동작하는지 확인합니다.

추가 회귀 항목은 KG snapshot 불변·검색 manifest 별도 버전·DB 사전 필터와 사후 소속 검사·source_type별 고유 키·초기화 중 늦은 vector 저장 거부입니다. ANN 결과는 같은 필터의 정확 검색 baseline과 비교합니다.

예정 파일: `.github/workflows/ci.yml`. `pull_request`와 `push`의 `main`에서 실행하고 저장소 읽기 권한으로 시작합니다. 외부 PR에 실제 비밀값을 전달하지 않습니다.

| 검사 | 내용 |
|---|---|
| Python | 고정 Python·uv 환경, lock 기반 설치, Ruff, 핵심 unit·API 계약 검사 |
| Frontend | 고정 Node.js·npm ci, TypeScript 검사, Vitest |
| 통합 | 격리된 PostgreSQL에서 FK 미생성·논리 참조·PostgresSaver 초기화/복구 검사; 그래프 테이블 마이그레이션·고정 SQL 조회 검사 포함 |
| 보고서 계약 | brief·analysis_contract_version·ontology_version·kg_snapshot_id 일치 및 snapshot ready 상태, 근거 manifest와 승인 해시, 초안/철회 보고서·타 프로젝트 인용 차단 |
| 최소 권한 | 워크플로 권한은 `contents: read`부터 필요한 만큼만 부여하고, CI가 DB 쓰기 권한이나 실제 비밀값을 갖지 않는지 검증 |

테스트 실행을 skip하거나 대상 파일 누락을 무시하는 성공 처리는 하지 않습니다. 필요한 검사와 앱 파일이 준비된 시점에 CI를 활성화합니다. CI에서 실뉴스 수집·유료 LLM 호출·정본 데이터 삭제·실제 dump를 실행하지 않습니다.

필수 job을 하나의 최종 `ci-required` 결과로 집계하고 모든 필수 검사 결과가 실제 `success`인지 확인합니다. 취소·누락·skip·실행할 테스트 0건을 성공으로 바꾸지 않습니다. 선택 검사는 필수 검사와 분리하고 main에서도 같은 검증을 실행합니다. Action 버전·실행 도구·이미지를 고정하며 `contents: read`부터 필요한 권한만 부여합니다. 외부 PR 코드를 비밀값이 있는 권한 컨텍스트에서 실행하지 않습니다. 정본 DB 연결이 필요한 실험은 로컬 기록으로 관리합니다.

## 배포 (범위 제외)

Render 등 배포 설정, Dockerfile 기반 공개 이미지, Auto-Deploy 연동, 배포 후 점검과 롤백 절차는 MVP 범위에서 제외합니다. 필요해지면 별도 결정으로 재도입합니다.

## 시퀀스

```mermaid
sequenceDiagram
    actor Dev as 작업자
    participant GitHub as GitHub PR·main
    participant CI as GitHub Actions
    Dev->>GitHub: 작업 브랜치 push·PR
    GitHub->>CI: PR 검증
    alt ci-required 성공
        CI-->>GitHub: 성공
        Dev->>GitHub: 확인 후 main 병합
        GitHub->>CI: main 커밋 검증
    else 검사 실패
        CI-->>GitHub: 실패
        Note over GitHub,CI: 병합 제한
    end
```

## 복구·데이터 변경

문제가 생기면 Git에서 수정 또는 revert PR을 만들어 CI를 통과시킵니다. 이전 커밋이 필요하면 해당 커밋을 체크아웃해 로컬에서 다시 실행합니다. 데이터베이스는 코드 rollback과 함께 자동 복구되지 않습니다.

스키마 변경은 로컬에서 추가 dump를 보관하고 별도 마이그레이션 절차로 실행합니다. 기존 앱과 호환되는 추가 변경을 우선 적용하고 새 구조를 반영한 뒤 사용하지 않는 구조를 정리합니다. 초기화·삭제·재생성·원문 수집·정기 백업은 로컬 관리자 화면과 Worker·작업 스케줄러에서 수행합니다.

코드·analysis contract·온톨로지·prompt 버전을 보고서와 함께 기록합니다. 코드 rollback 시 과거 체크포인트나 새 계약이 자동 호환된다고 가정하지 않고 별도 검사합니다. 데이터 복원 중에는 로컬 PostgreSQL(그래프 테이블 포함)의 정합성을 검증한 뒤 보고서 포인터를 확인하고 정상화합니다. 여러 저장소에 걸친 분산 트랜잭션으로 보장된다고 표현하지 않습니다.

Part A 재적재·초기화·KG 재구축은 로컬 관리자 전용 데이터 작업이며 코드 변경과 분리합니다. 변경 전 보고서가 참조하는 kg_snapshot_id와 원문·주장 manifest를 고정하고, 삭제 범위의 보고서는 철회/보류합니다. 새 KG가 생성돼도 기존 보고서의 참조 snapshot을 조용히 바꾸지 않습니다. Part B 보고서 작업이 KG를 수정·재적재하는 경로는 CI에서 차단합니다.

완료 기준: PR 실패 시 병합 제한, `ci-required` 집계가 실제 성공일 때만 통과, skip·누락 검사의 성공 처리 금지, 비밀값/덤프 미포함, 이전 커밋 복구 시연입니다.
