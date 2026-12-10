"""근거표 결과를 검토용 Markdown으로 결정적으로 렌더한다."""
from newscontext.report.contracts import SLOTS, Source, Table


def render_report(result: dict, sources: tuple[Source, ...]) -> str:
    """고정 원문과 근거표로 검토용 Markdown을 구성한다.

    입력: result 실행 결과, sources 원문·출처 튜플.
    출력: Markdown 문자열. 원문·차단 사유를 표시하며 입력을 수정하거나 사실을 추가하지 않는다."""
    state = result["state"]
    by_id = {s.source_id: s for s in sources}
    lines = ["# 저장 원문 근거 보고서", "", f"검토 상태: {state['status']}", "", *result["limitations"], ""]
    verification = state.get("verification")
    if verification:
        lines.extend(["## LLM 적대 검증", f"- 모드: {verification.get('mode')}",
                      f"- 판정: {verification.get('final_decision')}",
                      f"- 자동 공개 허용: {verification.get('activation_allowed')}", ""])
    if state.get("coverage"):
        # 커버리지 미달은 승인 대신 검토 필요로 끝낸다. 빈 보고서를 승인으로 오인하지 않게 표시한다.
        lines.extend(["## 커버리지 미달", *[f"- {gap}" for gap in state["coverage"]], ""])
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
