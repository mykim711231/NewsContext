"""근거표 검증과 허용된 부분 수정. 모델·파일 호출 없이 값만 검사한다.

- 8행 근거표의 상태·인용·정책 범위·시행 단서를 검사한다.
- `coverage_gaps`: 핵심 항목이 너무 비지 않았는지 확인한다(커버리지 게이트).
- `apply_patch`: 검사기가 허용한 행·필드만 바꾼다(정상 행 보존).
"""
import re

from newscontext.report.contracts import Issue, Row, SLOTS, Segment, Table
from newscontext.report.search import FUTURE, OBSERVED

FIELDS = {"status", "evidence_id", "actor_quote", "time_quote", "policy_scope", "reason"}
REQUIRED_ACTOR = {"notice", "assessment_a", "assessment_b"}
REQUIRED_TIME = {"observed", "market"}
SCOPE_TERMS = {
    "reciprocal": ("상호관세", "상호 관세", "reciprocal"),
    "automobile": ("자동차 관세", "자동차 부품", "자동차 산업", "자동차·부품", "자동차부품",
                   "자동차·부품 관세", "automobile tariff", "auto tariff"),
}
SCOPE_ROWS = {"notice", "agreement", "observed", "market"}
GENERIC_ACTORS = {"주요 외신", "주요외신", "복수 외신", "외신", "전문가", "관계자"}

# 파일럿 최소 커버리지. 첫 표본 결과를 보고 조정하며, 충족 전에는 승인 경로로 보내지 않는다.
COVERAGE_MIN_SUPPORTED = 2
COVERAGE_MIN_NON_INSUFFICIENT = 4
COVERAGE_IMPLEMENTATION = ("observed", "scheduled")
COVERAGE_ASSESSMENT = ("assessment_a", "assessment_b")


def coverage_gaps(table: Table) -> list[str]:
    """질문의 핵심 슬롯과 최소 지원 기준을 충족하는지 확인한다.

    입력: table 8행 근거표. 출력: 미달 사유 코드 목록(충족이면 빈 목록).
    형식·인용 검증과 별개이며, 통과가 의미 지지·사실성을 뜻하지 않는다."""
    rows = {row.row_id: row for row in table.rows}
    supported = sum(row.status == "supported" for row in rows.values())
    non_insufficient = sum(row.status != "insufficient" for row in rows.values())
    gaps = []
    if supported < COVERAGE_MIN_SUPPORTED:
        gaps.append(f"supported_min:{supported}/{COVERAGE_MIN_SUPPORTED}")
    if non_insufficient < COVERAGE_MIN_NON_INSUFFICIENT:
        gaps.append(f"non_insufficient_min:{non_insufficient}/{COVERAGE_MIN_NON_INSUFFICIENT}")
    if all(rows[key].status == "insufficient" for key in COVERAGE_IMPLEMENTATION):
        gaps.append("implementation_missing:" + "|".join(COVERAGE_IMPLEMENTATION))
    if all(rows[key].status == "insufficient" for key in COVERAGE_ASSESSMENT):
        gaps.append("assessment_missing:" + "|".join(COVERAGE_ASSESSMENT))
    return gaps


def drop_unverified_optional_quotes(table: Table, segments: dict[str, Segment],
                                     articles: dict[str, str] | None = None) -> Table:
    """필수가 아닌 인용이 원문에서 확인되지 않으면 비운다.

    입력: table 근거표, segments 원문 구간, articles source_id→본문(선택).
    출력: 선택 인용을 비운 새 Table. 필수 actor/time은 비우지 않고 검증에 맡긴다.
    비운 행은 reason에 표시하며, 의미 지지 판정을 대신하지 않는다."""
    rows = []
    for row in table.rows:
        item = segments.get(row.evidence_id)
        data = row.model_dump()
        changed = False
        if item is not None:
            if (row.actor_quote and row.row_id not in REQUIRED_ACTOR
                    and not _quote_in(row.actor_quote, item, articles)):
                data["actor_quote"] = ""
                changed = True
            required_time = row.row_id in REQUIRED_TIME and row.status == "supported"
            if (row.time_quote and not required_time
                    and not _quote_in(row.time_quote, item, articles)):
                data["time_quote"] = ""
                changed = True
        if changed:
            data["reason"] = (data["reason"] + " | 선택 인용 제거").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def _quote_in(quote: str, segment: Segment, articles: dict[str, str] | None) -> bool:
    """인용이 선택 구간 context 또는 같은 기사 본문에 있는지 확인한다.

    입력: quote 확인할 인용, segment 선택 구간, articles source_id→본문(없으면 context 검사).
    출력: 포함 여부. articles가 있으면 같은 기사 본문 전체를 기준으로 본다."""
    if articles is None:
        return quote in segment.context
    return quote in articles.get(segment.source_id, "")


