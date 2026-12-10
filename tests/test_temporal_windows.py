import pytest

from newscontext.report.contracts import Source
from newscontext.report.search import segment_sources
from newscontext.temporal.probe import Candidate, StageRow, Stages, TimeRow, Times
from newscontext.temporal.windows import (
    action_windows, check_window_times, run_window_selection, unique_window_times, window_options,
)


def candidate(text, context_after=""):
    """합성 후보를 만든다. 입력: text 문단·context_after 이웃 문단. 출력: c0 후보."""
    source = Source(source_id="synthetic", url="https://example.org", content=text+"\n"+context_after)
    return Candidate(candidate_id="c0", segment=next(iter(segment_sources((source,)).values())))


@pytest.mark.parametrize("text,expected,excluded", [
    ("장관은 2일 관세가 5일부터 발효될 예정이라고 밝혔다.", "5일", "2일"),
    ("오늘 밤 자정까지 협정이 없으면 5일부터 관세가 발효된다.", "5일", "자정"),
    ("지난 3월 2일 책정한 뒤 같은 달 9일 시행에 들어갔지만, 곧바로 유예했다.", "9일", "3월 2일"),
])
def test_effective_window_excludes_announcement_and_condition_time(text, expected, excluded):
    """입력: 발표/조건/과거 시점 문장. 출력: 없음. 가까운 시행 절만 남기는지 검증한다."""
    options = window_options(candidate(text))
    assert expected in {x["text"] for x in options.values()}
    assert excluded not in {x["text"] for x in options.values()}


def test_market_clock_cannot_enter_policy_window():
    """입력: 시행 문단 옆 시장 시각. 출력: 없음. 종가 시각이 모델 선택지에 없는지 검증한다."""
    c = candidate("7일 상호관세가 발효됐다.", "환율은 오후 3시 30분 종가를 기록했다.")
    assert {x["text"] for x in window_options(c).values()} == {"7일"}
    bad = Times(rows=(TimeRow(candidate_id="c0", time_ids=("c0:t4",)),))
    assert check_window_times(bad, (c,)) == ["c0:unknown_or_duplicate_window_time"]


def test_offsets_and_relative_day_are_preserved():
    """입력: 상대 날짜·시간대·시각. 출력: 없음. 원문 구간과 상대 표현 보존을 검증한다."""
    c = candidate("이날 한국시간 오후 1시 1분부터 상호관세가 정식 시행됐다.")
    for w in action_windows(c):
        assert c.segment.text[w["start"]:w["end"]] == w["text"]
    options = window_options(c)
    assert {x["kind"] for x in options.values()} == {"date", "clock", "zone"}
    for x in options.values():
        assert c.segment.text[x["start"]:x["end"]] == x["text"]
    assert "이날" in {x["text"] for x in options.values()}


def test_two_policy_actions_are_not_merged():
    """입력: 서로 다른 정책의 두 시행 절. 출력: 없음. 함께 선택 시 관계 검토가 필요한지 검증한다."""
    c = candidate("A 관세는 3일 발효됐다. B 관세는 5일 시행됐다.")
    options = window_options(c)
    chosen = tuple(k for k,x in options.items() if x["kind"] == "date")
    issues = check_window_times(Times(rows=(TimeRow(candidate_id="c0", time_ids=chosen),)), (c,))
    assert "c0:multiple_action_windows" in issues


def test_missing_action_or_time_is_not_a_success():
    """입력: 시행일 없는 문장. 출력: 없음. 시간 부재를 빈 성공 결과로 숨기지 않는지 검증한다."""
    c = candidate("관세 문제를 논의했다.")
    assert not action_windows(c)
    times = Times(rows=(TimeRow(candidate_id="c0", time_ids=()),))
    assert check_window_times(times, (c,)) == ["c0:effective_time_unresolved"]


def test_reused_stage_is_preserved_and_only_time_is_called():
    """입력: 조건부 분류·작은 절. 출력: 없음. 조건을 지우거나 분류를 재호출하지 않는지 확인한다."""
    c = candidate("합의하지 않으면 5일부터 관세가 발효된다.")
    stages = Stages(rows=(StageRow(candidate_id="c0", stage="conditional"),))
    calls = []
    def generate(step, request):
        """시간 선택을 모의한다. 입력: step/request. 출력: 허용된 ID 선택 JSON."""
        calls.append(step)
        assert "context" not in request["candidates"][0]
        key = next(iter(request["candidates"][0]["time_options"]))
        return {"rows": [{"candidate_id": "c0", "time_ids": [key]}]}
    result = run_window_selection(generate, (c,), stages)
    assert calls == ["locate_window_time"]
    assert result["stages"]["rows"][0]["stage"] == "conditional"
    assert result["status"] == "awaiting_verification"


@pytest.mark.parametrize("text,expected", [
    ("시행 방안을 확정하고 7월부터 시행하기로 했다.", "7월"),
    ("31일 당국에 따르면 시행령 개정에 따라 9월부터 바뀐 제도가 시행된다.", "9월"),
    ("지난 1일 도입된 제도가 최근 시행되며 적용 범위가 확대됐다.", "1일"),
])
def test_month_precision_and_non_action_nouns(text, expected):
    """입력: 월 단위·시행 명사 문장. 출력: 없음. 없는 일자를 만들지 않고 단일 후보를 선택한다."""
    c = candidate(text)
    assert len(action_windows(c)) == 1
    options = window_options(c)
    selected = unique_window_times((c,))
    assert [options[k]["text"] for k in selected.rows[0].time_ids] == [expected]


def test_time_identity_changes_when_window_or_source_changes():
    """입력: 다른 원문 창. 출력: 없음. 예전 시점 ID를 새 표현으로 재사용하지 않는지 확인한다."""
    first = window_options(candidate("1일 발표 후 9월부터 제도가 시행된다."))
    second = window_options(candidate("1일 발표 후 10월부터 제도가 시행된다."))
    assert set(first).isdisjoint(second)


def test_multiple_time_options_are_not_automatically_resolved():
    """입력: 날짜·시각 둘 다 있는 절. 출력: 없음. 의미 관계를 추측해 자동 결합하지 않는다."""
    c = candidate("7일 오후 1시 1분부터 정책이 시행됐다.")
    assert unique_window_times((c,)).rows[0].time_ids == ()
