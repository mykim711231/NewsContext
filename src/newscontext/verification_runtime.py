"""역할 분리 적대 검증 실행과 판정 이력 저장. 모델 호출은 주입된 역할 caller로만 한다."""
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from .adversarial_verification import build_record, summarize_shadow, verification_request
from .verification_contracts import (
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


def run_shadow_measurement(cases: Sequence[ShadowCase], verifier: CaseVerifier, *,
                           rubric_version: str, max_false_fail: int = 0) -> ShadowMeasurement:
    """고정 사례에 검증기를 적용해 섀도 측정을 실행한다.

    입력: cases 고정 평가 사례, verifier 사례→검증 기록, rubric_version, max_false_fail 허용 오탐 수.
    출력: ShadowMeasurement. 실제 공개·KG 쓰기는 하지 않는다."""
    results = []
    for case in cases:
        record = verifier(case)
        results.append(ShadowCaseResult(case_id=case.case_id, expected=case.expected,
                                        final_decision=record.final_decision,
                                        activation_allowed=record.activation_allowed))
    return summarize_shadow(rubric_version, tuple(results), max_false_fail=max_false_fail)


def ontology_target(result: dict) -> dict:
    """온톨로지 실행 결과에서 검증 대상을 추출한다. 입력: run_loop 결과. 출력: 제안 사전(없으면 빈 사전)."""
    proposal = result.get("proposal")
    return proposal if isinstance(proposal, dict) else {}


def report_target(result: dict) -> dict:
    """보고서 실행 결과에서 검증 대상을 추출한다. 입력: run_report 결과. 출력: 근거표 사전(없으면 빈 사전)."""
    table = (result.get("state") or {}).get("table")
    return table if isinstance(table, dict) else {}
