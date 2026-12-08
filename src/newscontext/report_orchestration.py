"""LangGraph 기반 근거표 생성·검증·부분 수정 루프."""
from typing import Callable, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .contracts import sha256
from .report_contracts import Issue, SLOTS, Source, Table
from .report_search import retrieve_candidates, segment_sources
from .report_validation import apply_patch, drop_unverified_optional_quotes, validate_table


class RunState(TypedDict):
    """LangGraph 반복 실행의 직렬화 가능한 상태.

    입력: attempt 시도 수, table 현재 표, issues 오류, history 시도별 이력, status 실행 상태.
    출력: 노드 간 전달할 상태 사전. 승인·DB 작업 상태와는 별개다."""
    attempt: int
    table: dict | None
    issues: list[dict]
    history: list[dict]
    status: str


def run_report(generate: Callable[[dict], dict], sources: tuple[Source, ...], max_attempts: int = 3) -> dict:
    """후보 검색부터 근거표 생성·검사·부분 수정까지 실행한다.

    입력: generate(요청 사전→모델 결과 사전) 함수, sources 원문, max_attempts 최초 포함 상한(1~3).
    출력: state/candidates/evidence/input_hash/limitations 결과 사전.
    오류 미감소·무변경은 조기 종료하며 검사 통과도 사람 검토 대기다. 생성 함수 예외는 호출자에게 전달한다."""
    if not 1 <= max_attempts <= 3:
        raise ValueError("attempt limit must be between 1 and 3")
    segments = segment_sources(sources)
    candidates = retrieve_candidates(segments)
    selected = {key: segments[key].model_dump() for keys in candidates.values() for key in keys}
    articles = {s.source_id: s.content for s in sources}

    def step(state):
        """한 차례 생성 또는 부분 수정을 검사한다.

        입력: state 이전 실행 상태. 출력: 표·오류·이력·시도 수·분기 상태 변경분."""
        previous = state["table"]
        request = dict(mode="extract" if previous is None else "patch", schema=Table.model_json_schema(),
                       slots=SLOTS, candidates=candidates, evidence=selected, previous=previous,
                       issues=state["issues"],
                       row_template=[dict(row_id=key, status="insufficient", evidence_id=None,
                                          actor_quote="", time_quote="", policy_scope="unspecified",
                                          reason="근거 미확인") for key in SLOTS],
                       articles=articles)
        raw = generate(request)
        attempt = state["attempt"] + 1
        try:
            if previous is None:
                table = Table.model_validate(raw)
            else:
                table = apply_patch(Table.model_validate(previous), raw,
                                    [Issue(**i) for i in state["issues"]])
            table = drop_unverified_optional_quotes(table, segments, articles)
            errors = validate_table(table, segments, candidates, articles)
            current = table.model_dump(mode="json")
        except (ValidationError, ValueError, TypeError) as exc:
            if isinstance(exc, ValidationError):
                codes = ["schema:" + ".".join(str(p) for p in e["loc"]) + ":" + e["type"]
                         for e in exc.errors()]
                errors = [Issue(row_id="*", field="rows", code=c) for c in codes]
            else:
                errors = [Issue(row_id="*", field="rows", code=str(exc) or "invalid_output_or_patch")]
            current = previous
            error_type = type(exc).__name__
        else:
            error_type = None
        serialized = [e.model_dump() for e in errors]
        history = state["history"] + [dict(attempt=attempt, table=current, issues=serialized, error_type=error_type)]
        improved = len(history) == 1 or len(serialized) < len(state["issues"])
        status = "awaiting_human_review" if not errors else "repair"
        if errors and (attempt >= max_attempts or not improved or current == previous and previous is not None):
            status = "blocked"
        # 전체 행 계약 위반은 보호된 부분 수정으로 변환할 수 없어 중단한다.
        if previous is not None and any(e.row_id == "*" for e in errors):
            status = "blocked"
        return dict(attempt=attempt, table=current, issues=serialized, history=history, status=status)

    graph = StateGraph(RunState)
    graph.add_node("extract_or_patch", step)
    graph.add_edge(START, "extract_or_patch")
    graph.add_conditional_edges("extract_or_patch", lambda s: "again" if s["status"] == "repair" else "done",
                                {"again": "extract_or_patch", "done": END})
    state = graph.compile(checkpointer=InMemorySaver()).invoke(
        dict(attempt=0, table=None, issues=[], history=[], status="start"),
        {"configurable": {"thread_id": "report-pilot"}, "recursion_limit": 16})
    return dict(state=state, candidates=candidates, evidence=selected,
                input_hash=sha256("".join(s.model_dump_json() for s in sources).encode()),
                limitations=["의미 지지는 미검증이며 검사 통과는 승인이 아닙니다.",
                             "목록일은 사건일·게시일·당시 버전 가용시각이 아닙니다.",
                             "검증되지 않은 선택 인용은 비우고 미확인으로 표시했습니다.",
                             "회고 분석 시제품이며 KG·운영 snapshot·DB·웹 검색에 연결하지 않았습니다."])
