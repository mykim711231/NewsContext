"""저장 원문 기반 근거표 시제품. 순수 검색·검사·부분 수정과 LangGraph 실행."""
import re
from typing import Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import Field, ValidationError

from .contracts import Contract, sha256


SLOTS = {
    "notice": "통보·발언", "agreement": "합의", "order": "명령 서명",
    "scheduled": "시행 예정", "observed": "실제 시행 보도",
    "assessment_a": "평가 1", "assessment_b": "평가 2", "market": "시장 반응",
}
PATTERNS = {
    "notice": r"서한|통보|발언", "agreement": r"합의|타결|협정",
    "order": r"행정명령|서명", "scheduled": r"발효|시행|예정",
    "observed": r"발효|시행", "assessment_a": r"평가|비판|우려|주장|긍정|실패",
    "assessment_b": r"평가|비판|우려|주장|긍정|실패", "market": r"환율|주가|종가|마감|지수",
}
OBSERVED = r"정식 시행됐|발효된 가운데|시행에 들어갔|발효됐다|시행됐다|시행되었다"
FUTURE = r"예정|예상|시행될|발효될|시행할|발효할"
FIELDS = {"status", "evidence_id", "actor_quote", "time_quote", "policy_scope", "reason"}


class Source(Contract):
    """검색에 사용할 원문 한 건.

    입력: source_id 식별자, url 출처, content 본문, list_date 목록일(선택).
    출력: 변경 불가한 원문 객체. 목록일은 사건일·공개시각으로 해석하지 않는다."""
    source_id: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://")
    content: str = Field(min_length=1)
    list_date: str | None = None


class Segment(Contract):
    """원문에서 잘라 낸 근거 구간과 주변 문맥.

    입력: evidence_id 구간 ID, source_id 원문 ID, version_hash 본문 해시,
        start/end 문자 위치 [시작, 끝), text 구간, context 앞뒤 문단.
    출력: 원문 버전과 위치를 추적할 수 있는 변경 불가 객체."""
    evidence_id: str
    source_id: str
    version_hash: str
    start: int
    end: int
    text: str
    context: str


class Row(Contract):
    """질문 항목 하나에 대한 근거 선택 결과.

    입력: row_id 고정 항목, status 자료 상태, evidence_id 선택 근거(없으면 None),
        actor_quote/time_quote 원문의 발언자·시점 표현, policy_scope 정책 범위, reason 검토 사유.
    출력: 형식을 검증한 한 행. 값의 의미 정확성은 별도 검토한다."""
    row_id: Literal["notice", "agreement", "order", "scheduled", "observed",
                    "assessment_a", "assessment_b", "market"]
    status: Literal["supported", "partial", "insufficient"]
    evidence_id: str | None
    actor_quote: str = ""
    time_quote: str = ""
    policy_scope: Literal["reciprocal", "automobile", "other", "unspecified"]
    reason: str = Field(min_length=1, max_length=500)


class Table(Contract):
    """고정 8개 질문 항목의 근거표.

    입력: rows 근거 행 튜플. 출력: 8행의 변경 불가 객체.
    항목의 중복·누락은 validate_table에서 추가 검사한다."""
    rows: tuple[Row, ...] = Field(min_length=8, max_length=8)


class Issue(Contract):
    """수정할 위치와 오류 종류.

    입력: row_id 대상 행(*는 전체), field 필드명, code 오류 코드.
    출력: 검증 피드백과 부분 수정에 사용하는 변경 불가 객체."""
    row_id: str
    field: str
    code: str


def segment_sources(sources: tuple[Source, ...]) -> dict[str, Segment]:
    """원문을 문단으로 나누고 버전·위치 기반 ID를 부여한다.

    입력: sources 중복 ID가 없는 원문 튜플.
    출력: {구간 ID: Segment}; context에는 앞뒤 문단을 포함한다.
    중복 원문 ID는 ValueError로 거부한다."""
    if len({s.source_id for s in sources}) != len(sources):
        raise ValueError("duplicate source ID")
    result = {}
    for source in sources:
        digest = sha256(source.content.encode())
        matches = list(re.finditer(r"[^\n]+(?:\n|$)|\n", source.content))
        for index, match in enumerate(matches):
            key = sha256(f"{source.source_id}:{digest}:{match.start()}:{match.end()}".encode())[:20]
            result[key] = Segment(evidence_id=key, source_id=source.source_id, version_hash=digest,
                                  start=match.start(), end=match.end(), text=match.group(),
                                  context=source.content[matches[max(0, index-1)].start():
                                                         matches[min(len(matches)-1, index+1)].end()])
    return result


