import copy
import json

import pytest
from langchain_core.messages import AIMessage

from newscontext.report.contracts import (
    SLOTS, Issue, QuoteRow, Quotes, Row, Selection, SelectionRow, Source, Table,
)
from newscontext.report.orchestration import revise_report_table, run_report
from newscontext.report.render import render_report
from newscontext.report.search import retrieve_candidates, segment_sources
from newscontext.report.validation import (
    apply_patch, coverage_gaps, drop_unverified_optional_quotes, normalize_evidence_ids,
    normalize_generic_actors, normalize_observed_status, normalize_policy_scope,
    normalize_quote_span, normalize_required_actors, normalize_required_times,
    normalize_unknown_evidence, validate_table,
)
from newscontext.report.run import ReportCaller, load_sources, selection_to_table


SOURCES = (
    Source(source_id="before", url="https://example.org/before", list_date="20250801",
           content="장관은 다음달 발효될 예정이라고 말했다.\n장관은 협상을 긍정 평가했다.\n"),
    Source(source_id="after", url="https://example.org/after", list_date="20250807",
           content="7일 상호관세가 정식 시행됐다.\n이날 환율 종가는 1381.2원이다.\n"),
)


def empty_table():
    """합성 빈 근거표를 만든다. 입력: 없음. 출력: 자료 부족 상태의 고정 8행 Table."""
    return Table(rows=tuple(Row(row_id=key, status="insufficient", evidence_id=None,
                               policy_scope="unspecified", reason="합성 원문에 자료 부족") for key in SLOTS))


def changed(table, key, **updates):
    """지정 행만 바꾼다. 입력: table 원본, key 행 ID, updates 변경 필드. 출력: 새 Table."""
    return Table(rows=tuple(Row.model_validate(r.model_dump() | updates) if r.row_id == key else r
                            for r in table.rows))


def evidence():
    """합성 원문을 검색용으로 준비한다. 입력: 없음. 출력: (구간 사전, 항목별 후보 사전)."""
    segments = segment_sources(SOURCES)
    return segments, retrieve_candidates(segments)


def covered_table():
    """커버리지 최소 기준을 충족하는 합성 근거표를 만든다. 입력: 없음. 출력: 8행 Table."""
    segments, candidates = evidence()
    scheduled = next(k for k in candidates["scheduled"] if "예정" in segments[k].text)
    observed = next(k for k in candidates["observed"] if "시행" in segments[k].text)
    assessment = next(k for k in candidates["assessment_a"] if "평가" in segments[k].text)
    market = next(k for k in candidates["market"] if "환율" in segments[k].text)
    table = changed(empty_table(), "scheduled", status="partial", evidence_id=scheduled,
                    policy_scope="reciprocal", reason="시행 예정 보도")
    table = changed(table, "observed", status="supported", evidence_id=observed,
                    time_quote="7일", policy_scope="reciprocal", reason="시행 보도")
    table = changed(table, "assessment_a", status="supported", evidence_id=assessment,
                    actor_quote="장관", reason="긍정 평가 보도")
    return changed(table, "market", status="partial", evidence_id=market,
                   time_quote="이날", policy_scope="unspecified", reason="시장 수치")


def test_source_hash_span_and_candidate_followup():
    """입력: 합성 원문. 출력: 없음. 원문 구간·버전 ID·후속 후보 포함을 검증한다."""
    segments, candidates = evidence()
    by_id = {s.source_id: s for s in SOURCES}
    for item in segments.values():
        assert by_id[item.source_id].content[item.start:item.end] == item.text
    assert segments[candidates["observed"][0]].source_id == "after"
    assert any(s.source_id == "before" for k,s in segments.items() if k in candidates["observed"])
    altered = SOURCES[0].model_copy(update={"content": "다른 버전"})
    assert set(segment_sources((altered,))).isdisjoint(segment_sources((SOURCES[0],)))


def test_duplicate_source_rejected():
    """입력: 중복 합성 원문. 출력: 없음. 중복 ID 거부를 검증한다."""
    with pytest.raises(ValueError):
        segment_sources((SOURCES[0], SOURCES[0]))


def test_future_cannot_support_observed():
    """입력: 예정 보도를 고른 표. 출력: 없음. 실제 시행 근거로 채택하지 못하는지 검증한다."""
    segments, candidates = evidence()
    key = next(k for k,s in segments.items() if "예정" in s.text)
    table = changed(empty_table(), "observed", status="supported", evidence_id=key,
                    policy_scope="reciprocal", time_quote="다음달")
    assert "observed_support_requires_review" in {i.code for i in validate_table(table, segments, candidates)}


