"""역할 분리 적대 검증의 요청·집계·섀도 요약 순수 함수. 모델·파일 호출은 하지 않는다.

- 여러 역할(범위·인과·인용·양태·중복·red-team)이 각자 판정을 냅니다.
- `arbitrate`가 그 판정을 모아 `verified`/`needs_revision`/`blocked`를 정합니다.
- `summarize_shadow`가 known_bad(나쁜 사례)·known_good(정상 사례)로 "자동 공개를 켜도 되는지"를 판단합니다.
- 이 파일은 계산만 하며 LLM을 호출하지 않습니다.
"""
import json
from collections.abc import Sequence

from newscontext.com.contracts import sha256
from newscontext.verification.contracts import (
    FinalDecision,
    REQUIRED_CHECKS,
    ROLE_CHECKS,
    RoleReport,
    ShadowCaseResult,
    ShadowMeasurement,
    TargetKind,
    VerificationMode,
    VerificationRecord,
)

# 판정이 나쁠수록 큰 값. 역할 간 충돌은 더 나쁜 판정을 택한다.
_VERDICT_RANK = {"PASS": 0, "UNKNOWN": 1, "FAIL": 2}

# 역할별 검증 지침. 요청에 실어 호출자가 역할 에이전트 시스템 문구로 쓴다.
ROLE_GUIDANCE: dict[str, str] = {
    "scope_auditor": "예시·대상이 프로젝트 범위(한미 상호관세, 기간, 대상)를 벗어나면 FAIL.",
    "causal_auditor": "관계 source→target이 원문 서술과 반대이거나 인과효과를 단정하면 FAIL. 인과 단정 문장이 없으면 PASS.",
    "semantic_auditor": "원문 구간이 정의·문장의 의미를 실제로 지지하지 않으면 FAIL.",
    "redundancy_auditor": "다른 정의와 구분되지 않거나 불필요하게 겹치면 FAIL.",
    "modality_auditor": "supported 행의 status·시점이 원문 양태와 다르면 FAIL. partial/insufficient는 보수적이므로 그것만으로 FAIL하지 않는다.",
    "citation_auditor": "인용 offset·구간이 원문과 다르거나 문장을 지지하지 않으면 FAIL.",
    "contradiction_auditor": "evidence.limitations에 알려진 상충·한계가 표시되어 있으면 PASS. 숨기면 FAIL.",
    "coverage_auditor": "evidence.program.coverage가 비어 있으면 PASS, 비어 있지 않으면 FAIL. 프로그램 게이트와 다른 기준을 추가하지 않는다.",
    "red_team": "supported 행의 근거가 문장을 지지하지 않거나 범위 밖·역방향일 때만 findings에 적는다. partial/insufficient는 이미 보수적이므로 공격하지 않는다. 추측은 남기지 않는다.",
}


def required_checks(target_kind: TargetKind) -> tuple[str, ...]:
    """대상 종류의 필수 검사 목록을 돌려준다. 입력: target_kind. 출력: 검사 ID 튜플."""
    return REQUIRED_CHECKS[target_kind]


def verification_request(target_kind: TargetKind, target: dict, evidence: dict, *,
                         rubric_version: str, mode: VerificationMode) -> dict:
    """역할 에이전트에 넘길 블라인드 검증 요청을 만든다.

    입력: target_kind 대상 종류, target 검증 대상, evidence 근거 사전,
        rubric_version 규칙 버전, mode shadow/live.
    출력: JSON 직렬화 가능한 요청 사전. 비밀값·접속 정보는 넣지 않는다."""
    roles = ROLE_CHECKS[target_kind]
    return {
        "task": "adversarial_verification",
        "target_kind": target_kind,
        "mode": mode,
        "rubric_version": rubric_version,
        "required_checks": list(required_checks(target_kind)),
        "role_checks": {role: list(checks) for role, checks in roles.items()},
        "role_guidance": {role: ROLE_GUIDANCE[role] for role in roles},
        "target": target,
        "evidence": evidence,
        "constraints": [
            "불확실하면 PASS 대신 FAIL 또는 UNKNOWN으로 답한다.",
            "근거 없는 PASS를 금지한다.",
            "자기 역할의 담당 검사만 판정한다.",
            "원문 전문을 복사하지 말고 근거 위치와 짧은 사유만 남긴다.",
        ],
    }


