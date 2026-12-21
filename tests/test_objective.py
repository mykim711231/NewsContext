"""객관적 결함 규칙의 오프라인 단위 테스트. DB·LLM을 쓰지 않는다."""
from newscontext.verification.objective import objective_label, objective_violations


def _proposal():
    """검사 가능한 합성 후보를 만든다. 입력: 없음. 출력: proposal 사전."""
    return {
        "types": [{"name": "A", "examples": [{"excerpt_id": "e1"}]},
                  {"name": "B", "examples": [{"excerpt_id": "e2"}]}],
        "relations": [{"name": "r1", "source_type": "A", "target_type": "B",
                       "examples": [{"excerpt_id": "e1"}]}],
    }


def test_no_violation_is_good():
    """입력: 정상 후보. 출력: 없음. 위반 없음과 known_good를 확인한다."""
    violations = objective_violations(_proposal(), {"e1": "관세 협상", "e2": "관세 시행"})
    assert violations == []
    assert objective_label(violations) == "known_good"


def test_dangling_type_is_bad():
    """입력: 선언되지 않은 target 타입. 출력: 없음. dangling_type을 확인한다."""
    proposal = _proposal()
    proposal["relations"][0]["target_type"] = "Z"
    assert "dangling_type" in objective_violations(proposal, {"e1": "관세", "e2": "관세"})


def test_invalid_excerpt_is_bad():
    """입력: 존재하지 않는 excerpt_id. 출력: 없음. invalid_excerpt를 확인한다."""
    proposal = _proposal()
    proposal["types"][0]["examples"] = [{"excerpt_id": "missing"}]
    assert "invalid_excerpt" in objective_violations(proposal, {"e1": "관세", "e2": "관세"})


def test_scope_keyword_is_bad():
    """입력: 범위 밖 키워드가 있는 예시. 출력: 없음. scope 위반을 확인한다."""
    proposal = _proposal()
    violations = objective_violations(proposal, {"e1": "온플법 개입", "e2": "관세"})
    assert "scope" in violations
    assert objective_label(violations) == "known_bad"


def test_duplicate_names_are_bad():
    """입력: 중복 타입·관계 이름. 출력: 없음. duplicate 코드를 확인한다."""
    proposal = _proposal()
    proposal["types"].append({"name": "A", "examples": [{"excerpt_id": "e2"}]})
    proposal["relations"].append({"name": "r1", "source_type": "A", "target_type": "B",
                                  "examples": [{"excerpt_id": "e2"}]})
    violations = objective_violations(proposal, {"e1": "관세", "e2": "관세"})
    assert "duplicate_type" in violations and "duplicate_relation" in violations