@pytest.mark.parametrize("updates,code", [
    ({"actor_quote": "없는 사람"}, "actor_not_in_context"),
    ({"time_quote": "2025년 8월 1일"}, "time_not_in_context"),
    ({"policy_scope": "other"}, "policy_scope_mismatch"),
    ({"evidence_id": "made-up"}, "unknown_or_outside_candidates"),
])
def test_unsupported_fields(updates, code):
    """입력: updates 잘못된 필드, code 기대 오류. 출력: 없음. 귀속·시점·범위·ID 오류를 검증한다."""
    segments, candidates = evidence()
    row = dict(status="supported", evidence_id=candidates["observed"][0],
               time_quote="7일", policy_scope="reciprocal") | updates
    table = changed(empty_table(), "observed", **row)
    assert code in {i.code for i in validate_table(table, segments, candidates)}


def test_article_level_quote_is_allowed_outside_segment_context():
    """입력: 다른 문단의 인용. 출력: 없음. 기사 단위 검증이 context 밖 인용을 허용하는지 확인한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="첫줄 인용.\n둘째.\n셋째.\n넷째.\n")
    segments = segment_sources((src,))
    eid = next(k for k, s in segments.items() if "셋째" in s.text)
    table = changed(empty_table(), "notice", status="supported", evidence_id=eid,
                    actor_quote="첫줄 인용.", policy_scope="reciprocal")
    candidates = {key: [] for key in SLOTS}
    candidates["notice"] = [eid]
    context_codes = {i.code for i in validate_table(table, segments, candidates)}
    article_codes = {i.code for i in validate_table(table, segments, candidates, {"s": src.content})}
    assert "actor_not_in_context" in context_codes
    assert not any(code.startswith("actor") for code in article_codes)


def test_drop_unverified_optional_quote():
    """입력: 필수 아닌 잘못된 인용. 출력: 없음. 선택 인용만 제거되는지 검증한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="첫줄 인용.\n둘째.\n셋째.\n넷째.\n")
    segments = segment_sources((src,))
    eid = next(k for k, s in segments.items() if "셋째" in s.text)
    articles = {"s": src.content}
    optional = changed(empty_table(), "scheduled", status="partial", evidence_id=eid,
                       actor_quote="없는 인용", policy_scope="reciprocal")
    cleaned = drop_unverified_optional_quotes(optional, segments, articles)
    row = next(r for r in cleaned.rows if r.row_id == "scheduled")
    assert row.actor_quote == "" and "선택 인용 제거" in row.reason
    required = changed(empty_table(), "notice", status="partial", evidence_id=eid,
                       actor_quote="없는 인용", policy_scope="reciprocal")
    kept = drop_unverified_optional_quotes(required, segments, articles)
    assert next(r for r in kept.rows if r.row_id == "notice").actor_quote == "없는 인용"


def test_policy_scope_and_generic_actor_are_downgraded():
    """입력: 근거에 없는 범위·일반명 발언자. 출력: 없음. partial/unspecified·근거 표현으로 낮추는지 검증한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="트럼프 대통령은 25% 관세를 통보했다.\n장관은 협상을 긍정 평가했다.\n이날 환율 종가는 1381.2원이다.\n")
    segments = segment_sources((src,))
    candidates = retrieve_candidates(segments)
    notice = next(k for k in candidates["notice"] if "통보" in segments[k].text)
    assessment = next(k for k in candidates["assessment_a"] if "평가" in segments[k].text)
    market = next(k for k in candidates["market"] if "환율" in segments[k].text)
    table = changed(empty_table(), "notice", status="supported", evidence_id=notice,
                    actor_quote="트럼프 대통령", policy_scope="reciprocal", reason="상호관세 통보")
    table = changed(table, "assessment_a", status="supported", evidence_id=assessment,
                    actor_quote="주요 외신", policy_scope="reciprocal", reason="평가 보도")
    table = changed(table, "market", status="supported", evidence_id=market,
                    time_quote="이날", policy_scope="automobile", reason="자동차 주가")
    normalized = normalize_generic_actors(normalize_policy_scope(table, segments), segments)
    rows = {row.row_id: row for row in normalized.rows}
    assert rows["notice"].status == "partial" and rows["notice"].policy_scope == "unspecified"
    assert "상호관세" not in rows["notice"].reason and "정책 범위 근거 미확인" in rows["notice"].reason
    assert rows["assessment_a"].status == "partial" and rows["assessment_a"].actor_quote == ""
    assert rows["market"].status == "supported" and rows["market"].policy_scope == "unspecified"
    assert validate_table(normalized, segments, candidates) == []


def test_automobile_scope_kept_when_evidence_has_dot_term():
    """입력: '자동차·부품 관세' 근거. 출력: 없음. automobile 지원이 유지되는지 검증한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="한미 협상으로 자동차·부품 관세가 25%에서 15%로 인하됐다.\n")
    segments = segment_sources((src,))
    eid = next(iter(segments))
    table = changed(empty_table(), "agreement", status="supported", evidence_id=eid,
                    policy_scope="automobile", reason="자동차 부품 관세 인하")
    candidates = {key: [] for key in SLOTS}
    candidates["agreement"] = [eid]
    normalized = normalize_policy_scope(table, segments)
    row = next(r for r in normalized.rows if r.row_id == "agreement")
    assert row.status == "supported" and row.policy_scope == "automobile"
    assert validate_table(normalized, segments, candidates) == []