def normalize_unknown_evidence(table: Table, candidates: dict[str, list[str]]) -> Table:
    """같은 행 후보 밖 evidence ID를 insufficient로 낮춘다.

    입력: table 근거표, candidates 항목별 허용 후보 ID. 출력: 후보 밖 ID를 비운 Table.
    다른 행 후보로 바꾸거나 의미를 추측하지 않고, 근거 없음으로 보수적으로 처리한다."""
    rows = []
    for row in table.rows:
        data = row.model_dump()
        if row.evidence_id and row.evidence_id not in candidates[row.row_id]:
            data.update(status="insufficient", evidence_id=None, actor_quote="", time_quote="",
                        reason=(data["reason"] + " | 근거 후보 밖").strip()[:500])
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def normalize_observed_status(table: Table, segments: dict[str, Segment]) -> Table:
    """전망·예정 표현을 supported observed에서 partial로 낮춘다.

    입력: table 근거표, segments 원문 구간. 출력: observed supported를 partial로 낮춘 Table.
    실제 시행이 아닌 표현을 supported로 두지 않으며, 검증 전 프로그램 차단을 줄인다."""
    rows = []
    for row in table.rows:
        data = row.model_dump()
        item = segments.get(row.evidence_id)
        if (row.row_id == "observed" and row.status == "supported" and item
                and (not re.search(OBSERVED, item.text) or re.search(FUTURE, item.text))):
            data["status"] = "partial"
            data["reason"] = (data["reason"] + " | 전망/예정 표현").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def normalize_quote_span(table: Table, segments: dict[str, Segment],
                         articles: dict[str, str] | None = None) -> Table:
    """선택 구간 밖 발언자 인용을 구간 안의 표현으로 줄인다.

    입력: table 근거표, segments 원문 구간, articles 호환용(선택).
    출력: actor_quote가 선택 구간 text에 없고 일부 토큰만 있으면 그 토큰으로 줄인 Table.
    시간 인용은 줄이지 않으며, 발언자를 추측하거나 새로 만들지 않는다."""
    rows = []
    for row in table.rows:
        item = segments.get(row.evidence_id) if row.evidence_id else None
        data = row.model_dump()
        actor = row.actor_quote.strip()
        if item is not None and actor and actor not in item.text:
            terms = [term for term in actor.split() if term and term in item.text]
            if terms:
                data["actor_quote"] = max(terms, key=len)
                data["reason"] = (data["reason"] + " | 인용 구간 내 발언자로 축약").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def normalize_policy_scope(table: Table, segments: dict[str, Segment],
                            articles: dict[str, str] | None = None) -> Table:
    """근거에 없는 정책 범위 주장을 낮춘다.

    입력: table 근거표, segments 원문 구간, articles source_id→본문(선택).
    출력: 근거에 범위 표현이 없으면 policy_scope를 unspecified로 바꾸고 supported 행을 partial로 낮춘 Table.
    범위를 추측하거나 근거를 바꾸지 않는다."""
    rows = []
    for row in table.rows:
        item = segments.get(row.evidence_id) if row.evidence_id else None
        data = row.model_dump()
        if (item is not None and row.row_id in SCOPE_ROWS
                and (row.status != "supported" or row.row_id in {"notice", "agreement", "market"})
                and row.policy_scope in SCOPE_TERMS and not _scope_in(row.policy_scope, item, articles)):
            data["policy_scope"] = "unspecified"
            if row.row_id in {"notice", "agreement"} and row.status == "supported":
                data["status"] = "partial"
            data["reason"] = (data["reason"].replace("상호관세", "관세")
                              .replace("상호 관세", "관세") + " | 정책 범위 근거 미확인").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def normalize_generic_actors(table: Table, segments: dict[str, Segment],
                             articles: dict[str, str] | None = None) -> Table:
    """일반명 분류 발언자를 근거에 있는 더 좁은 표현으로 바꾼다.

    입력: table 근거표, segments 원문 구간, articles source_id→본문(선택).
    출력: '주요 외신' 같은 일반명을 근거의 '외신' 등으로 좁히고, 근거에 표현이 없으면 supported를 partial로 낮춘 Table.
    발언자를 추측하거나 새로 만들지 않는다."""
    rows = []
    for row in table.rows:
        item = segments.get(row.evidence_id) if row.evidence_id else None
        data = row.model_dump()
        actor = row.actor_quote.strip()
        if item is not None and row.row_id in {"assessment_a", "assessment_b"} and actor in GENERIC_ACTORS:
            text = item.text + "\n" + item.context
            replacement = next((term for term in ("외신", "전문가", "관계자")
                                if term in actor and term in text), "")
            if replacement:
                data["actor_quote"] = replacement
                data["reason"] = (data["reason"].replace(actor, replacement)
                                  .replace("주요 외신", "외신")).strip()[:500]
            else:
                data["actor_quote"] = ""
                if row.status == "supported":
                    data["status"] = "partial"
                data["reason"] = (data["reason"] + " | 발언자 귀속 근거 미확인").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def _scope_in(scope: str, segment: Segment, articles: dict[str, str] | None) -> bool:
    """정책 범위 표현이 근거 원문에 있는지 확인한다.

    입력: scope 정책 범위, segment 근거 구간, articles 호환용(선택).
    출력: 선택 구간의 text·context에 범위 표현이 있는지 여부.
    기사 전체가 아니라 red_team이 보는 근거 구간을 기준으로 보수적으로 판정한다."""
    text = (segment.text + "\n" + segment.context).lower()
    return any(term.lower() in text for term in SCOPE_TERMS.get(scope, ()))


