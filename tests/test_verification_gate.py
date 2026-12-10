"""CLI 적대 검증 게이트·블라인드 대상·섀도 게이트의 오프라인 단위 테스트."""
import json

import pytest
from langchain_core.messages import AIMessage

from newscontext.verification.contracts import (
    ShadowCaseResult, ShadowMeasurement,
)
from newscontext.verification.gate import (
    RUBRIC_VERSION, blind_ontology_target, blind_report_target, build_report_evidence,
    load_shadow_gate, run_gate,
)
from newscontext.verification.roles import RoleCallers

PASS_ONTOLOGY = {
    "scope_auditor": ({"scope": "PASS"}, ()),
    "causal_auditor": ({"causal_direction": "PASS"}, ()),
    "semantic_auditor": ({"semantic_support": "PASS"}, ()),
    "redundancy_auditor": ({"redundancy_boundary": "PASS"}, ()),
    "modality_auditor": ({"modality_time": "PASS"}, ()),
    "red_team": ({}, ()),
}


def _callers(spec):
    """역할별 고정 응답 caller를 만든다. 입력: 역할→(판정, 소견). 출력: 역할→caller."""
    def make(role, verdicts, findings):
        def caller(_role, _request):
            return {"model_id": "fake", "prompt_hash": "0" * 64, "blind_context": True,
                    "self_check": False,
                    "checks": [{"check_id": key, "verdict": value} for key, value in verdicts.items()],
                    "findings": list(findings)}
        return caller
    return {role: make(role, verdicts, findings) for role, (verdicts, findings) in spec.items()}


def _measurement(tmp_path, *, activation_allowed=True):
    """섀도 측정 JSON 파일을 만든다. 입력: tmp_path·활성 허용. 출력: 저장 경로."""
    measurement = ShadowMeasurement(
        rubric_version=RUBRIC_VERSION,
        results=(ShadowCaseResult(case_id="bad", expected="known_bad",
                                  final_decision="needs_revision", activation_allowed=False),
                 ShadowCaseResult(case_id="good", expected="known_good",
                                  final_decision="verified", activation_allowed=False)),
        known_bad_total=1, known_bad_failed=1, known_good_total=1, known_good_passed=1,
        false_fail=0, activation_allowed=activation_allowed, reason="synthetic")
    path = tmp_path / "shadow-measurement.json"
    path.write_text(measurement.model_dump_json(), encoding="utf-8")
    return path


def test_blind_targets_drop_proposer_explanations():
    """입력: 생성자 설명이 있는 대상. 출력: 없음. rationale·limitation·reason 제거를 검증한다."""
    proposal = {"rationale": "설명", "limitations": ["한계"], "types": [{"name": "T"}], "relations": []}
    assert blind_ontology_target(proposal) == {"types": [{"name": "T"}], "relations": []}
    table = {"rows": [{"row_id": "notice", "status": "supported", "reason": "생성자 설명"}]}
    assert blind_report_target(table) == {"rows": [{"row_id": "notice", "status": "supported"}]}


def test_run_gate_shadow_records_without_activation(tmp_path):
    """입력: shadow와 전 항목 PASS. 출력: 없음. 기록 저장·비활성 판정을 검증한다."""
    record = run_gate("ontology", {"types": []}, {"excerpts": {}},
                      mode="shadow", role_callers=_callers(PASS_ONTOLOGY),
                      output_dir=tmp_path, run_id="run-1", created_at="2026-12-09T00:00:00+00:00")
    assert record.final_decision == "verified"
    assert record.activation_allowed is False
    assert (tmp_path / f"verification-{record.verification_id}.json").exists()


def test_run_gate_live_requires_passing_shadow_gate(tmp_path):
    """입력: live와 섀도 게이트 없음/미통과/통과. 출력: 없음. 활성 조건을 검증한다."""
    with pytest.raises(ValueError, match="shadow-gate"):
        run_gate("ontology", {"types": []}, {}, mode="live",
                 role_callers=_callers(PASS_ONTOLOGY), output_dir=tmp_path,
                 run_id="run-1", created_at="2026-12-09T00:00:00+00:00")
    failed = _measurement(tmp_path, activation_allowed=False)
    with pytest.raises(ValueError, match="did not allow"):
        load_shadow_gate(failed)
    passed = _measurement(tmp_path)
    record = run_gate("ontology", {"types": []}, {}, mode="live",
                      role_callers=_callers(PASS_ONTOLOGY), output_dir=tmp_path,
                      run_id="run-1", created_at="2026-12-09T00:00:00+00:00",
                      shadow_gate=passed)
    assert record.final_decision == "verified"
    assert record.activation_allowed is True


