"""역할 분리 적대 검증·섀도 측정의 순수 집계와 기록 단위 테스트. 실제 모델은 호출하지 않는다."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from newscontext.verification.arbiter import (
    build_record, summarize_shadow, verification_request,
)
from newscontext.com.llm import make_chat_model, settings_from
from newscontext.ontology.pilot import prune_examples
from newscontext.verification.gate import failed_example_ids
from newscontext.verification.roles import RoleCallers
from newscontext.verification.contracts import RoleDraft, RoleReport, ShadowCase, ShadowCaseResult
from newscontext.verification.runtime import (
    load_verification_record, ontology_target, report_target, run_shadow_measurement,
    run_verification, verifier_error_count, write_verification_record,
)

PROMPT_HASH = "0" * 64
PASS_ONTOLOGY = {
    "scope_auditor": ({"scope": "PASS"}, ()),
    "causal_auditor": ({"causal_direction": "PASS"}, ()),
    "semantic_auditor": ({"semantic_support": "PASS"}, ()),
    "redundancy_auditor": ({"redundancy_boundary": "PASS"}, ()),
    "modality_auditor": ({"modality_time": "PASS"}, ()),
    "red_team": ({}, ()),
}


def _raw_report(role: str, verdicts: dict[str, str], findings: tuple[str, ...] = ()) -> dict:
    """역할 caller 반환값을 만든다. 입력: 역할·검사 판정·소견. 출력: RoleReport 필드 사전."""
    return {
        "model_id": "fake-model",
        "prompt_hash": PROMPT_HASH,
        "blind_context": True,
        "self_check": False,
        "checks": [{"check_id": key, "verdict": value, "evidence": "span", "reason": "합성"}
                   for key, value in verdicts.items()],
        "findings": list(findings),
    }


def _callers(spec: dict[str, tuple[dict[str, str], tuple[str, ...]]]):
    """역할별 고정 응답 caller 묶음을 만든다. 입력: 역할→(판정, 소견). 출력: 역할→caller."""
    def make(role: str, verdicts: dict[str, str], findings: tuple[str, ...]):
        def caller(_role: str, _request: dict) -> dict:
            return _raw_report(role, verdicts, findings)
        return caller
    return {role: make(role, verdicts, findings) for role, (verdicts, findings) in spec.items()}


def _record(kind: str, spec, *, mode="live", run_id="run-1"):
    """검증 기록을 만든다. 입력: 대상 종류·역할 명세·mode·run_id. 출력: VerificationRecord."""
    return run_verification(kind, {"sample": True}, {"evidence": "e"},
                            _callers(spec), mode=mode, run_id=run_id,
                            rubric_version="adr-015-v1", created_at="2026-12-09T00:00:00+00:00")


def test_all_pass_live_is_verified_and_activated():
    record = _record("ontology", PASS_ONTOLOGY)
    assert record.final_decision == "verified"
    assert record.activation_allowed is True
    assert record.missing_checks == ()
    assert len(record.verification_id) == 24
    assert len(record.target_hash) == 64


def test_reversed_causal_direction_is_not_activated():
    spec = {**PASS_ONTOLOGY, "causal_auditor": ({"causal_direction": "FAIL"}, ("방향 반대",))}
    record = _record("ontology", spec)
    assert record.final_decision == "needs_revision"
    assert record.activation_allowed is False
    assert "causal_direction" in record.reason


def test_scope_out_example_is_not_activated():
    spec = {**PASS_ONTOLOGY, "scope_auditor": ({"scope": "FAIL"}, ())}
    record = _record("ontology", spec)
    assert record.final_decision == "needs_revision"
    assert record.activation_allowed is False


def test_missing_required_check_blocks():
    spec = dict(PASS_ONTOLOGY)
    spec.pop("semantic_auditor")
    record = _record("ontology", spec)
    assert record.final_decision == "blocked"
    assert "semantic_support" in record.missing_checks


def test_unknown_verdict_is_not_verified():
    spec = {**PASS_ONTOLOGY, "modality_auditor": ({"modality_time": "UNKNOWN"}, ())}
    record = _record("ontology", spec)
    assert record.final_decision == "needs_revision"
    assert record.activation_allowed is False


def test_red_team_finding_overrides_pass():
    spec = {**PASS_ONTOLOGY, "red_team": ({}, ("범위 밖 사례",))}
    record = _record("ontology", spec)
    assert record.final_decision == "needs_revision"
    assert record.red_team_overrides == ("범위 밖 사례",)
    assert record.activation_allowed is False


def test_role_cannot_report_unassigned_check():
    spec = {**PASS_ONTOLOGY, "scope_auditor": ({"causal_direction": "PASS"}, ())}
    record = _record("ontology", spec)
    assert record.final_decision == "blocked"
    assert "unexpected_check" in record.reason


def test_shadow_mode_never_activates():
    record = _record("ontology", PASS_ONTOLOGY, mode="shadow")
    assert record.final_decision == "verified"
    assert record.activation_allowed is False


def test_report_checks_cover_citation_and_coverage():
    spec = {
        "causal_auditor": ({"causal_no_overclaim": "PASS"}, ()),
        "citation_auditor": ({"citation_span": "PASS", "semantic_support": "PASS"}, ()),
        "modality_auditor": ({"modality": "PASS"}, ()),
        "contradiction_auditor": ({"contradiction_limits": "PASS"}, ()),
        "coverage_auditor": ({"coverage": "PASS"}, ()),
        "red_team": ({}, ()),
    }
    record = _record("report", spec)
    assert record.final_decision == "verified"
    assert record.activation_allowed is True


def test_record_is_content_addressed_and_append_only(tmp_path):
    record = _record("ontology", PASS_ONTOLOGY)
    path = write_verification_record(tmp_path, record)
    assert path == tmp_path / f"verification-{record.verification_id}.json"
    assert load_verification_record(path) == record
    assert write_verification_record(tmp_path, record) == path
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="conflict"):
        write_verification_record(tmp_path, record)


def test_summarize_shadow_requires_bad_fail_and_no_false_fail():
    good = ShadowCaseResult(case_id="g1", expected="known_good",
                            final_decision="verified", activation_allowed=True)
    bad = ShadowCaseResult(case_id="b1", expected="known_bad",
                           final_decision="needs_revision", activation_allowed=False)
    passed = summarize_shadow("v1", (bad, good))
    assert passed.activation_allowed is True
    assert passed.false_fail == 0
    leaked = ShadowCaseResult(case_id="b2", expected="known_bad",
                              final_decision="verified", activation_allowed=True)
    failed = summarize_shadow("v1", (bad, leaked, good))
    assert failed.activation_allowed is False
    assert failed.known_bad_failed == 1
    noisy = ShadowCaseResult(case_id="g2", expected="known_good",
                             final_decision="needs_revision", activation_allowed=False)
    over = summarize_shadow("v1", (bad, good, noisy), max_false_fail=0)
    assert over.false_fail == 1
    assert over.activation_allowed is False


def test_run_shadow_measurement_maps_cases_through_verifier():
    cases = (ShadowCase(case_id="bad", target_kind="ontology", target={}, expected="known_bad"),
             ShadowCase(case_id="good", target_kind="ontology", target={}, expected="known_good"))

    def verifier(case):
        decision = "needs_revision" if case.expected == "known_bad" else "verified"
        return SimpleNamespace(final_decision=decision, activation_allowed=False,
                               roles=(), missing_checks=())

    result = run_shadow_measurement(cases, verifier, rubric_version="v1")
    assert result.known_bad_total == 1 and result.known_good_total == 1
    assert result.activation_allowed is True


def test_verification_request_lists_required_checks_and_constraints():
    request = verification_request("ontology", {"types": []}, {"evidence": "e"},
                                    rubric_version="v1", mode="shadow")
    assert set(request["required_checks"]) == {
        "causal_direction", "scope", "semantic_support", "redundancy_boundary", "modality_time"}
    assert request["role_checks"]["causal_auditor"] == ["causal_direction"]
    assert any("근거 없는 PASS" in item for item in request["constraints"])


def test_adapters_extract_targets():
    assert ontology_target({"proposal": {"types": [1]}}) == {"types": [1]}
    assert ontology_target({"proposal": None}) == {}
    assert report_target({"state": {"table": {"rows": []}}}) == {"rows": []}
    assert report_target({}) == {}


def test_build_record_is_deterministic_for_same_identity():
    roles = tuple(RoleReport.model_validate({**_raw_report(role, verdicts, findings), "role": role})
                  for role, (verdicts, findings) in PASS_ONTOLOGY.items())
    first = build_record("ontology", {"a": 1}, roles, mode="live", run_id="r1",
                         rubric_version="v1", created_at="t1")
    second = build_record("ontology", {"a": 1}, roles, mode="live", run_id="r1",
                          rubric_version="v1", created_at="t2")
    assert first.verification_id == second.verification_id
    assert first.created_at != second.created_at


def test_verifier_errors_invalidate_measurement():
    bad_invalid = ShadowCaseResult(case_id="b1", expected="known_bad",
                                   final_decision="blocked", activation_allowed=False,
                                   verifier_errors=3)
    good = ShadowCaseResult(case_id="g1", expected="known_good",
                            final_decision="verified", activation_allowed=False)
    measurement = summarize_shadow("v1", (bad_invalid, good))
    assert measurement.activation_allowed is False
    assert "검증 불완전" in measurement.reason
    assert measurement.known_bad_failed == 0


def test_missing_checks_is_invalid_not_detection():
    bad_missing = ShadowCaseResult(case_id="b1", expected="known_bad",
                                   final_decision="blocked", activation_allowed=False,
                                   missing_checks=5)
    good = ShadowCaseResult(case_id="g1", expected="known_good",
                            final_decision="verified", activation_allowed=True)
    measurement = summarize_shadow("v1", (bad_missing, good))
    assert measurement.activation_allowed is False
    assert "검증 불완전" in measurement.reason
    assert measurement.known_bad_failed == 0


def test_verifier_error_count_only_counts_failure_reasons():
    failure = RoleReport.model_validate({
        "role": "scope_auditor", "model_id": "m", "prompt_hash": PROMPT_HASH,
        "checks": [{"check_id": "scope", "verdict": "UNKNOWN",
                    "reason": "verifier error: OpenAIPermissionDeniedError"}]})
    semantic = RoleReport.model_validate({
        "role": "scope_auditor", "model_id": "m", "prompt_hash": PROMPT_HASH,
        "checks": [{"check_id": "scope", "verdict": "UNKNOWN", "reason": "근거가 약함"}]})
    failed = build_record("ontology", {"a": 1}, (failure,), mode="shadow", run_id="r",
                          rubric_version="v1", created_at="t")
    judged = build_record("ontology", {"a": 1}, (semantic,), mode="shadow", run_id="r",
                          rubric_version="v1", created_at="t")
    assert verifier_error_count(failed) == 1
    assert verifier_error_count(judged) == 0


def test_shadow_measurement_aborts_on_verifier_error():
    failure = RoleReport.model_validate({
        "role": "scope_auditor", "model_id": "m", "prompt_hash": PROMPT_HASH,
        "checks": [{"check_id": "scope", "verdict": "UNKNOWN", "reason": "verifier error: X"}]})
    record = build_record("ontology", {"a": 1}, (failure,), mode="shadow",
                          run_id="r", rubric_version="v1", created_at="t")
    calls = []

    def verifier(case):
        calls.append(case.case_id)
        return record

    cases = (ShadowCase(case_id="bad1", target_kind="ontology", target={}, expected="known_bad"),
             ShadowCase(case_id="bad2", target_kind="ontology", target={}, expected="known_bad"))
    measurement = run_shadow_measurement(cases, verifier, rubric_version="v1")
    assert calls == ["bad1"]
    assert measurement.aborted is True
    assert measurement.aborted_case == "bad1"
    assert measurement.activation_allowed is False


def test_prune_examples_removes_examples_and_empty_definitions():
    proposal = {
        "types": [
            {"name": "A", "examples": [{"excerpt_id": "aaaaaaaaaaaa"},
                                        {"excerpt_id": "bbbbbbbbbbbb"}]},
            {"name": "B", "examples": [{"excerpt_id": "aaaaaaaaaaaa"}]},
        ],
        "relations": [{"name": "r", "examples": [{"excerpt_id": "bbbbbbbbbbbb"}]}],
    }
    pruned, removed = prune_examples(proposal, {"aaaaaaaaaaaa"})
    assert removed == ["aaaaaaaaaaaa"]
    assert [item["name"] for item in pruned["types"]] == ["A"]
    assert [ex["excerpt_id"] for ex in pruned["types"][0]["examples"]] == ["bbbbbbbbbbbb"]
    assert pruned["relations"][0]["name"] == "r"
    assert proposal["types"][0]["examples"][0]["excerpt_id"] == "aaaaaaaaaaaa"


def test_failed_example_ids_only_reads_non_pass_evidence():
    record = build_record("ontology", {"a": 1}, (
        RoleReport.model_validate({
            "role": "scope_auditor", "model_id": "m", "prompt_hash": PROMPT_HASH,
            "checks": [{"check_id": "scope", "verdict": "FAIL",
                        "reason": "out of scope aaaaaaaaaaaa"}]}),
        RoleReport.model_validate({
            "role": "red_team", "model_id": "m", "prompt_hash": PROMPT_HASH,
            "findings": ["weak bbbbbbbbbbbb"]}),
        RoleReport.model_validate({
            "role": "semantic_auditor", "model_id": "m", "prompt_hash": PROMPT_HASH,
            "checks": [{"check_id": "semantic_support", "verdict": "PASS",
                        "reason": "ok cccccccccccc"}]}),
    ), mode="shadow", run_id="r", rubric_version="v1", created_at="t")
    ids = failed_example_ids(record)
    assert "aaaaaaaaaaaa" in ids
    assert "bbbbbbbbbbbb" in ids
    assert "cccccccccccc" not in ids


def test_role_prompt_requires_excerpt_ids_for_failures():
    caller = RoleCallers(model=None, model_id="m", target_kind="ontology", output=Path("."))
    prompt = caller._system_prompt("scope_auditor", ("scope",))
    assert "excerpt_id(12자리)" in prompt


def test_ollama_json_mode_forces_format():
    settings = settings_from({"LLM_PROVIDER": "ollama_cloud", "OLLAMA_CLOUD_MODEL": "demo",
                              "OLLAMA_API_KEY": "synthetic"})
    assert getattr(make_chat_model(settings, json_mode=True), "format", None) == "json"
    assert getattr(make_chat_model(settings), "format", None) is None


def test_findings_only_assigned_role_fails_after_retry(tmp_path):
    caller = RoleCallers(model=None, model_id="m", target_kind="ontology", output=tmp_path)
    result = caller._finish("causal_auditor", ("causal_direction",),
                            RoleDraft(findings=("x",)), "0" * 64,
                            retry=lambda: RoleDraft(findings=("y",)))
    assert result["checks"] == []
    assert "empty output" in result["findings"][0]


def test_parse_text_extracts_json_from_prose():
    text = '설명\n{"checks": [], "findings": ["scope"]}\n끝'
    assert RoleCallers._parse_text(text) == {"checks": [], "findings": ["scope"]}


def test_empty_role_output_is_failure(tmp_path):
    caller = RoleCallers(model=None, model_id="m", target_kind="ontology", output=tmp_path)
    result = caller._finish("scope_auditor", ("scope",), RoleDraft(), "0" * 64)
    assert result["checks"] == []
    assert "empty output" in result["findings"][0]


def test_role_callers_deadline_starts_at_first_call(tmp_path):
    ticks = iter([0, 100, 100, 101, 102, 103])
    caller = RoleCallers(model=None, model_id="m", target_kind="ontology", output=tmp_path,
                         seconds=10, clock=lambda: next(ticks, 103))
    caller("scope_auditor", {})
    assert caller._started is True
    assert caller.deadline == 110
