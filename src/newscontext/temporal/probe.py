"""정책 시행 판단을 상태 분류·시점 선택으로 나누는 저장 원문 실험."""
import re
from typing import Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field, ValidationError

from newscontext.com.contracts import Contract
from newscontext.report.contracts import Segment


# 표현으로 후보를 좁힐 뿐 정책의 진위·최종 상태를 확정하지 않는다.
KINDS = {
    "implementation_phrase": r"정식 시행됐|정식 시행되|발효된 가운데",
    "schedule_phrase": r"발효될 예정|시행될 예정",
    "condition_phrase": r"않으면|경우에|체결되면",
    "history_phrase": r"시행에 들어갔.*유예|시행했.*철회",
}
TIME_PATTERNS = {
    "date": r"(?:\d{4}년\s*)?(?:\d{1,2}월\s*)?\d{1,2}일|(?:\d{4}년\s*)?\d{1,2}월|이날|전날|당일|다음달|내달",
    "clock": r"(?:오전|오후)\s*\d{1,2}시(?:\s*\d{1,2}분)?|\d{1,2}시\s*\d{1,2}분|자정",
    "zone": r"한국시간|한국 시간|미 동부시간|미국 동부시간|현지시간|현지 시간",
}


class Candidate(Contract):
    """한 문맥의 상태·시점을 따로 판단할 입력.

    입력: candidate_id 실행 내 ID, segment 원문 구간. 출력: 변경 불가 후보 객체."""
    candidate_id: str
    segment: Segment


class StageRow(Contract):
    """단일 구간의 시행 상태 판단.

    입력: candidate_id, stage 예정/시행/조건부/과거/불확실.
    출력: 형식 검사한 분류. 의미 지지와 최종 정책 상태는 별도 검토한다."""
    candidate_id: str
    stage: Literal["scheduled", "implemented", "conditional", "historical", "uncertain"]


class Stages(Contract):
    """분류 단계 출력. 입력: rows 후보별 분류. 출력: 분류 묶음 객체."""
    rows: tuple[StageRow, ...] = Field(min_length=1, max_length=4)


class TimeRow(Contract):
    """원문에서 찾은 시간 표현 ID 선택.

    입력: candidate_id, time_ids 제공된 표현 ID 목록(없거나 불확실하면 빈 목록).
    출력: 시간 선택 객체. 날짜를 새로 생성하거나 정규화하지 않는다."""
    candidate_id: str
    time_ids: tuple[str, ...] = Field(max_length=6)


class Times(Contract):
    """시간 선택 단계 출력. 입력: rows 후보별 표현 ID 선택. 출력: 선택 묶음 객체."""
    rows: tuple[TimeRow, ...] = Field(min_length=1, max_length=4)


def select_candidates(segments: dict[str, Segment]) -> tuple[Candidate, ...]:
    """서로 다른 네 표현 유형의 첫 구간을 고른다.

    입력: segments 고정 원문 구간. 출력: 최대 4개 후보. 날짜·기사 ID는 하드코딩하지 않는다.
    각 유형 한 건의 진단 표본이며 전체 말뭉치 검색 성능을 나타내지 않는다."""
    result, seen = [], set()
    for pattern in KINDS.values():
        for item in segments.values():
            if item.evidence_id not in seen and "상호관세" in item.context and re.search(pattern, item.text):
                result.append(Candidate(candidate_id=f"c{len(result)}", segment=item))
                seen.add(item.evidence_id)
                break
    return tuple(result)


def time_options(candidate: Candidate) -> dict[str, dict]:
    """주변 문맥의 시간 표현을 무손실 ID로 변환한다.

    입력: candidate 원문 후보. 출력: {표현 ID: kind/text/start/end}.
    위치는 context 문자열의 Unicode [start,end) 기준이며 의미 귀속은 판정하지 않는다."""
    result = {}
    for kind, pattern in TIME_PATTERNS.items():
        for match in re.finditer(pattern, candidate.segment.context):
            key = f"{candidate.candidate_id}:t{len(result)}"
            result[key] = dict(kind=kind, text=match.group(), start=match.start(), end=match.end())
    return result