def test_role_callers_records_result_and_fails_closed(tmp_path):
    """입력: 정상/예외 모델. 출력: 없음. 호출 기록과 UNKNOWN 폐쇄를 검증한다."""
    class Model:
        """정상 모델 대역. 입력: messages. 출력: checks JSON."""
        def invoke(self, messages):
            """역할 초안을 반환한다. 입력: messages. 출력: 합성 AIMessage."""
            return AIMessage(content=json.dumps({"checks": [
                {"check_id": "scope", "verdict": "PASS", "evidence": "e", "reason": "합성"}],
                "findings": []}))

    callers = RoleCallers(Model(), model_id="fake", target_kind="ontology",
                          output=tmp_path, structured=False)
    report = callers("scope_auditor", {"target": {}, "evidence": {}})
    assert report["model_id"] == "fake"
    assert len(report["prompt_hash"]) == 64
    assert report["checks"][0]["verdict"] == "PASS"
    assert (tmp_path / "verification-calls.json").exists()

    class Broken:
        """실패 모델 대역. 입력: messages. 출력: RuntimeError."""
        def invoke(self, messages):
            """호출 실패를 만든다. 입력: messages. 출력: RuntimeError."""
            raise RuntimeError("synthetic")

    broken = RoleCallers(Broken(), model_id="fake", target_kind="ontology",
                         output=tmp_path, structured=False)
    failed = broken("scope_auditor", {"target": {}, "evidence": {}})
    assert failed["checks"] == [{"check_id": "scope", "verdict": "UNKNOWN",
                                 "evidence": "", "reason": "verifier error: RuntimeError"}]
    red = broken("red_team", {"target": {}, "evidence": {}})
    assert red["findings"] == ["verifier error: RuntimeError"]


def test_role_callers_aggregates_row_suffixed_checks(tmp_path):
    """입력: 행별 suffix check_id. 출력: 없음. 할당 검사 ID로 집계되는지 검증한다."""
    class Model:
        """행별 검사 대역. 입력: messages. 출력: suffix checks JSON."""
        def invoke(self, messages):
            """행별 검사를 반환한다. 입력: messages. 출력: AIMessage."""
            return AIMessage(content=json.dumps({"checks": [
                {"check_id": "citation_span:notice", "verdict": "FAIL", "evidence": "e1"},
                {"check_id": "semantic_support:notice", "verdict": "PASS", "evidence": "e2"},
                {"check_id": "modality_notice", "verdict": "PASS", "evidence": "e3"}],
                "findings": []}))

    callers = RoleCallers(Model(), model_id="fake", target_kind="report",
                          output=tmp_path, structured=False)
    citation = callers("citation_auditor", {"target": {}, "evidence": {}})
    assert [(check["check_id"], check["verdict"]) for check in citation["checks"]] == [
        ("citation_span", "FAIL"), ("semantic_support", "PASS")]
    modality = callers("modality_auditor", {"target": {}, "evidence": {}})
    assert [(check["check_id"], check["verdict"]) for check in modality["checks"]] == [
        ("modality", "PASS")]


def test_verify_result_maps_all_roles(tmp_path, monkeypatch):
    """입력: 가짜 모델과 온톨로지 결과. 출력: 없음. 역할→caller 매핑과 기록을 검증한다."""
    from types import SimpleNamespace

    class Model:
        """검증 모델 대역. 입력: messages. 출력: 빈 checks JSON."""
        def invoke(self, messages):
            """빈 checks/findings를 반환한다. 입력: messages. 출력: AIMessage."""
            return AIMessage(content=json.dumps({"checks": [], "findings": []}))

    monkeypatch.setattr("newscontext.verification.gate.make_chat_model",
                        lambda *args, **kwargs: Model())
    monkeypatch.setattr("newscontext.verification.gate.supports_structured_output",
                        lambda settings: False)
    from newscontext.verification.gate import verify_result

    result = {"proposal": {"types": [], "relations": []}}
    settings = SimpleNamespace(model="fake", provider="fake")
    record, callers = verify_result(
        "ontology", result, mode="shadow", output_dir=tmp_path, settings=settings,
        run_id="run-1", created_at="2026-12-09T00:00:00+00:00", articles={})
    assert record.final_decision == "blocked"
    assert len(callers.journal) == 6
    assert (tmp_path / f"verification-{record.verification_id}.json").exists()


def test_red_team_checks_are_discarded(tmp_path):
    """입력: red_team이 checks를 반환하는 모델. 출력: 없음. 소견만 남기는지 검증한다."""
    class Model:
        """red_team checks 반환 대역. 입력: messages. 출력: checks+findings JSON."""
        def invoke(self, messages):
            """checks를 포함한 응답을 반환한다. 입력: messages. 출력: AIMessage."""
            return AIMessage(content=json.dumps({
                "checks": [{"check_id": "scope", "verdict": "FAIL"}],
                "findings": ["범위 밖 후보"]}))

    callers = RoleCallers(Model(), model_id="fake", target_kind="ontology",
                          output=tmp_path, structured=False)
    report = callers("red_team", {"target": {}, "evidence": {}})
    assert report["checks"] == []
    assert report["findings"] == ["범위 밖 후보"]


def test_build_report_evidence_includes_program_and_limitations():
    """입력: 프로그램 검사·한계가 있는 결과. 출력: 없음. 검증 근거에 포함되는지 확인한다."""
    result = {"state": {"issues": [], "coverage": ["coverage:1"]},
              "evidence": {"e1": {"text": "근거"}},
              "limitations": ["알려진 한계"]}
    evidence = build_report_evidence(result)
    assert evidence["program"]["coverage"] == ["coverage:1"]
    assert evidence["limitations"] == ["알려진 한계"]
    assert evidence["segments"] == {"e1": {"text": "근거"}}