def validate_role_reports(target_kind: TargetKind, roles: Sequence[RoleReport]) -> list[str]:
    """역할 보고가 담당 검사 범위를 지키는지 확인한다.

    입력: target_kind 대상 종류, roles 역할 보고 목록.
    출력: 문제 문자열 목록(없으면 빈 목록). 알 수 없는 역할·담당 밖 검사는 차단 사유다."""
    allowed_by_role = ROLE_CHECKS[target_kind]
    problems = []
    for report in roles:
        allowed = allowed_by_role.get(report.role)
        if allowed is None:
            problems.append(f"unknown_role:{report.role}")
            continue
        for check in report.checks:
            if check.check_id not in allowed:
                problems.append(f"unexpected_check:{report.role}/{check.check_id}")
    return sorted(set(problems))


def arbitrate(target_kind: TargetKind, roles: Sequence[RoleReport], *,
              mode: VerificationMode) -> tuple[FinalDecision, tuple[str, ...], tuple[str, ...], bool, str]:
    """역할 보고를 집계해 최종 판정과 자동 공개 허용 여부를 낸다.

    입력: target_kind 대상 종류, roles 역할 보고, mode shadow/live.
    출력: (최종 판정, 누락 검사, red-team 소견, 활성 허용, 사유).
    누락·역할 위반은 blocked, FAIL/UNKNOWN·red-team 소견은 needs_revision, 전부 PASS만 verified다.
    shadow 모드는 verified여도 활성 허용을 False로 둔다(실제 공개는 live에서만)."""
    required = required_checks(target_kind)
    problems = validate_role_reports(target_kind, roles)
    # 역할이 담당 밖 검사를 냈거나 알 수 없는 역할이면 검증 자체가 잘못된 것이므로 차단한다.
    if problems:
        return "blocked", tuple(required), (), False, "invalid role report: " + "; ".join(problems)
    verdicts: dict[str, str] = {}
    for report in roles:
        for check in report.checks:
            # 같은 검사가 여러 번 나오면 더 나쁜 판정(FAIL > UNKNOWN > PASS)을 남긴다.
            current = verdicts.get(check.check_id, "PASS")
            verdicts[check.check_id] = _worse(current, check.verdict)
    missing = tuple(check for check in required if check not in verdicts)
    red_team = tuple(finding for report in roles if report.role == "red_team" for finding in report.findings)
    # 필수 검사가 빠지면 "검사 불가"이므로 통과가 아니라 blocked다.
    if missing:
        return "blocked", missing, red_team, False, "missing required checks: " + ",".join(missing)
    # red-team이 근거와 함께 지적한 소견이 하나라도 있으면 통과시키지 않는다.
    if red_team:
        return "needs_revision", (), red_team, False, "red team findings: " + ",".join(red_team)
    failed = tuple(check for check in required if verdicts[check] != "PASS")
    # FAIL/UNKNOWN이 남아 있으면 수정이 필요하다.
    if failed:
        return "needs_revision", (), red_team, False, "failed checks: " + ",".join(failed)
    # 전부 PASS일 때만 verified. shadow 모드는 실제 공개를 켜지 않는다.
    return "verified", (), red_team, mode == "live", "all required checks PASS"


def _worse(left: str, right: str) -> str:
    """두 판정 중 더 나쁜 것을 고른다. 입력: 판정 두 개. 출력: 더 나쁜 판정 문자열."""
    return left if _VERDICT_RANK[left] >= _VERDICT_RANK[right] else right


