"""정책명 선택→구조 검사→같은 시행 사건 여부 확인을 연결하는 작은 LangGraph."""
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from newscontext.temporal.link_contracts import EventRelation, LinkInput, LinkProof, PolicySelection
from newscontext.temporal.link_validation import propose_previous_link


class LinkState(TypedDict):
    """연결 검토 실행 상태. 입력: 정책명·근거·관계·오류·상태. 출력: 직렬화 가능한 노드 상태."""
    policy: str | None
    proof: dict | None
    relation: str | None
    issues: list[str]
    status: str


def run_link_probe(generate: Callable[[str, dict], dict], basis: LinkInput, stage: str) -> dict:
    """원문 반복 정책명과 두 문장의 사건 관계를 최대 두 번 판단한다.

    입력: generate(단계명,요청→응답) 함수, basis 고정 원문, stage 이전 분류.
    출력: 정책명·연결 근거·관계·검토 상태. 단계별 재시도·자동 승인·날짜 정규화는 없다."""
    if stage != "implemented":
        return dict(policy=None, proof=None, relation=None, issues=["parent_stage_not_implemented"], status="blocked")

    def identify(state):
        """정책명만 고른다. 입력: state. 출력: 정책명 또는 형식 오류 변경분."""
        try:
            selected = PolicySelection.model_validate(generate("policy_anchor", dict(
                schema=PolicySelection.model_json_schema(), text=basis.text)))
        except ValidationError:
            return dict(policy=None, issues=["invalid_policy_output"], status="blocked")
        return dict(policy=selected.policy_quote)

    def propose(state):
        """프로그램 검사로 연결 후보를 만든다. 입력: state 정책명. 출력: 근거·차단 사유·상태 변경분."""
        proof, issues = propose_previous_link(basis, state["policy"], stage)
        return dict(proof=proof.model_dump(mode="json") if proof else None, issues=issues,
                    status="review_relation" if proof else "blocked")

    def review(state):
        """동일 시행 사건 여부만 확인한다. 입력: state 근거. 출력: 의미 판단·상태 변경분."""
        proof = LinkProof.model_validate(state["proof"])
        try:
            relation = EventRelation.model_validate(generate("event_relation", dict(
                schema=EventRelation.model_json_schema(), policy_quote=proof.policy_quote,
                reference=proof.reference.text, target=proof.target.text)))
        except ValidationError:
            return dict(relation=None, issues=["invalid_relation_output"], status="blocked")
        supported = relation.relation == "same_effective_event"
        return dict(relation=relation.relation, issues=[] if supported else ["semantic_relation_not_supported"],
                    status="awaiting_verification" if supported else "blocked")

    graph = StateGraph(LinkState)
    graph.add_node("identify", identify)
    graph.add_node("propose", propose)
    graph.add_node("review", review)
    graph.add_edge(START, "identify")
    graph.add_conditional_edges("identify", lambda s: "stop" if s["issues"] else "next",
                                {"stop": END, "next": "propose"})
    graph.add_conditional_edges("propose", lambda s: "stop" if s["issues"] else "next",
                                {"stop": END, "next": "review"})
    graph.add_edge("review", END)
    return graph.compile().invoke(dict(policy=None, proof=None, relation=None, issues=[], status="started"))
