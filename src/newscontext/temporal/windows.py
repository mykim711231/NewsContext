"""시행·발효 절의 작은 시간 후보만 제공한다. 상태 분류·날짜 정규화는 하지 않는다."""
import re

from newscontext.com.contracts import sha256
from newscontext.temporal.probe import Candidate, TIME_PATTERNS, Stages, Times, check_stages


def action_windows(candidate: Candidate) -> list[dict]:
    """시행·발효 표현 주변을 원문 위치로 자른다.

    입력: candidate 고정 문단. 출력: window_id/text/start/end 목록(위치는 문단 기준).
    앞선 날짜 중 가까운 표현부터 절 끝까지 남기는 휴리스틱이며 사건 관계의 정답 판정은 아니다."""
    text = candidate.segment.text
    result = []
    for index, action in enumerate(re.finditer(r"(?:발효|시행)(?!\s*(?:령|규칙|규정|방안|방침|일|시점|계획))", text)):
        before = text[:action.start()]
        boundaries = [m.end() for m in re.finditer(r"[,。.!?\n]|[“”\"]", before)]
        start = boundaries[-1] if boundaries else 0
        dates = list(re.finditer(TIME_PATTERNS["date"], text[start:action.start()]))
        if dates:
            start += dates[-1].start()
            prefix = re.search(r"(?:지난|오는|같은\s*달)\s*$", text[:start])
            if prefix:
                start = prefix.start()
        boundary = re.search(r"[,。.!?\n]|[“”\"]", text[action.end():])
        end = action.end() + boundary.start() if boundary else len(text)
        result.append(dict(window_id=f"{candidate.candidate_id}:w{index}", start=start, end=end,
                           text=text[start:end]))
    return result


def window_options(candidate: Candidate) -> dict[str, dict]:
    """작은 시행 절 안의 시간 표현에 ID를 부여한다.

    입력: candidate 원문 후보. 출력: {ID: window_id/kind/text/start/end}.
    위치는 원문 문단 기준이며 앞뒤 시장 문단은 포함하지 않는다."""
    result = {}
    for window in action_windows(candidate):
        for kind, pattern in TIME_PATTERNS.items():
            for match in re.finditer(pattern, window["text"]):
                # 해석 규칙 변경 뒤에도 예전 ID가 다른 표현을 가리키지 않도록 내용·위치를 묶는다.
                identity = (candidate.segment.evidence_id, window["start"], window["end"],
                            kind, match.start(), match.end(), match.group())
                key = f"{window['window_id']}:t{sha256(repr(identity).encode())[:12]}"
                result[key] = dict(window_id=window["window_id"], kind=kind, text=match.group(),
                                   start=window["start"]+match.start(), end=window["start"]+match.end())
    return result


def unique_window_times(candidates: tuple[Candidate, ...]) -> Times:
    """단일 절·단일 시점 후보만 프로그램으로 선택한다.

    입력: candidates 고정 원문 후보. 출력: Times. 후보가 없거나 여러 개면 빈 선택으로 남긴다.
    연월일을 보충하거나 여러 표현의 의미 관계를 추정하지 않는다."""
    from newscontext.temporal.probe import TimeRow

    rows = []
    for candidate in candidates:
        options = window_options(candidate)
        keys = tuple(options) if len(action_windows(candidate)) == 1 and len(options) == 1 else ()
        rows.append(TimeRow(candidate_id=candidate.candidate_id, time_ids=keys))
    return Times(rows=tuple(rows))


def check_window_times(times: Times, candidates: tuple[Candidate, ...]) -> list[str]:
    """다른 후보·절의 시간 혼합과 관계 미확정을 표시한다.

    입력: times 선택 결과, candidates 고정 후보. 출력: 오류/검토 필요 코드 목록.
    단일 표현을 골라도 의미 지지·생략된 조건·시간대·정확한 연월일은 별도 검토 대상이다."""
    by_id = {c.candidate_id: c for c in candidates}
    if sorted(row.candidate_id for row in times.rows) != sorted(by_id):
        return ["candidate_membership"]
    issues = []
    for row in times.rows:
        options = window_options(by_id[row.candidate_id])
        if len(set(row.time_ids)) != len(row.time_ids) or not set(row.time_ids) <= options.keys():
            issues.append(f"{row.candidate_id}:unknown_or_duplicate_window_time")
            continue
        selected = [options[key] for key in row.time_ids]
        if not selected:
            issues.append(f"{row.candidate_id}:effective_time_unresolved")
        if len({x["window_id"] for x in selected}) > 1:
            issues.append(f"{row.candidate_id}:multiple_action_windows")
        if len([x for x in selected if x["kind"] == "date" and re.search(r"\d", x["text"])]) > 1:
            issues.append(f"{row.candidate_id}:multiple_effective_dates")
    return issues


def run_window_selection(generate, candidates: tuple[Candidate, ...], stages: Stages) -> dict:
    """검사한 분류를 재사용하고 작은 절의 시간만 한 번 선택한다.

    입력: generate(단계명,요청→응답) 함수, candidates 고정 후보, stages 이전 분류.
    출력: 분류·시점·오류·검토 상태. 원문 버전의 부모 실행 대조는 실행 도구가 담당한다."""
    issues = check_stages(stages, candidates)
    if issues:
        return dict(stages=stages.model_dump(mode="json"), times=None, issues=issues, status="blocked")
    request = dict(schema=Times.model_json_schema(), candidates=[dict(
        candidate_id=c.candidate_id, windows=action_windows(c), time_options=window_options(c)) for c in candidates])
    times = Times.model_validate(generate("locate_window_time", request))
    issues = check_window_times(times, candidates)
    return dict(stages=stages.model_dump(mode="json"), times=times.model_dump(mode="json"), issues=issues,
                status="blocked" if issues else "awaiting_verification")
