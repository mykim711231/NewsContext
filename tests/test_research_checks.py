"""Adversarial synthetic cases inspired by web findings, not live-news accuracy tests."""
from datetime import datetime, timezone

import pytest

from newscontext.com.research_checks import Conclusion, Observation, check_conclusion

NOW = datetime(2025, 8, 7, tzinfo=timezone.utc)


def observation(**changes):
    return Observation.model_validate(dict(
        evidence_id="e1", source_group="primary-1", section="body", available_at=NOW,
        kind="statement", stage="not_applicable", actor="speaker", **changes,
    ))


@pytest.mark.parametrize("evidence_changes,conclusion,expected", [
    ({}, dict(kind="policy", stage="confirmed"), "unsupported_kind"),
    (dict(kind="policy", stage="scheduled"), dict(kind="policy", stage="observed"), "unsupported_stage"),
    ({}, dict(actor="newspaper"), "unsupported_attribution"),
    (dict(section="ai_summary"), {}, "non_primary_section"),
    (dict(section="recommendation"), {}, "non_primary_section"),
    (dict(available_at=None), {}, "historical_availability_unverified"),
    (dict(available_at=datetime(2025, 8, 11, tzinfo=timezone.utc)), {},
     "historical_availability_unverified"),
    ({}, dict(causal_effect_claimed=True), "news_cannot_identify_causal_effect"),
    ({}, dict(audience_awareness_claimed=True), "news_cannot_measure_audience_awareness"),
    ({}, dict(independent_confirmation_claimed=True), "insufficient_independent_sources"),
    (dict(kind="correction"), dict(kind="correction"), "unlinked_correction"),
    ({}, dict(evidence_ids=("invented",)), "unknown_evidence"),
    (dict(kind="policy"), dict(kind="policy"), "policy_stage_required"),
])
def test_adversarial_outputs(evidence_changes, conclusion, expected):
    base = observation().model_dump()
    base.update(evidence_changes)
    candidate = dict(evidence_ids=("e1",), kind="statement", stage="not_applicable", actor="speaker")
    candidate.update(conclusion)
    assert expected in check_conclusion(Conclusion(**candidate), (Observation(**base),), NOW)


@pytest.mark.parametrize("kind,stage,actor", [
    ("statement", "not_applicable", "speaker"),
    ("interpretation", "not_applicable", "speaker"),
    ("policy", "announced", None), ("policy", "confirmed", None),
    ("policy", "scheduled", None), ("policy", "observed", None),
    ("reaction", "observed", None),
])
def test_supported_output_is_not_blocked(kind, stage, actor):
    item = observation().model_copy(update=dict(kind=kind, stage=stage, actor=actor))
    result = Conclusion(evidence_ids=("e1",), kind=kind, stage=stage, actor=actor)
    assert check_conclusion(result, (item,), NOW) == ()


def test_wire_copies_are_not_independent():
    first = observation()
    second = first.model_copy(update=dict(evidence_id="e2"))
    result = Conclusion(evidence_ids=("e1", "e2"), kind="statement", stage="not_applicable",
                        actor="speaker", independent_confirmation_claimed=True)
    assert "insufficient_independent_sources" in check_conclusion(result, (first, second), NOW)


def test_linked_correction_still_needs_review():
    item = observation().model_copy(update=dict(kind="correction"))
    result = Conclusion(evidence_ids=("e1",), kind="correction", stage="not_applicable",
                        correction_target="official_document", correction_target_id="doc-v1")
    assert check_conclusion(result, (item,), NOW) == ("correction_link_requires_semantic_review",)
