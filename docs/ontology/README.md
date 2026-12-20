# NewsContext — Ontology(온톨로지) 학습 기록

경제신문 기사의 온톨로지 변환에 앞서 온톨로지의 철학, 개념, 의미, 논리를 적대적 학습으로 이해한다.

## 학습 재개

다른 PC에서는 [이전 안내](../../INSTALL.md)에 따라 저장소를 받는다. [AGENTS.md](../../AGENTS.md) → [학습 지도·자동 기록 지침](../05.가이드/08-ontology-learning.md) → [체크포인트](learning_status.md) → 해당 원문 순으로 읽는다. 별도 부록 재병합은 필요하지 않다.

**[현재 로드맵과 진도](learning_status.md#4-진행-로드맵)** 기준으로 STEP 08 기초 학습을 마치고 STEP 09 추론을 학습 중이다.

[01번 문서의 전체 로드맵](01.Ontology_vs_Data_Model.md#2-전체-학습-로드맵)과 [대화 09의 개정안](03.Philosophical_Foundation.md#2-온톨로지-기본-학습-로드맵-재정의)은 같은 12단계 계획을 사용한다. 파일 번호는 기록 순서, STEP은 학습 순서다.

## 학습 원문 목차

| 순서 | 파일 | 기록 범위 |
|---|---|---|
| 01 | [01.Ontology_vs_Data_Model.md](01.Ontology_vs_Data_Model.md) | 대화 01–04, STEP 01~01-4: RDB, 추이성, 의미, 선언적 정의, 고객 VIP 사례 |
| 02 | [02.World_Assumption.md](02.World_Assumption.md) | 대화 05–08, STEP 10 세계 가정 선행 학습(당시 STEP 01-5~01-8), 개방·폐쇄 세계와 사용자 가설 |
| 03 | [03.Philosophical_Foundation.md](03.Philosophical_Foundation.md) | 대화 09–21, STEP 02~03 도입: 프로젝트 기준 합의, 존재론, 관점, 개념화, 발표와 공장 건설의 구분 질문 |
| 04 | [04.Conceptualization.md](04.Conceptualization.md) | 대화 22–28, STEP 03 개념화, 계획·발표·건설의 정의와 관계, 동일성, 학습 깊이와 종료 기준 |
| 05 | [05.Class_and_Instance.md](05.Class_and_Instance.md) | 대화 29–31, STEP 04 클래스와 인스턴스, 유형 소속과 하위 유형의 구분 |
| 06 | [06.Property.md](06.Property.md) | 대화 32–37, STEP 05 속성과 값의 구분, 직원 수와 신규 채용 인원, 기준 시점과 집계 대상의 역할 |
| 07 | [07.Relationship.md](07.Relationship.md) | 대화 38–45, STEP 06 공급 관계의 방향과 역할, 역관계와 대칭성, 요약과 추론, 미확인 기록 및 검토 범위 기준 |
| 08 | [08.Semantics.md](08.Semantics.md) | 대화 46–50, STEP 07 의미론, 공급사의 진리 조건과 용어의 구분 |
| 09 | [09.Axiom_and_Constraint.md](09.Axiom_and_Constraint.md) | 대화 51–65, STEP 08 공리와 제약조건, 필요조건·충분조건과 계약 정보 검증 |
| 10 | [10.Reasoning.md](10.Reasoning.md) | 대화 66, STEP 09 추론과 논리적 함의 |

후속 학습은 파일이 실제로 작성될 때 목차에 추가한다. 빈 학습 원문 파일이나 잘못된 링크는 만들지 않는다.

## 보존 방식과 한계

- 학습 원문: 현재 대화에서 확인 가능한 9개 학습 질문·응답을 주제별로 수동 전사했다. 사용자의 질문, AI의 설명, 반론, 반례, 가설, 표, 예제와 Mermaid를 요약하지 않고 옮겼다.
- 원문의 채팅 전용 SVG/UI 카드는 표·설명·Mermaid로 바꾸었다. 기존 Mermaid 코드의 채팅 전용 id는 제거했다. 원문 웹 인용 마커는 해당 출처 URL로 바꾸었다. 줄바꿈·공백은 Markdown 가독성에 맞추었다.
- 원래 채팅 플랫폼의 원시 메시지 JSON 또는 전체 채팅 내보내기 파일을 받은 것은 아니며, 문자 단위 동일성을 검증한 공식 원문 내보내기가 아니다. 도구 호출, 내부 메시지, 일반적인 저장·이전 안내 등 학습 외 대화는 학습 원문 범위에서 제외했다. 이전 학습의 기술적 내용 자체를 이번 전사에서 새로 검증하지 않았다.
- 체크포인트는 원문과 별개의 요약이다. 검증되지 않은 가설이나 이전 답변의 오류는 원문을 덮어쓰지 말고 새 정정 기록으로 남긴다.
- Mermaid 렌더링 및 SQL/Python 예제 실행은 하지 않았다. 프로젝트에 대한 가상 예시는 가정으로 읽는다.
