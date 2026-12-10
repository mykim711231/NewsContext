"""문장 간 정책 시점 연결의 최소 입력·근거·의미 판단 계약."""
from typing import Literal

from pydantic import Field

from newscontext.com.contracts import Contract


class LinkInput(Contract):
    """연결을 검사할 고정 원문 구간.

    입력: candidate_id/source_id/evidence_id/원문 version_hash, text 구간, source_start 원문 내 시작 위치.
    출력: 변경 불가 입력. 원문 manifest와의 대조는 호출 경계에서 수행한다."""
    candidate_id: str
    source_id: str
    evidence_id: str
    version_hash: str
    text: str = Field(min_length=1)
    source_start: int = Field(ge=0)


class TextSpan(Contract):
    """고정 구간에서 직접 선택한 문구.

    입력: start/end 구간 내부 Unicode 위치 [시작,끝), text 문구. 출력: 변경 불가 인용 객체."""
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1)


class PolicySelection(Contract):
    """모델이 선택할 단일 정책 명칭.

    입력: policy_quote 원문의 구체적 정책명/None. 출력: 날짜 추론이 없는 정책명 선택 객체."""
    policy_quote: str | None = Field(max_length=80)


class EventRelation(Contract):
    """두 문장이 같은 시행 사건을 설명하는지의 의미 판단.

    입력: relation 동일 시행 사건/다른 사건/불확실. 출력: 모델 판단 객체. 의미 정확성은 별도 평가한다."""
    relation: Literal["same_effective_event", "different_event", "uncertain"]


class LinkProof(Contract):
    """날짜와 두 정책 문장을 연결하는 추적 가능한 근거.

    입력: basis 원문, policy_quote 정책명, reference/target 문장, time_span 날짜 구간.
    출력: 연결 검토 자료. 완전한 날짜나 정책의 최종 상태를 만들지 않는다."""
    basis: LinkInput
    policy_quote: str
    reference: TextSpan
    target: TextSpan
    time_span: TextSpan
