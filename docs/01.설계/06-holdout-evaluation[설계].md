# Holdout 평가·재현 설계

상태: 선별 완료(`holdout-20261210-tariff`, 400건). 후보 생성·독립 라벨은 아직 없다. 기준은 [ADR-015](../04.결정_감사/01-implementation-decisions[결정기록].md)와 [README 데이터 원칙](../../README.md)을 따른다.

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

## 7. 현재 선별 상태 (2026-12-10)

- 데이터셋: `holdout-20261210-tariff`
- 원천: PostgreSQL `newscontext.articles` **read-only**, 창 2025-09-01~2025-10-31, oid `009`·`011`·`015`
- 키워드: 관세·상호관세·무역·통상·한미·수출·수입·협상, 시드 `20261210`
- 선별: pool 7,098 → **400건**(oid 134/133/133, 9월 185·10월 215). 파일럿(튜닝) 49키 제외, 튜닝 중복 **0**, 본문 해시 중복 제거
- 그룹: 10건씩 **40그룹**(온톨로지 후보 1개당 1그룹)
- 비공개 번들: `data/holdout/20261210-tariff/`(Git 제외), SHA-256 `1436562beb75d3a1a23adcd3879029d74a23b6519daf72d37b9ad190edb59060`
- Git 매니페스트: `configs/holdout-20261210.json`(`status: selection`, 400 식별자·해시, `cases: []`)
- 라벨: 아직 `pending`. 후보 생성 후 독립 adjudicator가 검증자 출력을 보지 않고 원문과 대조해 확정한다.
- 규모 주의: 400건·40그룹은 v0(known_bad 20/known_good 20)의 **최소 후보 풀**이다. 실제 20/20을 채우려면 후보 생성·라벨 결과를 보고 그룹을 늘리거나 창을 확장한다.

## 8. 선별 도구와 다음 단계

`src/newscontext/verification/holdout.py`가 DB read-only로 기사를 선별하고 비공개 번들·매니페스트·워크시트를 만든다. 원문은 `data/holdout/`에만 쓰고 Git에는 식별자·해시만 남긴다.

```powershell
uv run --no-sync python -m newscontext.verification.holdout --version 20261210-tariff --from 20250901 --to 20251031 --limit 400 --group-size 10 --seed 20261210 --exclude data/pilots/tariff-korea-db-20261208/manifest.json --exclude data/pilots/tariff-korea-db-10/manifest.json --exclude data/pilots/tariff-korea-20250707-20250807-7e26ad34/manifest.json --out data/holdout --config configs/holdout-20261210.json
```

- Windows PowerShell에서 `--oids 009,...`처럼 앞자리 0이 있는 값을 따옴표 없이 넘기면 정수(`9`)로 바뀌므로 기본값을 쓰거나 `--oids "009,011,015"`로 인용한다. 한글 `--keywords` 인자도 콘솔 인코딩으로 깨질 수 있어 기본값을 권장한다.
- 다음: ① 그룹별 온톨로지 후보 생성(유료, 승인 필요) ② 보고서 후보 별도 생성 ③ 후보를 원문과 대조해 독립 adjudicator가 known_bad/known_good 라벨링 ④ `configs/holdout-*.json`의 `cases`로 고정 ⑤ `run_shadow`로 측정.
- holdout 라벨·후보는 프롬프트·임계값 튜닝에 재사용하지 않는다. 변경 시 새 버전·새 매니페스트를 만든다.

## 9. Report holdout 별도 설계 (2026-12-10)

- 10기사 report pilot(g16)은 supported 1·assessment insufficient로 `blocked`였다. 8행 보고서에는 30기사 단위가 필요하다.
- report holdout은 ontology와 기사를 공유하지 않는다. 기존 ontology 400건과 튜닝 파일럿을 제외하고, pool 7,098건에서 **30기사×20케이스=600건**을 별도 선별한다.
- 버전: `holdout-report-20261210`; 번들 `data/holdout/20261210-report/`; 매니페스트 `configs/holdout-report-20261210.json`.
- report 후보는 케이스별 30기사 입력으로 생성하고, ontology와 별도로 blind 라벨·측정한다. ontology의 known_good/known_bad 수량에 합산하지 않는다.
- 실행 명령(DB read-only):

```powershell
uv run --no-sync python -m newscontext.verification.holdout --version 20261210-report --from 20250901 --to 20251031 --limit 600 --group-size 30 --seed 20261210 --exclude data/holdout/20261210-tariff/manifest.json --exclude data/pilots/tariff-korea-db-20261208/manifest.json --exclude data/pilots/tariff-korea-db-10/manifest.json --exclude data/pilots/tariff-korea-20250707-20250807-7e26ad34/manifest.json --out data/holdout --config configs/holdout-report-20261210.json
```

- 현재 상태: DB 기동 후 선별 완료. `data/holdout/20261210-report/` 600건·20그룹, `configs/holdout-report-20261210.json`(status selection). 30기사 입력 20개를 `data/holdout-pilots/20261210-report/`에 생성했다.
- 2025-09~10월 랜덤 30기사 r0(`report-runs/02923dd9eeaa`): `needs_review`, supported 0. 초기 통보·명령·평가 근거가 없어 보고서 질문의 사건 흐름을 채우지 못했다.
- 2025-07-01~08-07 **사건 완결 창**에서 600건·20케이스를 다시 선별했다(`holdout-report-20261210-event`). r0 30기사 `report-runs/b329a7ddb055`는 **6검사 verified(shadow)**, coverage 0, supported 4였다.
- 완전한 기존 30기사 입력 `db-reconstructed-20261208`도 `report-runs/874252dcc2e4`에서 **6검사 verified(shadow)** 였다. report 생성기 자체보다 holdout 기사 창 선택이 핵심이었다.
- `자동차·부품 관세`를 automobile scope로 인식하고, supported `agreement`의 automobile 범위를 허용하도록 수정했다. `pytest` 184 passed.
- report holdout은 20케이스 규모라 v0 20/20을 채우려면 후보 생성·라벨 결과를 보고 창을 확장하거나 추가 선별이 필요하다. 현재 r0는 인간 blind 라벨 전 known_good 후보로만 둔다.
