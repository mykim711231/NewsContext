"""LangGraph HITL(사람 승인·재개) 최소 예제. 사람 승인이 필요할 때만 사용한다.

이 프로젝트(ADR-015)는 사람 승인 게이트를 쓰지 않으므로 참고용이다.
실행에는 langgraph와 checkpointer가 필요하다.
"""
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict):
    """HITL 예제 상태."""

    draft: str
    approved: bool


def generate(state: State) -> dict:
    """초안을 만든다. 실제로는 모델 호출이 들어가는 자리다."""
    return {"draft": "초안"}


def review(state: State) -> dict:
    """사람 결정을 기다린다. interrupt 앞에는 부수 효과를 두지 않는다."""
    decision = interrupt({"draft": state["draft"]})
    return {"approved": bool(decision)}


def build():
    """생성→승인 그래프를 만든다. 같은 thread_id로 재개할 수 있다."""
    graph = StateGraph(State)
    graph.add_node("generate", generate)
    graph.add_node("review", review)
    graph.add_edge(START, "generate")
    graph.add_edge("generate", "review")
    graph.add_edge("review", END)
    return graph.compile(checkpointer=InMemorySaver())


if __name__ == "__main__":
    app = build()
    config = {"configurable": {"thread_id": "demo"}}
    print(app.invoke({"draft": "", "approved": False}, config))
    print(app.invoke(Command(resume=True), config))
