"""LangGraph 기반 근거표 생성·검증·부분 수정 루프.

- 후보 구간을 검색해 8행 근거표 초안을 만들고, 프로그램 검사를 통과할 때까지 부분 수정한다.
- `RunState`는 시도 횟수·현재 표·오류·이력·상태를 담는다.
- 근거가 부족하면 `needs_review`로 끝내고, 검사를 통과하면 다음 검증 단계로 넘긴다.
"""
from typing import Callable, TypedDict

from pydantic import ValidationError

from newscontext.com.contracts import sha256
from newscontext.report.contracts import Issue, SLOTS, Source, Table
from newscontext.report.search import retrieve_candidates, segment_sources
from newscontext.report.validation import (
    apply_patch, coverage_gaps, drop_unverified_optional_quotes, normalize_evidence_ids,
    normalize_generic_actors, normalize_observed_status, normalize_policy_scope,
    normalize_quote_span, normalize_required_actors, normalize_required_times,
    normalize_unknown_evidence, validate_table,
)


class RunState(TypedDict):
    """LangGraph 반복 실행의 직렬화 가능한 상태.

    입력: attempt 시도 수, table 현재 표, issues 오류, history 시도별 이력, status 실행 상태.
    출력: 노드 간 전달할 상태 사전. 승인·DB 작업 상태와는 별개다."""
    attempt: int
    table: dict | None
    issues: list[dict]
    history: list[dict]
    status: str
    coverage: list[str]
    review: dict | None


def revise_report_table(generate: Callable[[dict], dict], sources: tuple[Source, ...],
                        previous: dict, findings: list[str]) -> dict:
    """검증 지적을 반영해 기존 근거표를 한 번 수정하고 검사한다.

    입력: generate(revision 요청→Table 사전) 함수, sources 원문, previous 이전 run_report 결과,
        findings 검증 실패·red-team 소견 문자열.
    출력: state/candidates/evidence/input_hash/limitations 결과 사전.
    수정 결과도 프로그램 검증·커버리지 게이트를 통과해야 status가 awaiting/needs_review가 된다."""
    state = previous.get("state") or {}
    previous_table = state.get("table")
    if not isinstance(previous_table, dict):
        raise ValueError("previous table is missing")
    segments = segment_sources(sources)
    candidates = retrieve_candidates(segments)
    selected = {key: segments[key].model_dump() for keys in candidates.values() for key in keys}
    articles = {source.source_id: source.content for source in sources}
    template = [dict(row_id=key, status="insufficient", evidence_id=None, actor_quote="",
                     time_quote="", policy_scope="unspecified", reason="근거 미확인") for key in SLOTS]
    raw = generate(dict(mode="revise", candidates=candidates, evidence=selected,
                        previous=previous_table, findings=findings, articles=articles,
                        row_template=template))
    attempt = state.get("attempt", 0) + 1
    error_type = None
    try:
        table = Table.model_validate(raw)
        table = normalize_evidence_ids(table, candidates)
        table = normalize_unknown_evidence(table, candidates)
        table = normalize_observed_status(table, segments)
        table = drop_unverified_optional_quotes(table, segments, articles)
        table = normalize_required_actors(table, segments, articles)
        table = normalize_required_times(table, segments, articles)
        table = normalize_quote_span(table, segments, articles)
        table = normalize_policy_scope(table, segments, articles)
        table = normalize_generic_actors(table, segments, articles)
        errors = validate_table(table, segments, candidates, articles)
        current = table.model_dump(mode="json")
        coverage = coverage_gaps(table) if not errors else []
        if errors:
            status = "blocked"
        elif coverage:
            status = "needs_review"
        else:
            status = "awaiting_verification"
    except (ValidationError, ValueError, TypeError) as exc:
        if isinstance(exc, ValidationError):
            codes = ["schema:" + ".".join(str(p) for p in e["loc"]) + ":" + e["type"]
                     for e in exc.errors()]
            errors = [Issue(row_id="*", field="rows", code=code) for code in codes]
        else:
            errors = [Issue(row_id="*", field="rows", code=str(exc) or "invalid_revision")]
        current, coverage, status = previous_table, [], "blocked"
        error_type = type(exc).__name__
    serialized = [error.model_dump() for error in errors]
    history = state.get("history", []) + [dict(attempt=attempt, table=current,
                                               issues=serialized, error_type=error_type)]
    return dict(state=dict(attempt=attempt, table=current, issues=serialized, history=history,
                           status=status, coverage=coverage, review=None),
                candidates=candidates, evidence=selected,
                input_hash=previous.get("input_hash") or sha256(
                    "".join(source.model_dump_json() for source in sources).encode()),
                limitations=previous.get("limitations") or [
                    "의미 지지는 미검증이며 검사 통과는 승인이 아닙니다.",
                    "검증 피드백 수정은 프로그램 검증과 LLM 적대 검증을 다시 거쳐야 합니다."])


def run_report(generate: Callable[[dict], dict], sources: tuple[Source, ...],
               max_attempts: int = 3) -> dict:
    """후보 검색부터 근거표 생성·검사·부분 수정까지 실행한다.

    입력: generate(요청 사전→모델 결과 사전) 함수, sources 원문, max_attempts 최초 포함 상한(1~3).
    출력: state/candidates/evidence/input_hash/limitations 결과 사전.
    사람 승인·체크포인트 없이 일반 루프로 실행한다."""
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
            table = normalize_evidence_ids(table, candidates)
            table = normalize_unknown_evidence(table, candidates)
            table = normalize_observed_status(table, segments)
            table = drop_unverified_optional_quotes(table, segments, articles)
            table = normalize_required_actors(table, segments, articles)
            table = normalize_required_times(table, segments, articles)
            table = normalize_quote_span(table, segments, articles)
            table = normalize_policy_scope(table, segments, articles)
            table = normalize_generic_actors(table, segments, articles)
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
        # 형식 오류가 없어도 핵심 슬롯·최소 지원이 부족하면 승인 대기로 보내지 않는다.
        coverage = coverage_gaps(table) if not errors else []
        if errors:
            status = "repair"
        elif coverage:
            status = "needs_review"
        else:
            status = "awaiting_verification"
        if errors and (attempt >= max_attempts or not improved or current == previous and previous is not None):
            status = "blocked"
        # 전체 행 계약 위반은 보호된 부분 수정으로 변환할 수 없어 중단한다.
        if previous is not None and any(e.row_id == "*" for e in errors):
            status = "blocked"
        return dict(attempt=attempt, table=current, issues=serialized, history=history,
                    status=status, coverage=coverage)

    state = dict(attempt=0, table=None, issues=[], history=[], status="start",
                 coverage=[], review=None)
    while True:
        state = step(state)
        if state["status"] != "repair":
            break
    return dict(state=state, candidates=candidates, evidence=selected,
                input_hash=sha256("".join(s.model_dump_json() for s in sources).encode()),
                limitations=["의미 지지는 미검증이며 검사 통과는 승인이 아닙니다.",
                             "목록일은 사건일·게시일·당시 버전 가용시각이 아닙니다.",
                             "검증되지 않은 선택 인용은 비우고 미확인으로 표시했습니다.",
                             "회고 분석 시제품이며 KG·운영 snapshot·DB·웹 검색에 연결하지 않았습니다."])