"""사람 검토 결정 계약과 LangGraph interrupt 값 정리 헬퍼. I/O는 하지 않는다."""
from typing import Literal

from pydantic import Field

from .contracts import Contract

ReviewStatus = Literal["approved", "rejected", "held"]


class ReviewDecision(Contract):
    """LangGraph interrupt를 재개할 때 사람이 제출하는 결정.

    입력: decision 승인/거절/보류, reviewer 검토자 식별자, note 검토 사유(선택).
    출력: 형식을 검사한 변경 불가 결정 객체. 승인도 공개·DB 쓰기를 자동 수행하지 않는다."""
    decision: ReviewStatus
    reviewer: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)


def review_request(kind: str, state: dict, *, summary: dict | None = None) -> dict:
    """interrupt에 넘길 JSON 직렬화 가능한 검토 요청을 만든다.

    입력: kind 실행 종류, state 현재 그래프 상태, summary 선택 요약 값.
    출력: 검토 종류·상태·시도·오류·요약만 담은 사전. 모델 객체·원문·비밀값은 넣지 않는다."""
    # payload는 interrupt 재실행 때도 같아야 하므로 상태에서만 계산하고 외부 I/O를 넣지 않는다.
    return {
        "kind": kind,
        "status": state.get("status"),
        "attempt": state.get("attempt"),
        "errors": list(state.get("errors") or state.get("issues") or []),
        "summary": summary or {},
        "instruction": "결정을 제출하면 같은 thread_id로 Command(resume=...)를 호출한다.",
    }


def review_update(decision: ReviewDecision) -> dict:
    """검토 결정을 그래프 상태 변경분으로 바꾼다.

    입력: decision 검증된 검토 결정. 출력: review 사전과 최종 status를 담은 변경분.
    상태값은 approved/rejected/held이며 부수 효과(공개·DB 쓰기)를 실행하지 않는다."""
    return {"review": decision.model_dump(), "status": decision.decision}


def strip_interrupts(state: dict) -> dict:
    """invoke 결과에서 직렬화 불가능한 __interrupt__를 분리한다.

    입력: state LangGraph invoke 결과 사전. 출력: __interrupt__를 뺀 상태 사전.
    interrupt가 있었으면 그 payload를 단일 값 또는 목록으로 review_request에 넣는다."""
    # __interrupt__에는 Interrupt 객체가 들어 있어 JSON 저장 전에 payload만 분리한다.
    payloads = [item.value for item in state.get("__interrupt__", ())]
    clean = {key: value for key, value in state.items() if key != "__interrupt__"}
    if payloads:
        clean["review_request"] = payloads[0] if len(payloads) == 1 else payloads
    return clean