def retrieve_candidates(segments: dict[str, Segment], limit: int = 12) -> dict[str, list[str]]:
    """항목별 어휘 후보를 기사별로 순환 선택한다.

    입력: segments 전체 구간, limit 항목당 최대 후보 수(1~30).
    출력: {질문 항목: 구간 ID 목록}. 점수는 사실성·의미 검증 점수가 아니다."""
    if not 1 <= limit <= 30:
        raise ValueError("candidate limit out of range")
    result = {}
    for slot, pattern in PATTERNS.items():
        candidates = [s for s in segments.values() if re.search(pattern, s.text)]
        def score(s):
            """현재 항목의 표현 일치 가중치를 계산한다. 입력: s 구간. 출력: 정수 점수."""
            bonus = bool(re.search(OBSERVED, s.text)) * 10 if slot == "observed" else 0
            bonus += bool(re.search(r"서명했다|서명한", s.text)) * 5 if slot == "order" else 0
            bonus += bool(re.search(r"종가|마감", s.text)) * 3 if slot == "market" else 0
            return bonus
        candidates.sort(key=lambda s: -score(s))
        # 같은 기사 문단이 모든 후보를 차지하지 않도록 기사별 순환 선택한다.
        groups: dict[str, list[Segment]] = {}
        for item in candidates:
            groups.setdefault(item.source_id, []).append(item)
        selected = []
        while groups and len(selected) < limit:
            heads = sorted(groups, key=lambda k: -score(groups[k][0]))
            for source_id in heads:
                selected.append(groups[source_id].pop(0).evidence_id)
                if not groups[source_id]:
                    del groups[source_id]
                if len(selected) == limit:
                    break
        result[slot] = selected
    return result


def validate_table(table: Table, segments: dict[str, Segment], candidates: dict[str, list[str]]) -> list[Issue]:
    """근거 연결·원문 표현·시행 단서·정책 범위를 검사한다.

    입력: table 근거표, segments 원문 구간, candidates 항목별 허용 후보.
    출력: Issue 목록(구조·표현 오류가 없으면 빈 목록). 의미 지지·사실성은 보장하지 않는다."""
    issues = []
    def add(row_id, field, code):
        """오류를 누적한다. 입력: row_id/field/code 오류 위치·종류. 출력: 없음(issues에 추가)."""
        issues.append(Issue(row_id=row_id, field=field, code=code))
    ids = [r.row_id for r in table.rows]
    if sorted(ids) != sorted(SLOTS):
        return [Issue(row_id="*", field="rows", code="slot_membership")]
    for row in table.rows:
        if row.status == "insufficient":
            if row.evidence_id or row.actor_quote or row.time_quote:
                add(row.row_id, "status", "insufficient_with_claim")
            continue
        item = segments.get(row.evidence_id)
        if item is None or row.evidence_id not in candidates[row.row_id]:
            add(row.row_id, "evidence_id", "unknown_or_outside_candidates")
            continue
        if row.actor_quote and row.actor_quote not in item.context:
            add(row.row_id, "actor_quote", "actor_not_in_context")
        if row.time_quote and row.time_quote not in item.context:
            add(row.row_id, "time_quote", "time_not_in_context")
        if row.row_id in {"notice", "assessment_a", "assessment_b"} and not row.actor_quote:
            add(row.row_id, "actor_quote", "actor_required")
        if row.status == "supported" and row.row_id in {"observed", "market"} and not row.time_quote:
            add(row.row_id, "time_quote", "observation_time_required")
        if row.row_id == "observed" and (
            not re.search(OBSERVED, item.text) or re.search(FUTURE, item.text)
        ):
            add(row.row_id, "evidence_id", "observed_support_requires_review")
        if row.row_id == "order" and not re.search(r"서명했|서명한|서명했다", item.text):
            add(row.row_id, "evidence_id", "signature_support_requires_review")
        if row.row_id in {"notice", "agreement", "order", "scheduled", "observed"}:
            if row.policy_scope != "reciprocal":
                add(row.row_id, "policy_scope", "policy_scope_mismatch")
        if row.row_id == "market" and not re.search(r"\d", item.text):
            add(row.row_id, "evidence_id", "market_number_missing")
    a, b = (next(r for r in table.rows if r.row_id == k) for k in ["assessment_a", "assessment_b"])
    if a.status != "insufficient" and b.status != "insufficient" and a.actor_quote == b.actor_quote:
        add("assessment_b", "actor_quote", "distinct_actor_required")
    return issues