def build_record(target_kind: TargetKind, target: dict, roles: Sequence[RoleReport], *,
                 mode: VerificationMode, run_id: str, rubric_version: str,
                 created_at: str) -> VerificationRecord:
    """검증 결과를 내용 기반 판정 기록으로 만든다.

    입력: target_kind/target 대상, roles 역할 보고, mode, run_id, rubric_version, created_at 기록 시각.
    출력: 변경 불가 VerificationRecord. verification_id는 대상·역할·규칙의 내용 해시다."""
    decision, missing, red_team, activation, reason = arbitrate(target_kind, roles, mode=mode)
    target_hash = sha256(json.dumps(target, sort_keys=True, ensure_ascii=False).encode())
    identity = {
        "target_kind": target_kind,
        "target_hash": target_hash,
        "rubric_version": rubric_version,
        "mode": mode,
        "roles": [report.model_dump(mode="json") for report in roles],
        "required_checks": list(required_checks(target_kind)),
    }
    verification_id = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode())[:24]
    return VerificationRecord(
        verification_id=verification_id,
        target_kind=target_kind,
        target_hash=target_hash,
        rubric_version=rubric_version,
        mode=mode,
        run_id=run_id,
        created_at=created_at,
        roles=tuple(roles),
        required_checks=required_checks(target_kind),
        missing_checks=missing,
        red_team_overrides=red_team,
        final_decision=decision,
        activation_allowed=activation,
        reason=reason,
    )


def summarize_shadow(rubric_version: str, results: Sequence[ShadowCaseResult], *,
                     max_false_fail: int = 0, aborted: bool = False,
                     aborted_case: str = "") -> ShadowMeasurement:
    """섀도 측정 결과를 집계하고 활성 허용 여부를 낸다.

    입력: rubric_version 규칙 버전, results 사례 결과, max_false_fail 정상 사례 오탐 허용 수.
    출력: 변경 불가 ShadowMeasurement. 알려진 나쁜 사례가 하나라도 verified이거나
    정상 사례 오탐이 허용치를 넘거나 두 분류가 비면 활성 허용은 False다."""
    # known_bad: 반드시 걸러져야 하는 나쁜 사례. known_good: 통과해야 하는 정상 사례.
    known_bad = [item for item in results if item.expected == "known_bad"]
    known_good = [item for item in results if item.expected == "known_good"]
    # 호출 실패나 필수 검사 누락은 실제 판정이 아니므로 recall·오탐에서 제외하고 활성화를 막는다.
    invalid = [item for item in results
               if item.verifier_errors > 0 or item.missing_checks > 0]
    valid_bad = [item for item in known_bad
                 if item.verifier_errors == 0 and item.missing_checks == 0]
    valid_good = [item for item in known_good
                  if item.verifier_errors == 0 and item.missing_checks == 0]
    leaked_bad = [item for item in valid_bad if item.final_decision == "verified"]
    known_bad_failed = len(valid_bad) - len(leaked_bad)
    known_good_passed = sum(item.final_decision == "verified" for item in valid_good)
    false_fail = len(valid_good) - known_good_passed
    reasons = []
    if invalid:
        reasons.append(f"검증 불완전 {len(invalid)}건(오류·누락 checks)")
    if not known_bad:
        reasons.append("known_bad 표본 없음")
    if leaked_bad:
        reasons.append(f"나쁜 사례 통과 {len(leaked_bad)}건")
    if not known_good:
        reasons.append("known_good 표본 없음")
    if false_fail > max_false_fail:
        reasons.append(f"정상 사례 오탐 {false_fail}건 > {max_false_fail}")
    if aborted:
        reasons.append(f"검증자 오류로 조기 중단: {aborted_case or 'unknown'}")
    # 사유가 하나도 없을 때만 자동 공개(activation)를 허용한다. 실패 시 기본은 비공개다.
    activation_allowed = not reasons
    reason = "측정 통과" if activation_allowed else "; ".join(reasons)
    return ShadowMeasurement(
        rubric_version=rubric_version,
        results=tuple(results),
        known_bad_total=len(known_bad),
        known_bad_failed=known_bad_failed,
        known_good_total=len(known_good),
        known_good_passed=known_good_passed,
        false_fail=false_fail,
        activation_allowed=activation_allowed,
        aborted=aborted,
        aborted_case=aborted_case,
        reason=reason,
    )
