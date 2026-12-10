"""동일 정책의 문장 간 시점 연결을 보수적으로 검사하는 순수 함수."""
import re

from newscontext.temporal.link_contracts import LinkInput, LinkProof
from newscontext.temporal.link_search import date_spans, has_policy, previous_pairs


BLOCKERS = r"예정|계획|하기로|경우|만약|않으면|유예|철회|아니|없|시행되지|도입되지"
SCOPES = r"비\s*수도권|수도권|지방|신규|기존|수입|수출"
PAST_ACTION = r"시행된|시행됐|시행했다|발효된|발효됐|도입된|도입됐"


def validate_link(proof: LinkProof, basis: LinkInput) -> list[str]:
    """연결 근거의 버전·위치·정책명·단일 날짜를 대조한다.

    입력: proof 연결 근거, basis 고정 입력. 출력: 오류 코드 목록. 의미 관계의 참/거짓은 별도 검사다."""
    if proof.basis != basis:
        return ["source_or_version_mismatch"]
    errors = []
    for span in [proof.reference, proof.target, proof.time_span]:
        if not 0 <= span.start < span.end <= len(basis.text) or basis.text[span.start:span.end] != span.text:
            errors.append("span_mismatch")
    if not proof.reference.end <= proof.target.start:
        errors.append("sentence_order")
    if not proof.reference.start <= proof.time_span.start < proof.time_span.end <= proof.reference.end:
        errors.append("date_not_in_reference")
    pairs = previous_pairs(basis.text, proof.policy_quote)
    if (proof.reference, proof.target) not in pairs:
        errors.append("not_adjacent_same_policy")
    if date_spans(proof.reference) != (proof.time_span,):
        errors.append("reference_date_not_unique")
    return errors


def propose_previous_link(basis: LinkInput, policy_quote: str | None, stage: str) -> tuple[LinkProof | None, list[str]]:
    """같은 정책·인접 문장·과거 시행·단일 날짜 조건의 연결 후보를 만든다.

    입력: basis 원문, policy_quote 명시적 정책명, stage 기존 분류.
    출력: (LinkProof 또는 None, 보류 사유). 후보 생성만 하며 도입과 시행의 동일 사건 여부는 미판정이다."""
    if stage != "implemented":
        return None, ["parent_stage_not_implemented"]
    if not policy_quote or not has_policy(basis.text, policy_quote):
        return None, ["policy_anchor_not_specific_or_present"]
    pairs = previous_pairs(basis.text, policy_quote)
    if len(pairs) != 1:
        return None, ["adjacent_policy_pair_not_unique"]
    reference, target = pairs[0]
    if re.search(BLOCKERS, reference.text + target.text):
        return None, ["condition_negation_or_process_change"]
    if not re.search(PAST_ACTION, reference.text):
        return None, ["reference_is_not_past_effective_event"]
    ref_scopes = {re.sub(r"\s+", "", value) for value in re.findall(SCOPES, reference.text)}
    target_scopes = {re.sub(r"\s+", "", value) for value in re.findall(SCOPES, target.text)}
    if ref_scopes != target_scopes:
        return None, ["scope_mismatch_or_unverified"]
    ref_stages = {re.sub(r"\s+", "", value) for value in re.findall(r"\d+\s*단계", reference.text)}
    target_stages = {re.sub(r"\s+", "", value) for value in re.findall(r"\d+\s*단계", target.text)}
    if ref_stages != target_stages or len(ref_stages) > 1:
        return None, ["policy_stage_mismatch"]
    if ref_stages and not re.search(r"\d+\s*단계", policy_quote):
        return None, ["policy_anchor_missing_stage"]
    dates = date_spans(reference)
    if len(dates) != 1:
        return None, ["reference_date_not_unique"]
    proof = LinkProof(basis=basis, policy_quote=policy_quote, reference=reference, target=target, time_span=dates[0])
    errors = validate_link(proof, basis)
    return (None, errors) if errors else (proof, [])