def normalize_required_actors(table: Table, segments: dict[str, Segment],
                              articles: dict[str, str] | None = None) -> Table:
    """원문에 없는 필수 발언자 인용을 근거에 있는 단일 발언자로 보정하거나 낮춘다.

    입력: table 근거표, segments 원문 구간, articles source_id→본문(선택).
    출력: 쉼표로 합쳐진 여러 발언자 중 원문과 일치하는 하나만 남긴 Table. 없으면 insufficient.
    발언자를 추측하거나 다른 기사로 바꾸지 않는다."""
    rows = []
    for row in table.rows:
        data = row.model_dump()
        item = segments.get(row.evidence_id)
        if row.row_id in REQUIRED_ACTOR and row.actor_quote and item:
            matched = _first_quote_in(row.actor_quote, item, articles, segment_only=True)
            if matched:
                if matched != row.actor_quote:
                    data["actor_quote"] = matched
                    data["reason"] = (data["reason"] + " | 발언자 인용 단일화").strip()[:500]
            else:
                data.update(status="insufficient", evidence_id=None, actor_quote="", time_quote="",
                            reason=(data["reason"] + " | 발언자 인용 미확인").strip()[:500])
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def normalize_required_times(table: Table, segments: dict[str, Segment],
                             articles: dict[str, str] | None = None) -> Table:
    """원문에 없는 필수 시점 인용을 근거에 있는 단일 시점으로 보정하거나 낮춘다.

    입력: table 근거표, segments 원문 구간, articles source_id→본문(선택).
    출력: supported observed/market의 여러 시점 중 원문과 일치하는 하나만 남긴 Table.
    일치하는 시점이 없으면 partial로 낮춘다."""
    rows = []
    for row in table.rows:
        data = row.model_dump()
        item = segments.get(row.evidence_id)
        if (item and row.row_id in REQUIRED_TIME and row.status == "supported" and row.time_quote):
            matched = _first_quote_in(row.time_quote, item, articles, segment_only=True)
            if matched:
                if matched != row.time_quote:
                    data["time_quote"] = matched
                    data["reason"] = (data["reason"] + " | 관측 시점 단일화").strip()[:500]
            else:
                data.update(status="partial", time_quote="",
                            reason=(data["reason"] + " | 관측 시점 인용 미확인").strip()[:500])
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def _first_quote_in(quote: str, segment: Segment, articles: dict[str, str] | None,
                    *, segment_only: bool = False) -> str:
    """쉼표로 합쳐진 인용에서 근거에 존재하는 가장 긴 연속 문자열을 고른다.

    입력: quote 모델 인용, segment 근거 구간, articles source_id→본문(선택),
        segment_only가 참이면 선택 구간 text만 검사한다.
    출력: 원문에 있는 전체 또는 분리된 인용 하나. 없으면 빈 문자열."""
    def contains(candidate: str) -> bool:
        """후보 인용이 검사 범위에 있는지 확인한다. 입력: candidate. 출력: 포함 여부."""
        return candidate in segment.text if segment_only else _quote_in(candidate, segment, articles)
    if contains(quote):
        return quote
    matches = [part.strip() for part in re.split(r"[,，、]", quote)
               if part.strip() and contains(part.strip())]
    return max(matches, key=len) if matches else ""


