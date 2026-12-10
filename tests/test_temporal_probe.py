import pytest

from newscontext.report.contracts import Source
from newscontext.report.search import segment_sources
from newscontext.temporal.probe import (
    Candidate, StageRow, Stages, TimeRow, Times, check_stages, check_times,
    run_probe, select_candidates, time_options,
)


def candidate(text="6월 3일 상호관세가 정식 시행됐다."):
    """합성 문맥을 만든다. 입력: text 원문. 출력: c0 후보."""
    segments = segment_sources((Source(source_id="synthetic", url="https://example.org", content=text),))
    return Candidate(candidate_id="c0", segment=next(iter(segments.values())))


def test_candidate_selection_keeps_observed_schedule_condition_history():
    """입력: 네 유형의 합성 문단. 출력: 없음. 날짜 하드코딩 없이 네 문맥을 보존하는지 검증한다."""
    content = ("상호관세가 정식 시행됐다.\n상호관세가 발효될 예정이다.\n"
               "합의하지 않으면 상호관세가 발효된다.\n상호관세는 시행에 들어갔지만 유예했다.")
    segments = segment_sources((Source(source_id="all", url="https://example.org", content=content),))
    selected = select_candidates(segments)
    assert len(selected) == 4 and len({c.segment.evidence_id for c in selected}) == 4


def test_time_ids_are_exact_and_no_dates_are_inferred():
    """입력: 상대 날짜·시각이 있는 문맥. 출력: 없음. 표현 위치와 날짜 미생성을 확인한다."""
    c = candidate("이날 한국시간 오후 2시 3분부터 상호관세가 정식 시행됐다.")
    options = time_options(c)
    assert {x["kind"] for x in options.values()} == {"date", "clock", "zone"}
    for x in options.values():
        assert c.segment.context[x["start"]:x["end"]] == x["text"]
    assert not any("2025" in x["text"] for x in options.values())


@pytest.mark.parametrize("text", ["상호관세가 시행될 예정이다.", "상호관세가 시행되지 않았다.",
                                "합의하지 않으면 상호관세가 발효된다.", "상호관세를 시행했지만 유예했다."])
def test_implemented_upgrade_is_blocked(text):
    """입력: text 예정·부정·조건·유예 문장. 출력: 없음. 시행 확정으로의 승격을 차단하는지 검증한다."""
    c = candidate(text)
    stages = Stages(rows=(StageRow(candidate_id="c0", stage="implemented"),))
    assert "c0:implemented_requires_review" in check_stages(stages, (c,))


def test_implemented_requires_signal_and_candidate_membership():
    """입력: 시행 단서가 없는 문맥·잘못된 ID. 출력: 없음. 연결·표현 오류를 확인한다."""
    c = candidate()
    bad = Stages(rows=(StageRow(candidate_id="c0", stage="implemented"),))
    assert check_stages(bad, (candidate("상호관세에 관한 기자 회견이다."),))
    missing = Stages(rows=(StageRow(candidate_id="c1", stage="implemented"),))
    assert check_stages(missing, (c,)) == ["stage_candidate_membership"]


def test_foreign_time_ids_are_rejected():
    """입력: 다른 후보의 시간 ID. 출력: 없음. 존재하지 않는 시점 참조를 거부한다."""
    c = candidate()
    times = Times(rows=(TimeRow(candidate_id="c0", time_ids=("c1:t0",)),))
    assert check_times(times, (c,)) == ["c0:unknown_or_duplicate_time_id"]


def test_neighbor_market_clock_is_not_silently_policy_time():
    """입력: 시행 문단 옆의 환율 종가 시각. 출력: 없음. 문맥 시간 혼입을 검토 대상으로 표시한다."""
    source = Source(source_id="clock", url="https://example.org",
                    content="7일 상호관세가 정식 시행됐다.\n환율은 오후 3시 30분 종가를 기록했다.")
    c = Candidate(candidate_id="c0", segment=next(iter(segment_sources((source,)).values())))
    key = next(k for k,x in time_options(c).items() if x["kind"] == "clock")
    result = check_times(Times(rows=(TimeRow(candidate_id="c0", time_ids=(key,)),)), (c,))
    assert "c0:context_time_requires_relation_review" in result


def test_multiple_dates_require_event_relation_review():
    """입력: 발표일·예정일을 함께 선택. 출력: 없음. 둘을 단일 시행일로 확정하지 않게 경고한다."""
    c = candidate("장관은 2일 상호관세가 5일부터 발효될 예정이라고 밝혔다.")
    keys = tuple(k for k,x in time_options(c).items() if x["kind"] == "date")
    result = check_times(Times(rows=(TimeRow(candidate_id="c0", time_ids=keys),)), (c,))
    assert "c0:multiple_dates_require_relation_review" in result


def test_two_tasks_are_isolated_without_retries():
    """입력: 합성 모델 함수. 출력: 없음. 분류와 시간 선택이 서로의 답을 보지 않는지 검증한다."""
    c = candidate()
    calls = []
    def generate(step, request):
        """단계별 정답을 반환한다. 입력: step/request. 출력: 합성 JSON 사전."""
        calls.append(step)
        if step == "classify":
            assert "context" not in request["candidates"][0]
            return {"rows": [{"candidate_id": "c0", "stage": "implemented"}]}
        assert "stage" not in request["candidates"][0]
        key = next(iter(request["candidates"][0]["time_options"]))
        return {"rows": [{"candidate_id": "c0", "time_ids": [key]}]}
    result = run_probe(generate, (c,))
    assert calls == ["classify", "locate_time"]
    assert result["status"] == "awaiting_verification"


def test_stage_failure_stops_before_second_call():
    """입력: 잘못된 분류 응답. 출력: 없음. 두 번째 호출과 자동 수정을 하지 않는지 검증한다."""
    calls = []
    def generate(step, request):
        """잘못된 응답을 반환한다. 입력: step/request. 출력: 빈 사전."""
        calls.append(step)
        return {}
    result = run_probe(generate, (candidate(),))
    assert calls == ["classify"] and result["status"] == "blocked"


def test_empty_candidates_are_not_sent_to_model():
    """입력: 빈 후보. 출력: 없음. 모델 호출 전에 잘못된 입력을 거부하는지 검증한다."""
    with pytest.raises(ValueError):
        run_probe(lambda step, request: {}, ())


@pytest.mark.parametrize("text,allowed", [
    ("정책은 1일부터 시행된 상태다.", True),
    ("지난 1일 도입된 정책이다.", True),
    ("정책이 시행된 적은 없다.", False),
    ("정책이 도입된 적이 없다.", False),
])
def test_past_forms_and_their_negation(text, allowed):
    """입력: 과거형·부정형. 출력: 없음. 실제 과거형을 허용하되 부정된 시행은 차단한다."""
    row = Stages(rows=(StageRow(candidate_id="c0", stage="implemented"),))
    assert (not check_stages(row, (candidate(text),))) == allowed
