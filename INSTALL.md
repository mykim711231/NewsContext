# NewsContext / Codex 학습 기록 이전 방법

1. ZIP을 임시 폴더에 풀고 내부 `docs/ontology/`를 `D:\_GIT_PWA\NewsContext\docs\ontology\`에 복사한다. 기존 같은 이름의 파일이 있으면 덮어쓰지 말고 비교·병합한다.
2. `AGENTS_ontology_learning_append.md`의 내용을 기존 프로젝트 루트 `D:\_GIT_PWA\NewsContext\AGENTS.md`에 추가하거나 해당 지침을 병합한다. 기존 AGENTS.md를 교체하지 않는다.
3. VS Code에서 NewsContext 폴더를 열고 로컬 프로젝트 파일을 읽고 쓸 권한이 있는 Codex를 시작한다.
4. 다음 프롬프트로 학습을 재개한다.

```text
AGENTS.md를 읽어 적용해줘.
docs/ontology/learning_status.md와 해당 학습 원문을 읽고
현재 온톨로지 적대적 학습을 이어서 진행해줘.
사용자 질문과 최종 답변 원문은 해당 주제 문서에
매 응답마다 저장하고 체크포인트를 함께 갱신해줘.
기존 내용을 삭제하거나 요약으로 대체하지 말아줘.
```

5. 첫 답변 이후 실제 Markdown 파일에 새로운 문답이 추가되었는지 확인한다.
6. 새 세션에서도 체크포인트를 읽은 뒤 이어서 학습한다. 여러 PC에서 공유하려면 사용자가 관리하는 Git 원격 저장소에 커밋 및 동기화할 수 있다.

이 패키지는 로컬 PC의 파일을 직접 쓰거나 기존 Git 저장소를 수정한 결과물이 아니다. 백그라운드 프로세스를 설치하거나 Git에 자동 push하지 않는다.
