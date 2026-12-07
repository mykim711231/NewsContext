"""Offline report guards for typed, evidence-linked observations.

Input labels require semantic review; these guards cannot establish their truth.
No retrieval, LLM calls, KG mutation, or approval is performed here.
"""
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field

from .contracts import Contract


class Observation(Contract):
    """의미 검토를 거쳐 전달할 근거 라벨.

    입력: evidence_id, source_group 원출처 그룹, section 본문 구분, available_at 버전 가용시각(선택),
        kind 유형, stage 단계, actor 발언자(선택). 출력: 변경 불가 라벨 객체. 라벨 자체의 진실은 검증하지 않는다."""
    evidence_id: str = Field(min_length=1)
    source_group: str = Field(min_length=1)
    section: Literal["body", "official", "ai_summary", "recommendation"]
    available_at: AwareDatetime | None = None
    kind: Literal["statement", "policy", "correction", "interpretation", "reaction"]
    stage: Literal["not_applicable", "announced", "confirmed", "scheduled", "observed"]
    actor: str | None = None


class Conclusion(Contract):
    """보고서 결론과 지지 근거의 연결 계약.

    입력: evidence_ids, kind/stage/actor, 정정 대상·ID(선택),
        causal_effect_claimed/audience_awareness_claimed/independent_confirmation_claimed 단정 여부.
    출력: 변경 불가 결론 객체. 실제 검사와 승인은 별도다."""
    evidence_ids: tuple[str, ...] = Field(min_length=1)
    kind: Literal["statement", "policy", "correction", "interpretation", "reaction"]
    stage: Literal["not_applicable", "announced", "confirmed", "scheduled", "observed"]
    actor: str | None = None
    correction_target: Literal["article", "official_document"] | None = None
    correction_target_id: str | None = None
    causal_effect_claimed: bool = False
    audience_awareness_claimed: bool = False
    independent_confirmation_claimed: bool = False


def check_conclusion(
    conclusion: Conclusion, evidence: tuple[Observation, ...], cutoff: datetime,
) -> tuple[str, ...]:
    """결론의 근거·단계·귀속·시간 제한을 확인한다.

    입력: conclusion 결론, evidence 근거 라벨 튜플, cutoff 시간대가 있는 기준 시각.
    출력: 정렬된 오류 코드 튜플(없으면 빈 튜플); 승인 결정은 하지 않는다.
    중복 근거 ID·시간대 없는 cutoff는 ValueError다. 가용시각 부재는 역사 재현을 막으며 사실 오류를 뜻하지 않는다."""
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("cutoff must be timezone-aware")
    by_id = {item.evidence_id: item for item in evidence}
    if len(by_id) != len(evidence):
        raise ValueError("duplicate evidence ID")
    issues = set()
    selected = []
    for evidence_id in dict.fromkeys(conclusion.evidence_ids):
        item = by_id.get(evidence_id)
        if item is None:
            issues.add("unknown_evidence")
            continue
        if item.section not in {"body", "official"}:
            issues.add("non_primary_section")
            continue
        if item.available_at is None or item.available_at > cutoff:
            issues.add("historical_availability_unverified")
            continue
        selected.append(item)
    matching = [item for item in selected if item.kind == conclusion.kind]
    if not matching:
        issues.add("unsupported_kind")
    if conclusion.kind == "policy" and conclusion.stage == "not_applicable":
        issues.add("policy_stage_required")
    if conclusion.stage != "not_applicable" and not any(
        item.stage == conclusion.stage for item in matching
    ):
        issues.add("unsupported_stage")
    if conclusion.kind in {"statement", "interpretation"}:
        if not conclusion.actor or not any(item.actor == conclusion.actor for item in matching):
            issues.add("unsupported_attribution")
    if conclusion.kind == "correction":
        if not conclusion.correction_target or not conclusion.correction_target_id:
            issues.add("unlinked_correction")
        else:
            issues.add("correction_link_requires_semantic_review")
    if conclusion.causal_effect_claimed:
        issues.add("news_cannot_identify_causal_effect")
    if conclusion.audience_awareness_claimed:
        issues.add("news_cannot_measure_audience_awareness")
    if conclusion.independent_confirmation_claimed and len({x.source_group for x in matching}) < 2:
        issues.add("insufficient_independent_sources")
    return tuple(sorted(issues))