def normalize_evidence_ids(table: Table, candidates: dict[str, list[str]]) -> Table:
    """모델이 복사 중 일부 글자를 빠뜨린 근거 ID를 유일한 후보로 보정한다.

    입력: table 근거표, candidates 항목별 허용 후보 ID.
    출력: 접두사가 유일하게 일치하는 행만 보정한 새 Table. 그 외 ID는 검증에 맡긴다.
    의미·출처 추측이 아니라 같은 행의 후보 목록 안에서만 결정적으로 복원한다."""
    rows = []
    for row in table.rows:
        data = row.model_dump()
        evidence_id = row.evidence_id
        if evidence_id and evidence_id not in candidates[row.row_id]:
            matches = [key for key in candidates[row.row_id]
                       if key.startswith(evidence_id) or evidence_id.startswith(key)]
            if len(matches) == 1:
                data["evidence_id"] = matches[0]
                data["reason"] = (data["reason"] + " | 근거 ID 보정").strip()[:500]
        rows.append(Row(**data))
    return Table(rows=tuple(rows))


def validate_table(table: Table, segments: dict[str, Segment], candidates: dict[str, list[str]],
                   articles: dict[str, str] | None = None) -> list[Issue]:
    """근거 연결·원문 인용·시행 단서·정책 범위를 검사한다.

    입력: table 근거표, segments 원문 구간, candidates 항목별 허용 후보,
        articles source_id→기사 본문(선택, 있으면 인용을 기사 단위로 검사).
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
        if row.actor_quote and not _quote_in(row.actor_quote, item, articles):
            add(row.row_id, "actor_quote",
                "actor_not_in_context" if articles is None else "actor_not_in_article")
        if row.time_quote and not _quote_in(row.time_quote, item, articles):
            add(row.row_id, "time_quote",
                "time_not_in_context" if articles is None else "time_not_in_article")
        if (row.status == "supported" and row.row_id in {"notice", "assessment_a", "assessment_b"}
                and not row.actor_quote):
            add(row.row_id, "actor_quote", "actor_required")
        if row.status == "supported" and row.row_id in {"observed", "market"} and not row.time_quote:
            add(row.row_id, "time_quote", "observation_time_required")
        if (row.row_id == "observed" and row.status == "supported"
                and (not re.search(OBSERVED, item.text) or re.search(FUTURE, item.text))):
            add(row.row_id, "evidence_id", "observed_support_requires_review")
        if row.row_id == "order" and not re.search(r"서명했|서명한|서명했다", item.text):
            add(row.row_id, "evidence_id", "signature_support_requires_review")
        if row.row_id in {"notice", "agreement", "order", "scheduled", "observed"}:
            if row.status == "supported" and row.policy_scope not in {"reciprocal", "automobile"}:
                add(row.row_id, "policy_scope", "policy_scope_mismatch")
            elif (row.status == "partial"
                  and row.policy_scope not in {"unspecified", "reciprocal", "automobile"}):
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
            # 근거·인용 변경은 같은 행의 귀속·시점·부족 상태를 함께 재검사해야 한다.
            if issue.field in {"evidence_id", "actor_quote", "time_quote"}:
                allowed.setdefault(issue.row_id, set()).update(FIELDS)
            else:
                allowed.setdefault(issue.row_id, set()).update({issue.field, "status", "reason"})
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
