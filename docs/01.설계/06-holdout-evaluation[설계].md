# Holdout 평가·재현 설계

상태: 템플릿 초안. 실제 holdout 케이스·라벨은 아직 없다. 기준은 [ADR-015](../04.결정_감사/01-implementation-decisions[결정기록].md)와 [README 데이터 원칙](../../README.md)을 따른다.

## 1. 목적

`activation_allowed=true`를 실제 품질 근거로 쓰려면, 튜닝에 쓰지 않은 **독립 holdout**에서 known_bad 재현율과 known_good 오탐을 측정해야 한다. 현재 activation은 합성 양성 통제 1건과 known_bad 3건으로 확인한 **메커니즘 검증**일 뿐 품질 보장이 아니다.

## 2. Git 포함·제외

| 대상 | Git | 이유 |
|---|---|---|
| holdout 매니페스트(`configs/holdout-*.json`) | 포함 | 케이스 식별·해시·기대 라벨 고정 |
| 라벨 결정·사유(`excerpt_id`·offset·판정, 원문 문장 없이) | 포함 | 평가 기준 동결 |
| 기사 원문·후보 JSON·프롬프트/응답·측정 산출물 | **제외** (`data/holdout/`) | 저작권·비밀값·PUBLIC 저장소 |
| 비공개 번들 hash | 포함 | 다른 PC 재현용 참조 |

## 3. 매니페스트 스키마

`configs/holdout-20261210.json`의 `schema` 절을 따른다. 핵심 키:

- `case_id`, `target_kind`(ontology/report), `expected`(known_bad/known_good)
- `oid`·`article_id`·`version_id`·`content_sha256`(정규화 원문 UTF-8 SHA-256)
- `pilot_dir`(온톨로지), `path`(후보 결과 폴더, Git 제외)
- `excerpt_ids`, `labeler`, `reason`(원문 문장 인용 없이)

## 4. 재구성 절차 (다른 PC)

1. 매니페스트의 `oid`/`article_id`/`version_id`로 PostgreSQL `newscontext.articles` 또는 archive에서 원문을 조회한다.
2. 정규화 원문 UTF-8 SHA-256을 `content_sha256`과 대조한다. 불일치·부재는 `unavailable`로 제외한다.
3. `excerpt_ids`/offset으로 후보 근거를 재구성하고 라벨 결정을 적용한다.
4. DB/archive가 없으면 암호화 번들·사설 저장소로 `data/holdout/`을 옮기고 bundle hash를 매니페스트에 기록한다.

DB 볼륨과 `data/`는 Git으로 이전되지 않는다. 매니페스트는 "무엇을 재현할지" 고정하고, 원문 bytes는 DB/archive 또는 비공개 번들로 공급한다.

## 5. 표본·지표

- v0 스모크: 종류별 known_bad 20 / known_good 20. 0실패 시 95% 상한 약 15%.
- v1 게이트: 종류별 known_bad 50~60 / known_good 30~50. 0/50 약 6%, 0/60 약 5%.
- 지표: known_bad FAIL 재현율, known_good false-fail, 검사별 FAIL 분포, 역할 간 불일치율, N·신뢰구간.
- 합격: 사전 등록 임계값 통과 + 나쁜 후보 통과 0건 + 미사용 holdout 재현. 실패 시 `activation_allowed=false`.

## 6. 거버넌스

- holdout은 측정 후 튜닝에 사용하지 않는다. 변경 시 새 버전·새 매니페스트를 만든다.
- 양성 통제(known_good) 문구에 인과 단정을 넣지 않는다. 2026-12-10에 "관세협상의 결과로 관세율이 변화"가 `causal_direction` FAIL을 유발해 합성 known_good가 오탐으로 잡혔다. "…와 …가 함께 보도됨" 같은 서술형으로 쓰고 검증 전에 문구를 점검한다.
- 라벨링은 검증자와 다른 모델/사람이 수행하고 불일치는 합의로 기록한다.
- 원문 전문·프롬프트 원문·비밀값을 Git·로그·프런트엔드에 남기지 않는다.
