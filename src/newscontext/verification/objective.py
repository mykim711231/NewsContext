"""규칙으로 판정 가능한 객관적 온톨로지 결함 검사와 holdout 라벨 생성.

LLM 호출 없이 후보의 구조·참조·범위 위반만 검사한다. 주관적 의미 품질은 다루지 않는다.
"""
import argparse
import json
from pathlib import Path

from newscontext.com.evidence import article_excerpts

SCOPE_KEYWORDS = ("온플법", "온라인플랫폼", "원전", "비자", "인도네시아", "필리핀")


def objective_violations(proposal: dict, excerpt_texts: dict[str, str],
                          scope_keywords=SCOPE_KEYWORDS) -> list[str]:
    """후보에서 규칙으로 확인 가능한 결함 코드를 찾는다.

    입력: proposal 온톨로지 후보, excerpt_texts excerpt_id→원문 구간, scope_keywords 범위 밖 표지.
    출력: 정렬한 위반 코드 목록(없으면 빈 목록).
    검사: 중복 이름, 선언되지 않은 관계 타입, 존재하지 않는 excerpt_id, 범위 밖 예시.
    """
    types = proposal.get("types") or []
    relations = proposal.get("relations") or []
    violations: list[str] = []
    type_names = [item.get("name") for item in types]
    relation_names = [item.get("name") for item in relations]
    if len(type_names) != len(set(type_names)):
        violations.append("duplicate_type")
    if len(relation_names) != len(set(relation_names)):
        violations.append("duplicate_relation")
    declared = set(type_names)
    for relation in relations:
        for side in ("source_type", "target_type"):
            value = relation.get(side)
            if not value or value not in declared:
                violations.append("dangling_type")
                break
    for item in types + relations:
        for example in item.get("examples") or []:
            excerpt_id = example.get("excerpt_id")
            if not excerpt_id or excerpt_id not in excerpt_texts:
                violations.append("invalid_excerpt")
                continue
            if any(word in excerpt_texts[excerpt_id] for word in scope_keywords):
                violations.append("scope")
    return sorted(set(violations))


def objective_label(violations: list[str]) -> str:
    """위반 목록을 known_bad/known_good로 바꾼다.

    입력: objective_violations 결과. 출력: 위반이 있으면 known_bad, 없으면 known_good.
    known_good는 '객관적 위반 없음'이며 의미 품질 보장이 아니다.
    """
    return "known_bad" if violations else "known_good"


def case_proposal_and_excerpts(case: dict) -> tuple[dict, dict[str, str]]:
    """케이스에서 후보와 excerpt_id→원문 구간을 읽는다.

    입력: case(path·pilot_dir). 출력: (proposal, excerpt_texts).
    파일·해시 오류는 전파하며, 원문은 반환 값에만 담고 저장하지 않는다.
    """
    proposal = json.loads((Path(case["path"]) / "result.json").read_text(encoding="utf-8")).get("proposal") or {}
    rows = json.loads((Path(case["pilot_dir"]) / "articles.private.json").read_text(encoding="utf-8"))
    excerpt_texts = {}
    for row in rows:
        key = f"{row['oid']}/{row['article_id']}"
        for excerpt in article_excerpts(key, row["content"]):
            excerpt_texts[excerpt["excerpt_id"]] = excerpt["text"]
    return proposal, excerpt_texts


def main() -> None:
    """config의 케이스에 객관적 규칙 라벨을 붙여 holdout 매니페스트를 만든다.

    입력: --config 기존 holdout, --out-config Git 매니페스트, --out-details 비공개 상세.
    출력: 반환값 없이 두 JSON을 쓰고 라벨 분포를 출력한다.
    기사 원문·제목은 Git 매니페스트에 쓰지 않는다.
    """
    parser = argparse.ArgumentParser(description="객관적 결함 holdout 라벨 생성")
    parser.add_argument("--config", type=Path, default=Path("configs/holdout-20261210.json"))
    parser.add_argument("--out-config", type=Path, default=Path("configs/holdout-objective-20261211.json"))
    parser.add_argument("--out-details", type=Path, default=Path("data/holdout/labeling/objective-27.json"))
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    cases, details = [], {}
    for case in config["cases"]:
        proposal, excerpt_texts = case_proposal_and_excerpts(case)
        violations = objective_violations(proposal, excerpt_texts)
        expected = objective_label(violations)
        manifest = json.loads((Path(case["pilot_dir"]) / "manifest.json").read_text(encoding="utf-8"))
        cases.append({
            "case_id": case["case_id"], "target_kind": "ontology", "expected": expected,
            "source": "db", "pilot_dir": case["pilot_dir"], "path": case["path"],
            "articles": manifest["articles"], "labeler": "objective-rules-v1",
            "reason": ",".join(violations) or "no_objective_violation",
        })
        details[case["case_id"]] = {"violations": violations, "expected": expected}

    out_config = {
        "version": "holdout-objective-20261211",
        "status": "objective-labeled",
        "rubric_version": "objective-rules-v1",
        "scope_keywords": list(SCOPE_KEYWORDS),
        "note": ("규칙으로 확인 가능한 결함만 라벨링했다. known_good는 '객관적 위반 없음'이며 "
                 "의미 품질 보장이 아니다. activation에는 별도 독립 평가가 필요하다."),
        "cases": cases,
    }
    args.out_config.write_text(json.dumps(out_config, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out_details.parent.mkdir(parents=True, exist_ok=True)
    args.out_details.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    bad = sum(1 for case in cases if case["expected"] == "known_bad")
    print("cases", len(cases), "known_bad", bad, "known_good", len(cases) - bad, flush=True)
    print("out", args.out_config.resolve(), flush=True)


if __name__ == "__main__":
    main()
