"""역할 분리 적대 검증 실행과 판정 이력 저장. 모델 호출은 주입된 역할 caller로만 한다."""
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from newscontext.verification.arbiter import build_record, summarize_shadow, verification_request
from newscontext.verification.contracts import (
    RoleReport,
    ShadowCase,
    ShadowCaseResult,
    ShadowMeasurement,
    TargetKind,
    VerificationMode,
    VerificationRecord,
)

# 역할 caller: (역할 이름, 요청 사전) -> RoleReport 필드 사전. 실제 모델 호출은 caller가 담당한다.
RoleCaller = Callable[[str, dict], dict]
# 섀도 verifier: 사례 -> 검증 기록. 실제 호출·기록 방식은 호출자가 구성한다.
CaseVerifier = Callable[[ShadowCase], VerificationRecord]


def run_verification(target_kind: TargetKind, target: dict, evidence: dict,
                     role_callers: Mapping[str, RoleCaller], *, mode: VerificationMode,
                     run_id: str, rubric_version: str, created_at: str) -> VerificationRecord:
    """역할별 caller를 호출해 적대 검증 기록을 만든다.

    입력: target_kind/target/evidence 검증 대상, role_callers 역할→caller,
        mode shadow/live, run_id, rubric_version, created_at 기록 시각.
    출력: VerificationRecord. caller 반환 형식 오류는 pydantic.ValidationError로 전파한다.
    모델·프롬프트 선택과 블라인드 컨텍스트 보장은 caller 몫이며 기록에 남긴다."""
    request = verification_request(target_kind, target, evidence,
                                    rubric_version=rubric_version, mode=mode)
    reports = []
    for role, caller in role_callers.items():
        raw = caller(role, request)
        payload = {**(raw if isinstance(raw, dict) else {}), "role": role}
        reports.append(RoleReport.model_validate(payload))
    return build_record(target_kind, target, tuple(reports), mode=mode, run_id=run_id,
                        rubric_version=rubric_version, created_at=created_at)


def write_verification_record(output_dir: Path, record: VerificationRecord) -> Path:
    """판정 기록을 내용 주소 파일로 저장한다(덮어쓰기 금지).

    입력: output_dir 기존 실행 폴더, record 검증 기록.
    출력: 저장한 파일 경로. 같은 ID의 다른 내용이 이미 있으면 ValueError다."""
    text = json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
    path = output_dir / f"verification-{record.verification_id}.json"
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise ValueError("verification record conflict")
        return path
    path.write_text(text, encoding="utf-8")
    return path


def load_verification_record(path: Path) -> VerificationRecord:
    """저장된 판정 기록을 다시 읽는다. 입력: path 파일 경로. 출력: 검증된 VerificationRecord."""
    return VerificationRecord.model_validate(json.loads(path.read_text(encoding="utf-8")))


VERIFIER_ERROR_PREFIXES = (
    "verifier error:",
    "structured output failed",
    "verification call budget exhausted",
)


def verifier_error_count(record: VerificationRecord) -> int:
    """검증 기록에서 호출 실패로 닫힌 UNKNOWN 수를 센다.

    입력: record 검증 기록. 출력: 호출 실패 항목 수.
    판정 UNKNOWN이 모두 호출 실패는 아니므로, 실패 문구로 시작하는 항목만 센다."""
    count = 0
    for report in record.roles:
        for check in report.checks:
            reason = (check.reason or "").strip().lower()
            if check.verdict == "UNKNOWN" and reason.startswith(VERIFIER_ERROR_PREFIXES):
                count += 1
        for finding in report.findings:
            if finding.strip().lower().startswith(VERIFIER_ERROR_PREFIXES):
                count += 1
    return count


def run_shadow_measurement(cases: Sequence[ShadowCase], verifier: CaseVerifier, *,
                           rubric_version: str, max_false_fail: int = 0) -> ShadowMeasurement:
    """고정 사례에 검증기를 적용해 섀도 측정을 실행한다.

    입력: cases 고정 평가 사례, verifier 사례→검증 기록, rubric_version, max_false_fail 허용 오탐 수.
    출력: ShadowMeasurement. 검증자 호출 실패가 있는 사례는 valid로 세지 않으며, 실제 공개·KG 쓰기는 하지 않는다."""
    results = []
    aborted, aborted_case = False, ""
    for case in cases:
        record = verifier(case)
        errors = verifier_error_count(record)
        missing = len(getattr(record, "missing_checks", ()))
        results.append(ShadowCaseResult(case_id=case.case_id, expected=case.expected,
                                        final_decision=record.final_decision,
                                        activation_allowed=record.activation_allowed,
                                        verifier_errors=errors, missing_checks=missing))
        # 호출 실패나 필수 검사 누락은 유효한 판정이 아니므로 남은 사례 호출을 중단한다.
        if errors or missing:
            aborted, aborted_case = True, case.case_id
            break
    return summarize_shadow(rubric_version, tuple(results), max_false_fail=max_false_fail,
                            aborted=aborted, aborted_case=aborted_case)


def ontology_target(result: dict) -> dict:
    """온톨로지 실행 결과에서 검증 대상을 추출한다. 입력: run_loop 결과. 출력: 제안 사전(없으면 빈 사전)."""
    proposal = result.get("proposal")
    return proposal if isinstance(proposal, dict) else {}


def report_target(result: dict) -> dict:
    """보고서 실행 결과에서 검증 대상을 추출한다. 입력: run_report 결과. 출력: 근거표 사전(없으면 빈 사전)."""
    table = (result.get("state") or {}).get("table")
    return table if isinstance(table, dict) else {}
