"""적대 검증의 판정·기록 계약과 필수 검사 목록. 모델·파일·DB 호출은 하지 않는다."""
from typing import Literal

from pydantic import Field

from newscontext.com.contracts import Contract

Verdict = Literal["PASS", "FAIL", "UNKNOWN"]
TargetKind = Literal["ontology", "report"]
VerificationMode = Literal["shadow", "live"]
FinalDecision = Literal["verified", "needs_revision", "blocked"]
ExpectedOutcome = Literal["known_bad", "known_good"]

# ADR-015의 필수 검사. 온톨로지는 정의·관계 후보, 보고서는 근거표·인용 검증 대상이다.
ONTOLOGY_CHECKS = (
    "causal_direction",
    "scope",
    "semantic_support",
    "redundancy_boundary",
    "modality_time",
)
REPORT_CHECKS = (
    "citation_span",
    "semantic_support",
    "modality",
    "causal_no_overclaim",
    "contradiction_limits",
    "coverage",
)
REQUIRED_CHECKS: dict[str, tuple[str, ...]] = {
    "ontology": ONTOLOGY_CHECKS,
    "report": REPORT_CHECKS,
}

# 역할별 담당 검사. red_team은 담당 검사 없이 추가 FAIL 소견만 낸다.
ROLE_CHECKS: dict[str, dict[str, tuple[str, ...]]] = {
    "ontology": {
        "scope_auditor": ("scope",),
        "causal_auditor": ("causal_direction",),
        "semantic_auditor": ("semantic_support",),
        "redundancy_auditor": ("redundancy_boundary",),
        "modality_auditor": ("modality_time",),
        "red_team": (),
    },
    "report": {
        "causal_auditor": ("causal_no_overclaim",),
        "citation_auditor": ("citation_span", "semantic_support"),
        "modality_auditor": ("modality",),
        "contradiction_auditor": ("contradiction_limits",),
        "coverage_auditor": ("coverage",),
        "red_team": (),
    },
}


class CheckResult(Contract):
    """검사 하나의 판정.

    입력: check_id 검사 식별자, verdict PASS/FAIL/UNKNOWN, evidence 근거 위치나 짧은 사유,
        reason 판정 이유. 출력: 변경 불가 판정 객체. 원문 전문은 담지 않는다."""
    check_id: str = Field(min_length=1, max_length=64)
    verdict: Verdict
    evidence: str = Field(default="", max_length=2000)
    reason: str = Field(default="", max_length=2000)


class RoleDraft(Contract):
    """검증 역할 모델이 반환하는 checks·findings 초안.

    입력: checks 자기 역할의 검사 판정, findings red-team 소견.
    출력: 변경 불가 초안. 역할·모델·프롬프트·블라인드 여부는 호출자가 붙인다."""
    checks: tuple[CheckResult, ...] = ()
    findings: tuple[str, ...] = ()


class RoleReport(Contract):
    """검증 역할 하나의 보고.

    입력: role 역할 이름, model_id 사용 모델, prompt_hash 프롬프트 해시,
        blind_context 생성 근거를 보지 않았는지, self_check 생성과 같은 모델인지,
        checks 담당 검사 판정, findings red-team 소견.
    출력: 변경 불가 역할 보고. 역할별 담당 검사 범위 검사는 순수 함수가 맡는다."""
    role: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=200)
    prompt_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    blind_context: bool = True
    self_check: bool = False
    checks: tuple[CheckResult, ...] = ()
    findings: tuple[str, ...] = ()


class VerificationRecord(Contract):
    """한 대상에 대한 적대 검증 판정 이력.

    입력: verification_id 내용 기반 식별자, target_kind/target_hash 대상 종류·해시,
        rubric_version 검사 규칙 버전, mode shadow/live, run_id 실행 식별자,
        created_at 기록 시각, roles 역할 보고, required_checks/missing_checks,
        red_team_overrides, final_decision 최종 판정, activation_allowed 자동 공개 허용,
        reason 판정 요약.
    출력: 변경 불가 판정 기록. 원문·프롬프트 전문·비밀값은 담지 않는다."""
    verification_id: str = Field(min_length=16, max_length=64)
    target_kind: TargetKind
    target_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    rubric_version: str = Field(min_length=1, max_length=64)
    mode: VerificationMode
    run_id: str = Field(min_length=1, max_length=200)
    created_at: str = Field(min_length=1, max_length=64)
    roles: tuple[RoleReport, ...]
    required_checks: tuple[str, ...]
    missing_checks: tuple[str, ...] = ()
    red_team_overrides: tuple[str, ...] = ()
    final_decision: FinalDecision
    activation_allowed: bool
    reason: str = Field(default="", max_length=4000)


class ShadowCase(Contract):
    """섀도 측정에 쓰는 고정 평가 사례.

    입력: case_id 사례 식별자, target_kind 대상 종류, target 검증 대상 사전,
        evidence 검증에 넘길 근거 사전, expected known_bad/known_good 기대 분류.
    출력: 변경 불가 사례. 원문 전문 저장 여부는 호출자가 정한다."""
    case_id: str = Field(min_length=1, max_length=64)
    target_kind: TargetKind
    target: dict
    evidence: dict = Field(default_factory=dict)
    expected: ExpectedOutcome


class ShadowCaseResult(Contract):
    """섀도 측정 사례 하나의 판정 결과.

    입력: case_id 사례 식별자, expected 기대 분류, final_decision 검증 판정,
        activation_allowed 판정 시 자동 공개 허용 여부. 출력: 변경 불가 결과."""
    case_id: str = Field(min_length=1, max_length=64)
    expected: ExpectedOutcome
    final_decision: FinalDecision
    activation_allowed: bool
    verifier_errors: int = Field(default=0, ge=0)
    missing_checks: int = Field(default=0, ge=0)


class ShadowMeasurement(Contract):
    """섀도 측정 집계.

    입력: rubric_version 규칙 버전, results 사례 결과, 분류별 건수,
        activation_allowed 활성 허용, reason 요약.
    출력: 변경 불가 집계. activation_allowed는 "측정을 통과해 활성화를 허용"이라는 뜻이며
        실제 공개를 수행하지 않는다."""
    rubric_version: str = Field(min_length=1, max_length=64)
    results: tuple[ShadowCaseResult, ...]
    known_bad_total: int = Field(ge=0)
    known_bad_failed: int = Field(ge=0)
    known_good_total: int = Field(ge=0)
    known_good_passed: int = Field(ge=0)
    false_fail: int = Field(ge=0)
    activation_allowed: bool
    aborted: bool = False
    aborted_case: str = Field(default="", max_length=64)
    reason: str = Field(default="", max_length=4000)
