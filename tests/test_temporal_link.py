import pytest

from newscontext.temporal_link_contracts import LinkInput, LinkProof
from newscontext.temporal_link_orchestration import run_link_probe
from newscontext.temporal_link_search import has_policy, sentence_spans
from newscontext.temporal_link_validation import propose_previous_link, validate_link


POLICY = "3단계 스트레스 DSR"
TEXT = "지난 5일 도입된 3단계 스트레스 DSR이 대출에 영향을 준다. 최근 3단계 스트레스 DSR이 시행되며 적용 범위가 확대됐다."


def basis(text=TEXT):
    """합성 입력을 만든다. 입력: text 문단. 출력: 변경 불가 LinkInput."""
    return LinkInput(candidate_id="synthetic", source_id="source", evidence_id="segment",
                     version_hash="a"*64, source_start=100, text=text)


def test_same_policy_link_preserves_spans_and_date_precision():
    """입력: 인접한 동일 정책 문장. 출력: 없음. 날짜·문장 위치·원문 불변을 확인한다."""
    item = basis()
    proof, errors = propose_previous_link(item, POLICY, "implemented")
    assert not errors and proof.time_span.text == "5일"
    assert validate_link(proof, item) == []
    for span in [proof.reference, proof.target, proof.time_span]:
        assert item.text[span.start:span.end] == span.text
    assert item.text == TEXT and proof.basis.source_start == 100


@pytest.mark.parametrize("text,anchor", [
    ("지난 5일 도입된 2단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일 도입된 13단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일 도입된 2단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", "스트레스 DSR"),
    ("수도권은 지난 5일 도입된 3단계 스트레스 DSR을 쓴다. 지방은 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("비 수도권은 지난 5일 도입된 3단계 스트레스 DSR을 쓴다. 수도권은 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일부터 도입할 예정인 3단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일 도입된 3단계 스트레스 DSR은 유예됐다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일 도입된 3단계 스트레스 DSR은 없다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("지난 5일 발표한 3단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("5일 발표 후 7일 도입된 3단계 스트레스 DSR이다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    ("5일 도입된 3단계 스트레스 DSR이다. 시장이 올랐다. 3단계 스트레스 DSR이 시행됐다.", POLICY),
    (TEXT, "DSR"),
])
def test_unsafe_previous_date_is_not_linked(text, anchor):
    """입력: 다른 정책·범위·조건·여러 날짜 등 반례. 출력: 없음. 날짜 자동 전파를 차단한다."""
    proof, errors = propose_previous_link(basis(text), anchor, "implemented")
    assert proof is None and errors


def test_parent_stage_and_versions_are_not_overwritten():
    """입력: 예정 상태·다른 버전 근거. 출력: 없음. 기존 상태와 버전 경계를 유지한다."""
    item = basis()
    assert propose_previous_link(item, POLICY, "scheduled")[0] is None
    proof, _ = propose_previous_link(item, POLICY, "implemented")
    changed = LinkProof.model_validate(proof.model_dump() | {
        "basis": item.model_dump() | {"version_hash": "b"*64}})
    assert validate_link(changed, item) == ["source_or_version_mismatch"]


def test_whitespace_and_decimal_sentence_boundaries():
    """입력: 공백 차이·소수점. 출력: 없음. 별칭 병합 없이 이름과 문장 위치를 보존한다."""
    assert has_policy("최근 3단계스트레스DSR이 시행됐다.", POLICY)
    assert not has_policy("13단계 스트레스 DSR이 시행됐다.", POLICY)
    sentences = sentence_spans("금리는 3.25%다. 다음 문장이다.")
    assert len(sentences) == 2 and "3.25%" in sentences[0].text


@pytest.mark.parametrize("relation,expected", [("same_effective_event", "awaiting_human_review"),
                                               ("different_event", "blocked"), ("uncertain", "blocked")])
def test_relation_is_separate_and_never_auto_approved(relation, expected):
    """입력: 같은 이름의 사건 관계 판단. 출력: 없음. 이름만으로 날짜를 확정하지 않는지 검증한다."""
    calls = []
    def generate(step, request):
        """작은 판단을 모의한다. 입력: step/request. 출력: 정책명 또는 관계 JSON."""
        calls.append(step)
        if step == "policy_anchor":
            return {"policy_quote": POLICY}
        assert "target" in request and "time_span" not in request
        return {"relation": relation}
    result = run_link_probe(generate, basis(), "implemented")
    assert calls == ["policy_anchor", "event_relation"]
    assert result["status"] == expected and result["proof"]["time_span"]["text"] == "5일"


def test_failed_anchor_stops_before_relation_call():
    """입력: 다른 정책명. 출력: 없음. 구조 검사 실패 시 추가 모델 호출이 없는지 검증한다."""
    calls = []
    def generate(step, request):
        """없는 정책을 반환한다. 입력: step/request. 출력: 잘못된 정책명 JSON."""
        calls.append(step)
        return {"policy_quote": "없는 이름의 다른 정책"}
    result = run_link_probe(generate, basis(), "implemented")
    assert calls == ["policy_anchor"] and result["status"] == "blocked"


def test_not_implemented_parent_never_calls_model():
    """입력: 예정 상태. 출력: 없음. 원래 상태를 시행으로 승격하거나 모델을 호출하지 않는다."""
    def never(step, request):
        """호출을 금지한다. 입력: step/request. 출력: AssertionError."""
        raise AssertionError("unexpected model call")
    assert run_link_probe(never, basis(), "scheduled")["status"] == "blocked"


def test_stage_whitespace_does_not_create_false_conflict():
    """입력: 단계 번호의 공백 차이. 출력: 없음. 같은 명시적 단계를 별개로 오인하지 않는다."""
    text = "5일 도입된 3 단계 스트레스 DSR이다. 3단계스트레스DSR이 시행됐다."
    proof, errors = propose_previous_link(basis(text), POLICY, "implemented")
    assert not errors and proof.time_span.text == "5일"