def apply_patch(table: Table, payload: dict, issues: list[Issue]) -> Table:
    """허용된 행·필드의 변경만 새 근거표에 적용한다.

    입력: table 이전 표, payload의 changes[{row_id, updates}], issues 수정 허용 근거.
    출력: 새 Table; 원래 표는 유지한다. 허용 밖 변경·중복 행·잘못된 형식은 ValueError로 거부한다."""
    if set(payload) != {"changes"} or not isinstance(payload["changes"], list):
        raise ValueError("patch_shape")
    allowed: dict[str, set[str]] = {}
    for issue in issues:
        if issue.row_id in SLOTS and issue.field in FIELDS:
            # 근거 변경 시 같은 행의 귀속·시점·부족 상태를 함께 재검사한다.
            allowed.setdefault(issue.row_id, set()).update(
                FIELDS if issue.field == "evidence_id" else {issue.field, "status", "reason"})
    rows = {r.row_id: r.model_dump() for r in table.rows}
    seen = set()
    for change in payload["changes"]:
        if not isinstance(change, dict) or set(change) != {"row_id", "updates"}:
            raise ValueError("patch_shape")
        key, updates = change["row_id"], change["updates"]
        if key in seen or key not in allowed or not isinstance(updates, dict) or not updates:
            raise ValueError("patch_row_not_allowed")
        changed_fields = {field for field, value in updates.items() if rows[key].get(field) != value}
        if not set(updates) <= FIELDS or not changed_fields <= allowed[key]:
            raise ValueError("patch_field_not_allowed")
        seen.add(key)
        rows[key].update(updates)
    return Table(rows=tuple(Row(**rows[r.row_id]) for r in table.rows))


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

    def step(state):
        """한 차례 생성 또는 부분 수정을 검사한다.

        입력: state 이전 실행 상태. 출력: 표·오류·이력·시도 수·분기 상태 변경분."""
        previous = state["table"]
        request = dict(mode="extract" if previous is None else "patch", schema=Table.model_json_schema(),
                       slots=SLOTS, candidates=candidates, evidence=selected, previous=previous,
                       issues=state["issues"],
                       row_template=[dict(row_id=key, status="insufficient", evidence_id=None,
                                          actor_quote="", time_quote="", policy_scope="unspecified",
                                          reason="근거 미확인") for key in SLOTS])
        raw = generate(request)
        attempt = state["attempt"] + 1
        try:
            if previous is None:
                table = Table.model_validate(raw)
            else:
                table = apply_patch(Table.model_validate(previous), raw,
                                    [Issue(**i) for i in state["issues"]])
            errors = validate_table(table, segments, candidates)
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
    state = graph.compile().invoke(dict(attempt=0, table=None, issues=[], history=[], status="start"))
    return dict(state=state, candidates=candidates, evidence=selected,
                input_hash=sha256("".join(s.model_dump_json() for s in sources).encode()),
                limitations=["의미 지지는 미검증이며 검사 통과는 승인이 아닙니다.",
                             "목록일은 사건일·게시일·당시 버전 가용시각이 아닙니다.",
                             "회고 분석 시제품이며 KG·운영 snapshot·DB·웹 검색에 연결하지 않았습니다."])


def render_report(result: dict, sources: tuple[Source, ...]) -> str:
    """고정 원문과 근거표로 검토용 Markdown을 구성한다.

    입력: result 실행 결과, sources 원문·출처 튜플.
    출력: Markdown 문자열. 원문·차단 사유를 표시하며 입력을 수정하거나 사실을 추가하지 않는다."""
    state = result["state"]
    by_id = {s.source_id: s for s in sources}
    lines = ["# 저장 원문 근거 보고서", "", f"검토 상태: {state['status']}", "", *result["limitations"], ""]
    if not state["table"]:
        return "\n".join(lines + ["근거표 생성 실패. 검증 완료 보고서가 아닙니다."]) + "\n"
    table = Table.model_validate(state["table"])
    for row in table.rows:
        lines.extend(["## " + SLOTS[row.row_id], "", "자료 상태: " + row.status,
                      "정책 범위: " + row.policy_scope, "", "검토 사유(모델 작성·미검증): " + row.reason])
        if row.status != "insufficient" and row.evidence_id in result["evidence"]:
            item = result["evidence"][row.evidence_id]
            source = by_id[item["source_id"]]
            # 모델 문장을 새 사실로 쓰지 않고 고정 원문을 직접 표시한다.
            lines.extend(["", "발언자 표현(의미 검토 전): " + (row.actor_quote or "미확인"),
                          "사건 시점 원문 표현: " + (row.time_quote or "미확인"),
                          "원문:\n" + item["text"].strip(),
                          f"[출처 {source.source_id}]({source.url}) · 버전 {item['version_hash'][:12]}",
                          "목록일(사건일 아님): " + (source.list_date or "미확인")])
        codes = [i["code"] for i in state["issues"] if i["row_id"] in {row.row_id, "*"}]
        if codes:
            lines.append("검토 차단: " + ", ".join(codes))
        lines.append("")
    return "\n".join(lines) + "\n"