def check_stages(stages: Stages, candidates: tuple[Candidate, ...]) -> list[str]:
    """분류와 원문 단서의 명백한 불일치를 경고한다.

    입력: stages 모델 분류, candidates 입력 후보. 출력: 오류 코드 목록.
    어휘 검사는 의미 검증을 대체하지 않으며 모호한 사례를 차단할 수 있다."""
    by_id = {c.candidate_id: c for c in candidates}
    if sorted(r.candidate_id for r in stages.rows) != sorted(by_id):
        return ["stage_candidate_membership"]
    errors = []
    for row in stages.rows:
        text = by_id[row.candidate_id].segment.text
        if row.stage == "implemented" and (
            re.search(r"예정|예상|않으면|유예|철회|시행되지|(?:시행|도입)된\s*적[이가는은]?\s*없", text)
            or not re.search(r"시행됐|발효된|발효됐다|시행되었다|시행에 들어|시행했다|시행된|도입된|도입됐다", text)
        ):
            errors.append(f"{row.candidate_id}:implemented_requires_review")
    return errors


def check_times(times: Times, candidates: tuple[Candidate, ...]) -> list[str]:
    """다른 후보의 시점 참조와 존재하지 않는 ID를 거부한다.

    입력: times 시간 선택, candidates 입력 후보. 출력: 오류/검토 필요 코드 목록.
    문맥에만 있는 시간·복수 날짜는 관계 검토를 요구하며 잘못됐다고 자동 확정하지 않는다."""
    by_id = {c.candidate_id: c for c in candidates}
    if sorted(r.candidate_id for r in times.rows) != sorted(by_id):
        return ["time_candidate_membership"]
    errors = []
    for row in times.rows:
        candidate = by_id[row.candidate_id]
        options = time_options(candidate)
        if len(set(row.time_ids)) != len(row.time_ids) or not set(row.time_ids) <= options.keys():
            errors.append(f"{row.candidate_id}:unknown_or_duplicate_time_id")
            continue
        chosen = [options[key] for key in row.time_ids]
        if any(item["text"] not in candidate.segment.text for item in chosen):
            errors.append(f"{row.candidate_id}:context_time_requires_relation_review")
        dates = [item for item in chosen if item["kind"] == "date" and re.search(r"\d", item["text"])]
        if len(dates) > 1:
            errors.append(f"{row.candidate_id}:multiple_dates_require_relation_review")
    return errors


class ProbeState(TypedDict):
    """두 단계의 실행 상태. 입력: 분류·시점·오류. 출력: 노드 간 전달하는 직렬화 가능한 사전."""
    stages: dict | None
    times: dict | None
    issues: list[str]


def run_probe(generate: Callable[[str, dict], dict], candidates: tuple[Candidate, ...]) -> dict:
    """상태 분류→독립된 시간 선택을 재시도 없이 연결한다.

    입력: generate(단계명,요청→응답) 함수, candidates 1~4개 원문 후보.
    출력: 단계별 결과·오류·검토 상태. 분류가 실패하면 시간 선택은 호출하지 않는다."""
    if not 1 <= len(candidates) <= 4 or len({c.candidate_id for c in candidates}) != len(candidates):
        raise ValueError("probe requires 1..4 distinct candidates")

    def classify(state):
        """상태만 분류한다. 입력: state 실행 상태. 출력: 분류·오류 변경분."""
        request = dict(schema=Stages.model_json_schema(), candidates=[
            dict(candidate_id=c.candidate_id, focus=c.segment.text) for c in candidates])
        try:
            result = Stages.model_validate(generate("classify", request))
        except ValidationError:
            return dict(stages=None, issues=["invalid_stage_schema"])
        return dict(stages=result.model_dump(mode="json"), issues=check_stages(result, candidates))

    def locate(state):
        """분류 결과를 숨기고 시간 표현만 선택한다. 입력: state. 출력: 시점·오류 변경분."""
        request = dict(schema=Times.model_json_schema(), candidates=[dict(
            candidate_id=c.candidate_id, focus=c.segment.text, context=c.segment.context,
            time_options=time_options(c)) for c in candidates])
        try:
            result = Times.model_validate(generate("locate_time", request))
        except ValidationError:
            return dict(times=None, issues=[*state["issues"], "invalid_time_schema"])
        return dict(times=result.model_dump(mode="json"), issues=[*state["issues"], *check_times(result, candidates)])

    graph = StateGraph(ProbeState)
    graph.add_node("classify", classify)
    graph.add_node("locate", locate)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges("classify", lambda s: "stop" if s["issues"] else "next",
                                {"stop": END, "next": "locate"})
    graph.add_edge("locate", END)
    state = graph.compile().invoke(dict(stages=None, times=None, issues=[]))
    return dict(**state, status="blocked" if state["issues"] else "awaiting_human_review")