def test_actor_quote_is_shortened_to_cited_segment():
    """입력: 구간 밖 전체 이름 인용. 출력: 없음. 구간 안 토큰으로 축약되는지 검증한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="■ 트럼프, 한국에 25% 상호관세 부과 통보:\n"
                         "도널드 트럼프 미국 대통령은 한국에 관세를 통보했다.\n")
    segments = segment_sources((src,))
    eid = next(k for k, item in segments.items() if "통보" in item.text)
    table = changed(empty_table(), "notice", status="supported", evidence_id=eid,
                    actor_quote="도널드 트럼프 미국 대통령", policy_scope="reciprocal",
                    reason="상호관세 통보")
    normalized = normalize_quote_span(table, segments)
    row = next(r for r in normalized.rows if r.row_id == "notice")
    assert row.actor_quote == "트럼프"
    candidates = {key: [] for key in SLOTS}
    candidates["notice"] = [eid]
    assert validate_table(normalized, segments, candidates) == []


def test_policy_scope_kept_when_evidence_has_term():
    """입력: 상호관세 표현이 있는 근거. 출력: 없음. 근거가 있는 범위 주장은 유지되는지 검증한다."""
    src = Source(source_id="grounded", url="https://example.org/grounded",
                 content="트럼프 대통령은 상호관세를 통보했다.\n")
    segments = segment_sources((src,))
    eid = next(iter(segments))
    table = changed(empty_table(), "notice", status="supported", evidence_id=eid,
                    actor_quote="트럼프 대통령", policy_scope="reciprocal", reason="상호관세 통보")
    candidates = {key: [] for key in SLOTS}
    candidates["notice"] = [eid]
    normalized = normalize_policy_scope(table, segments)
    row = next(r for r in normalized.rows if r.row_id == "notice")
    assert row.status == "supported" and row.policy_scope == "reciprocal"
    assert validate_table(normalized, segments, candidates) == []


def test_required_actor_and_time_pick_evidence_members():
    """입력: 쉼표로 합친 발언자·시점. 출력: 없음. 근거에 있는 단일 값만 남는지 검증한다."""
    src = Source(source_id="s", url="https://example.org/s",
                 content="31일 김용범 대통령실 비서실장은 협상 결과를 평가했다.\n"
                         "이날 현대차 주가는 4.48% 떨어졌다.\n")
    segments = segment_sources((src,))
    candidates = retrieve_candidates(segments)
    assessment = next(k for k in candidates["assessment_a"] if "평가" in segments[k].text)
    market = next(k for k in candidates["market"] if "주가" in segments[k].text)
    table = changed(empty_table(), "assessment_a", status="supported", evidence_id=assessment,
                    actor_quote="김용범 대통령실 비서실장, 다른 사람", reason="평가")
    table = changed(table, "market", status="supported", evidence_id=market,
                    time_quote="이날, 지난 23일", reason="시장")
    normalized = normalize_required_times(normalize_required_actors(table, segments), segments)
    rows = {row.row_id: row for row in normalized.rows}
    assert rows["assessment_a"].actor_quote == "김용범 대통령실 비서실장"
    assert rows["assessment_a"].status == "supported"
    assert rows["market"].time_quote == "이날"
    assert rows["market"].status == "supported"
    assert validate_table(normalized, segments, candidates) == []


def test_patch_preserves_other_rows_and_fields():
    """입력: 합성 표·부분 수정. 출력: 없음. 정상 값 보존·동일 값 허용·불법 변경 거부를 검증한다."""
    table = empty_table()
    issues = [Issue(row_id="notice", field="actor_quote", code="actor_required")]
    payload = {"changes": [{"row_id": "notice", "updates": {"actor_quote": "장관"}}]}
    updated = apply_patch(table, payload, issues)
    assert updated.rows[0].actor_quote == "장관"
    assert updated.rows[1:] == table.rows[1:]
    echoed = {"changes": [{"row_id": "notice", "updates": {
        "actor_quote": "장관", "evidence_id": None, "time_quote": ""}}]}
    assert apply_patch(table, echoed, issues) == updated
    for illegal in [
        {"changes": [{"row_id": "order", "updates": {"actor_quote": "장관"}}]},
        {"changes": [{"row_id": "notice", "updates": {"unknown_field": "x"}}]},
        {"changes": [{"row_id": "notice", "updates": {"row_id": "order"}}]},
    ]:
        with pytest.raises(ValueError):
            apply_patch(table, illegal, issues)


def test_graph_repairs_only_bad_row_and_does_not_approve():
    """입력: 합성 생성 함수. 출력: 없음. 오류 행 수정 후 검토 대기로 종료하는지 검증한다."""
    initial = changed(covered_table(), "observed", policy_scope="other")
    calls = []
    def generate(request):
        """테스트 응답을 만든다. 입력: request 생성/수정 요청. 출력: 합성 근거표 또는 부분 수정 사전."""
        calls.append(request["mode"])
        if request["mode"] == "extract":
            return initial.model_dump()
        return {"changes": [{"row_id": "observed", "updates": {"policy_scope": "reciprocal"}}]}
    result = run_report(generate, SOURCES)
    assert calls == ["extract", "patch"]
    assert result["state"]["status"] == "awaiting_verification"
    assert result["state"]["history"][0]["table"]["rows"][0] == result["state"]["table"]["rows"][0]
    markdown = render_report(result, SOURCES)
    assert "정식 시행됐다" in markdown and "의미 지지는 미검증" in markdown


def test_no_change_and_regression_stop_early():
    """입력: 무변경·다른 행 수정 응답. 출력: 없음. 조기 차단과 기존 표 보존을 검증한다."""
    segments, candidates = evidence()
    observed = next(k for k in candidates["observed"] if "시행" in segments[k].text)
    table = changed(empty_table(), "observed", status="supported", evidence_id=observed,
                    time_quote="7일", policy_scope="other")
    result = run_report(lambda r: table.model_dump() if r["mode"] == "extract" else {"changes": []}, SOURCES)
    assert result["state"]["attempt"] == 2 and result["state"]["status"] == "blocked"
    def malicious(request):
        """테스트 응답을 만든다. 입력: request 생성/수정 요청. 출력: 합성 근거표 또는 부분 수정 사전."""
        if request["mode"] == "extract":
            return table.model_dump()
        return {"changes": [{"row_id": "agreement", "updates": {"reason": "다른 행 변경"}}]}
    result = run_report(malicious, SOURCES)
    assert result["state"]["status"] == "blocked"
    assert result["state"]["table"] == table.model_dump(mode="json")


def test_invalid_output_is_bounded_and_missing_table_renders():
    """입력: 빈 모델 응답. 출력: 없음. 반복 상한과 생성 실패 표시를 검증한다."""
    calls = []
    def bad(request):
        """테스트 응답을 만든다. 입력: request 생성/수정 요청. 출력: 합성 근거표 또는 부분 수정 사전."""
        calls.append(1)
        return {}
    result = run_report(bad, SOURCES, max_attempts=3)
    assert len(calls) == 2 and result["state"]["status"] == "blocked"
    assert "근거표 생성 실패" in render_report(result, SOURCES)


def test_schema_failure_returns_actionable_field_path():
    """입력: 잘못된 행 ID 응답. 출력: 없음. 필드 경로 피드백 후 재생성을 검증한다."""
    requests = []
    def model(request):
        """테스트 응답을 만든다. 입력: request 생성/수정 요청. 출력: 합성 근거표 또는 부분 수정 사전."""
        requests.append(request)
        if len(requests) == 1:
            payload = empty_table().model_dump()
            payload["rows"] = list(payload["rows"])
            payload["rows"][0]["row_id"] = "evidence-id-instead-of-slot"
            return payload
        return covered_table().model_dump()
    result = run_report(model, SOURCES)
    assert "rows.0.row_id:literal_error" in requests[1]["issues"][0]["code"]
    assert len(requests[1]["row_template"]) == 8
    assert result["state"]["status"] == "awaiting_verification"


def test_coverage_gate_requires_supported_and_core_slots():
    """입력: 빈 표와 충족 표. 출력: 없음. 커버리지 게이트 판정을 검증한다."""
    segments, candidates = evidence()
    articles = {s.source_id: s.content for s in SOURCES}
    assert validate_table(covered_table(), segments, candidates, articles) == []
    assert coverage_gaps(covered_table()) == []
    assert coverage_gaps(empty_table())

    result = run_report(lambda request: empty_table().model_dump(), SOURCES)
    assert result["state"]["status"] == "needs_review"
    assert result["state"]["coverage"]


def test_coverage_failure_ends_needs_review():
    """입력: 빈 표. 출력: 없음. 커버리지 미달은 needs_review로 종료됨을 검증한다."""
    result = run_report(lambda request: empty_table().model_dump(), SOURCES)
    assert result["state"]["status"] == "needs_review"
    assert "review_request" not in result["state"]


def test_loader_rejects_duplicate_and_hash_mismatch(tmp_path):
    """입력: tmp_path 임시 폴더. 출력: 없음. 중복 ID와 파일 해시 불일치 거부를 검증한다."""
    path = tmp_path / "sources.json"
    item = dict(source_id="same", url="https://example.org", content="합성 본문")
    path.write_text(json.dumps({"sources": [item, item]}), encoding="utf-8")
    with pytest.raises(ValueError, match="hash"):
        load_sources(path, "invalid")
    with pytest.raises(ValueError, match="duplicate"):
        load_sources(path)


def test_caller_reserves_before_io_and_caps_calls(tmp_path):
    """입력: tmp_path 임시 폴더. 출력: 없음. 호출 전 예약 저장·호출/토큰 상한을 검증한다."""
    class Model:
        """모델 호출 테스트 대역. 입력: 테스트 요청. 출력: 정해진 응답 또는 의도한 예외."""
        calls = 0
        def invoke(self, messages):
            """합성 모델을 호출한다. 입력: messages 메시지 목록. 출력: 모의 응답 또는 테스트용 예외."""
            assert json.loads((tmp_path/"calls.json").read_text())[0]["status"] == "reserved"
            self.calls += 1
            return AIMessage(content='{}')
    model = Model()
    caller = ReportCaller(model, tmp_path, "합성", max_calls=1)
    request = {"mode": "extract"}
    assert caller(request) == {}
    with pytest.raises(ValueError, match="budget"):
        caller(request)
    assert model.calls == 1
    caller = ReportCaller(model, tmp_path, "합성", token_budget=1)
    with pytest.raises(ValueError, match="budget"):
        caller(request)
    assert model.calls == 1


def test_historical_dates_are_not_fabricated():
    """입력: 합성 실행 결과. 출력: 없음. 시간 미검증 안내와 렌더링의 입력 불변을 검증한다."""
    result = run_report(lambda r: empty_table().model_dump(), SOURCES)
    snapshot = copy.deepcopy(result)
    report = render_report(result, SOURCES)
    assert "당시 버전 가용시각" in report
    assert result == snapshot


def test_third_attempt_budget_is_enforced_even_while_improving():
    """입력: 단계적으로 개선하는 응답. 출력: 없음. 개선 중에도 3회 상한을 지키는지 검증한다."""
    _, candidates = evidence()
    table = changed(empty_table(), "assessment_a", status="partial",
                    evidence_id=candidates["assessment_a"][0], actor_quote="장관")
    table = changed(table, "assessment_b", status="partial",
                    evidence_id=candidates["assessment_b"][0], actor_quote="장관")
    table = changed(table, "scheduled", status="partial",
                    evidence_id=candidates["scheduled"][0], policy_scope="other")
    table = changed(table, "observed", status="partial",
                    evidence_id=candidates["observed"][0], policy_scope="other")
    requests = []
    def generate(request):
        """테스트 응답을 만든다. 입력: request 생성/수정 요청. 출력: 합성 근거표 또는 부분 수정 사전."""
        requests.append(request["mode"])
        if len(requests) == 1:
            return table.model_dump()
        if len(requests) == 2:
            return {"changes": [{"row_id": "assessment_b", "updates": {
                "status": "insufficient", "evidence_id": None, "actor_quote": "",
                "time_quote": "", "reason": "자료 부족"}}]}
        return {"changes": [{"row_id": "scheduled", "updates": {"policy_scope": "reciprocal"}}]}
    result = run_report(generate, SOURCES, max_attempts=3)
    assert len(requests) == 3
    assert result["state"]["status"] in {"blocked", "needs_review"}
    assert [len(h["issues"]) for h in result["state"]["history"]] == [3, 2, 1]


def test_same_actor_and_insufficient_claim_are_flagged():
    """입력: 동일 발언자·자료 부족과 주장이 섞인 표. 출력: 없음. 두 오류 탐지를 검증한다."""
    segments, candidates = evidence()
    key = candidates["assessment_a"][0]
    table = empty_table()
    for slot in ["assessment_a", "assessment_b"]:
        table = changed(table, slot, status="partial", evidence_id=key, actor_quote="장관")
    assert "distinct_actor_required" in {i.code for i in validate_table(table, segments, candidates)}
    table = changed(empty_table(), "notice", actor_quote="장관")
    assert "insufficient_with_claim" in {i.code for i in validate_table(table, segments, candidates)}


def test_caller_strips_json_code_fence(tmp_path):
    """입력: 코드펜스로 감싼 응답. 출력: 없음. 펜스를 벗겨 JSON을 파싱하는지 검증한다."""
    class Fenced:
        """모델 호출 테스트 대역. 입력: 테스트 요청. 출력: 펜스로 감싼 JSON."""
        def invoke(self, messages):
            """합성 모델을 호출한다. 입력: messages 메시지 목록. 출력: 코드펜스 JSON 응답."""
            return AIMessage(content='```json\n{"ok": true}\n```')
    caller = ReportCaller(Fenced(), tmp_path, "합성", max_calls=1)
    assert caller({"mode": "patch"}) == {"ok": True}


def test_caller_two_stage_builds_table(tmp_path):
    """입력: 선택·인용 두 응답. 출력: 없음. 2단계 호출이 8행 Table로 합쳐지는지 검증한다."""
    def selection():
        """합성 선택 응답을 만든다. 입력: 없음. 출력: 자료 부족 8행 Selection JSON."""
        rows = tuple(SelectionRow(row_id=key, status="insufficient", evidence_id=None,
                                  policy_scope="unspecified", reason="합성 자료 부족") for key in SLOTS)
        return Selection(rows=rows).model_dump_json()

    def quotes():
        """합성 인용 응답을 만든다. 입력: 없음. 출력: 빈 인용 8행 Quotes JSON."""
        rows = tuple(QuoteRow(row_id=key) for key in SLOTS)
        return Quotes(rows=rows).model_dump_json()

    seen = []
    class Model:
        """2단계 모델 테스트 대역. 입력: 테스트 요청. 출력: 선택 후 인용 JSON."""
        calls = 0
        def invoke(self, messages):
            """합성 모델을 호출한다. 입력: messages 메시지 목록. 출력: 선택/인용 응답."""
            seen.append(messages[1].content)
            self.calls += 1
            return AIMessage(content=selection() if self.calls == 1 else quotes())

    caller = ReportCaller(Model(), tmp_path, "합성", max_calls=2)
    result = caller({"mode": "extract", "candidates": {"notice": ["e1"]},
                     "evidence": {"e1": {"source_id": "s", "text": "후보 원문 표식",
                                         "context": "후보 문맥 표식"}}})
    assert "후보 원문 표식" in seen[0]
    assert "후보 문맥 표식" in seen[0]
    assert len(result["rows"]) == 8
    assert {row["status"] for row in result["rows"]} == {"insufficient"}


def test_caller_uses_structured_output(tmp_path):
    """입력: 구조화 출력 모델. 출력: 없음. with_structured_output 경로가 Table로 합쳐지는지 검증한다."""
    class Structured:
        """구조화 출력 모델 테스트 대역. 입력: 스키마. 출력: 선택/인용 파싱 결과."""
        def with_structured_output(self, schema, include_raw=False):
            """스키마 러너를 만든다. 입력: schema Pydantic 모델, include_raw 원문 포함. 출력: invoke 가능한 러너."""
            assert include_raw is True
            class Runner:
                """스키마별 합성 응답 러너. 입력: messages. 출력: raw·parsed·오류 사전."""
                def invoke(self, messages):
                    """합성 구조화 응답을 만든다. 입력: messages 메시지 목록. 출력: include_raw 결과 사전."""
                    if schema.__name__ == "Selection":
                        rows = tuple(SelectionRow(row_id=key, status="insufficient", evidence_id=None,
                                                  policy_scope="unspecified", reason="합성") for key in SLOTS)
                    else:
                        rows = tuple(QuoteRow(row_id=key) for key in SLOTS)
                    return {"raw": AIMessage(content="{}"), "parsed": schema(rows=rows), "parsing_error": None}
            return Runner()
    caller = ReportCaller(Structured(), tmp_path, "합성", max_calls=2, structured=True)
    result = caller({"mode": "extract", "candidates": {}, "evidence": {}})
    assert len(result["rows"]) == 8
    assert {row["status"] for row in result["rows"]} == {"insufficient"}


def test_model_error_never_logs_error_body(tmp_path):
    """입력: tmp_path 임시 폴더. 출력: 없음. 예외 본문의 민감값이 로그에 남지 않는지 검증한다."""
    class Broken:
        """모델 호출 테스트 대역. 입력: 테스트 요청. 출력: 정해진 응답 또는 의도한 예외."""
        def invoke(self, messages):
            """합성 모델을 호출한다. 입력: messages 메시지 목록. 출력: 모의 응답 또는 테스트용 예외."""
            raise RuntimeError("synthetic-secret-must-not-be-logged")
    caller = ReportCaller(Broken(), tmp_path, "합성")
    with pytest.raises(RuntimeError):
        caller({"mode": "extract"})
    log = (tmp_path/"calls.json").read_text()
    assert "synthetic-secret" not in log and "failed_or_unknown" in log


def test_request_time_limit_is_checked_before_model_call(tmp_path):
    """입력: tmp_path 임시 폴더·주입 시계. 출력: 없음. 시간 초과 시 호출 전 중단을 검증한다."""
    class Never:
        """모델 호출 테스트 대역. 입력: 테스트 요청. 출력: 정해진 응답 또는 의도한 예외."""
        def invoke(self, messages):
            """합성 모델을 호출한다. 입력: messages 메시지 목록. 출력: 모의 응답 또는 테스트용 예외."""
            raise AssertionError("호출되면 안 됨")
    times = iter([0, 181])
    caller = ReportCaller(Never(), tmp_path, "합성", clock=lambda: next(times))
    with pytest.raises(ValueError, match="budget"):
        caller({"mode": "extract"})


def test_selection_to_table_accepts_partial_quotes():
    """입력: 8행 선택과 일부 인용. 출력: 없음. 빠진 인용은 빈 문자열로 채우는지 검증한다."""
    rows = tuple(SelectionRow(row_id=key, status="partial", evidence_id="e",
                              policy_scope="reciprocal", reason="합성") for key in SLOTS)
    quotes = Quotes(rows=(QuoteRow(row_id="notice", actor_quote="합성 인용"),))
    table = selection_to_table(Selection(rows=rows), quotes)
    by_row = {row.row_id: row for row in table.rows}
    assert len(table.rows) == 8
    assert by_row["notice"].actor_quote == "합성 인용"
    assert by_row["agreement"].actor_quote == ""


def test_structured_response_is_recorded_when_text_empty(tmp_path):
    """입력: 본문이 빈 구조화 응답. 출력: 없음. 파싱 결과를 response 파일에 남기는지 검증한다."""
    class Model:
        """구조화 응답 대역. 입력: schema. 출력: 빈 본문과 파싱 결과."""
        def with_structured_output(self, schema, include_raw=False, **kwargs):
            """러너를 만든다. 입력: schema·include_raw·kwargs. 출력: invoke 가능한 러너."""
            class Runner:
                """빈 본문 구조화 응답 러너. 입력: messages. 출력: include_raw 결과 사전."""
                def invoke(self, messages):
                    """파싱 결과를 돌려준다. 입력: messages. 출력: raw·parsed·오류 사전."""
                    return {"raw": AIMessage(content=""), "parsed": {"rows": []}, "parsing_error": None}
            return Runner()
    caller = ReportCaller(Model(), tmp_path, "합성", max_calls=1, structured=True)
    assert caller({"mode": "patch"}) == {"rows": []}
    assert '"rows": []' in (tmp_path / "response-1.private.txt").read_text(encoding="utf-8")


def test_normalize_evidence_ids_repairs_unique_prefix():
    """입력: 마지막 글자가 빠진 근거 ID. 출력: 없음. 같은 행 후보로만 보정하는지 검증한다."""
    segments, candidates = evidence()
    key = candidates["observed"][0]
    table = changed(empty_table(), "observed", status="supported", evidence_id=key[:-1],
                    time_quote="7일", policy_scope="reciprocal")
    fixed = normalize_evidence_ids(table, candidates)
    row = next(item for item in fixed.rows if item.row_id == "observed")
    assert row.evidence_id == key
    assert "근거 ID 보정" in row.reason


def test_conditional_or_worry_cannot_support_observed():
    """입력: '발효 시 우려' 전망 원문. 출력: 없음. 실제 시행으로 통과하지 않는지 검증한다."""
    sources = (Source(source_id="forecast", url="https://example.org/forecast",
                      content="상호관세 발효 시 한국 경제에 직격탄이 될 것이라는 우려가 제기됐다.\n"),)
    segments = segment_sources(sources)
    candidates = retrieve_candidates(segments)
    key = next(iter(segments))
    table = changed(empty_table(), "observed", status="supported", evidence_id=key,
                    time_quote="", policy_scope="reciprocal")
    assert "observed_support_requires_review" in {
        issue.code for issue in validate_table(table, segments, candidates)}


def test_partial_observed_forecast_is_not_program_blocked():
    """입력: 전망 observed partial. 출력: 없음. supported가 아니면 program 차단하지 않는지 검증한다."""
    sources = (Source(source_id="forecast-partial", url="https://example.org/forecast-partial",
                      content="상호관세 발효 시 우려가 제기됐다.\n"),)
    segments = segment_sources(sources)
    candidates = retrieve_candidates(segments)
    key = next(iter(segments))
    table = changed(empty_table(), "observed", status="partial", evidence_id=key,
                    time_quote="", policy_scope="reciprocal")
    codes = {issue.code for issue in validate_table(table, segments, candidates)}
    assert "observed_support_requires_review" not in codes


def test_normalize_observed_status_downgrades_forecast():
    """입력: 전망 observed supported. 출력: 없음. partial로 낮추는지 검증한다."""
    sources = (Source(source_id="forecast", url="https://example.org/forecast",
                      content="상호관세 발효 시 우려가 제기됐다.\n"),)
    segments = segment_sources(sources)
    key = next(iter(segments))
    table = changed(empty_table(), "observed", status="supported", evidence_id=key,
                    time_quote="", policy_scope="reciprocal")
    fixed = normalize_observed_status(table, segments)
    row = next(item for item in fixed.rows if item.row_id == "observed")
    assert row.status == "partial"
    assert "전망/예정" in row.reason


def test_normalize_required_actors_clears_invalid_actor():
    """입력: 원문에 없는 발언자 assessment. 출력: 없음. insufficient로 낮추는지 검증한다."""
    segments, candidates = evidence()
    key = candidates["assessment_a"][0]
    articles = {source.source_id: source.content for source in SOURCES}
    table = changed(empty_table(), "assessment_a", status="partial", evidence_id=key,
                    actor_quote="없는 사람", policy_scope="unspecified")
    fixed = normalize_required_actors(table, segments, articles)
    row = next(item for item in fixed.rows if item.row_id == "assessment_a")
    assert row.status == "insufficient"
    assert row.evidence_id is None and row.actor_quote == ""
    assert "발언자 인용 미확인" in row.reason


def test_revise_report_table_applies_findings():
    """입력: 검증 findings와 이전 표. 출력: 없음. revise 모드와 재검증 상태를 확인한다."""
    previous = {"state": {"attempt": 1, "table": covered_table().model_dump(), "issues": [],
                          "history": [], "status": "awaiting_verification", "coverage": []},
                "limitations": [], "input_hash": "x"}
    seen = []
    def generate(request):
        """수정 요청을 확인한다. 입력: request. 출력: 충족 근거표."""
        seen.append(request["mode"])
        assert request["findings"] == ["modality: FAIL"]
        return covered_table().model_dump()
    result = revise_report_table(generate, SOURCES, previous, ["modality: FAIL"])
    assert seen == ["revise"]
    assert result["state"]["status"] == "awaiting_verification"
    assert result["state"]["attempt"] == 2


def test_normalize_unknown_evidence_lowers_row():
    """입력: 같은 행 후보 밖 evidence ID. 출력: 없음. insufficient로 낮추는지 검증한다."""
    segments, candidates = evidence()
    table = changed(empty_table(), "assessment_b", status="supported",
                    evidence_id="made-up", actor_quote="장관")
    fixed = normalize_unknown_evidence(table, candidates)
    row = next(item for item in fixed.rows if item.row_id == "assessment_b")
    assert row.status == "insufficient"
    assert row.evidence_id is None and row.actor_quote == ""
    assert "근거 후보 밖" in row.reason
