"""CLI 적대 검증 게이트: 블라인드 대상·근거, 섀도 게이트 확인, 기록 저장 연결.

- 실행 결과에서 생성자 설명(reason 등)을 뺀 **블라인드 대상**과 근거를 만든다.
- 역할별 모델을 호출해 판정을 모으고(`run_gate`) 기록 파일을 남긴다.
- `live` 모드는 통과한 shadow 측정 파일이 있어야 하며, 없으면 거부한다.
"""
import copy
import json
import re
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace

from newscontext.com.llm import PROVIDERS, make_chat_model, settings_from, supports_structured_output
from newscontext.ontology.pilot import article_excerpts
from newscontext.verification.contracts import (
    ROLE_CHECKS, ShadowMeasurement, TargetKind, VerificationMode, VerificationRecord,
)
from newscontext.verification.llm import RoleCallers
from newscontext.verification.runtime import (
    ontology_target, report_target, run_verification, write_verification_record,
)

RUBRIC_VERSION = "adr-015-v1"

# ontology_pilot.article_excerpts가 만드는 12자리 excerpt ID. 검증 실패 근거에서 추출한다.
_EXCERPT_ID = re.compile(r"\b[a-f0-9]{12}\b")


def failed_example_ids(record: VerificationRecord) -> set[str]:
    """검증 실패·소견에서 언급된 excerpt ID를 모은다.

    입력: record 검증 기록. 출력: non-PASS 검사 evidence/reason과 findings에 나온 12자리 ID 집합.
    모델이 ID를 언급하지 않으면 빈 집합이며, 의미 추측으로 예시를 지우지 않는다."""
    found: set[str] = set()
    for role in record.roles:
        for check in role.checks:
            if check.verdict != "PASS":
                found.update(_EXCERPT_ID.findall(f"{check.evidence} {check.reason}"))
        for finding in role.findings:
            found.update(_EXCERPT_ID.findall(finding))
    return found


def blind_ontology_target(proposal: dict) -> dict:
    """온톨로지 검증 대상에서 생성자의 설명을 제거한다.

    입력: proposal 후보 사전. 출력: types·relations만 남긴 사전.
    rationale·limitations·supported_questions는 생성자의 주장이므로 검증자에게 주지 않는다."""
    return {key: copy.deepcopy(proposal[key]) for key in ("types", "relations") if key in proposal}


def blind_report_target(table: dict) -> dict:
    """보고서 검증 대상에서 생성자의 reason을 제거한다.

    입력: table 근거표 사전. 출력: rows의 row_id·status·evidence_id·인용·범위만 남긴 사전.
    reason은 생성자의 설명이므로 블라인드 검증에서 제외한다."""
    rows = [{key: value for key, value in row.items() if key != "reason"}
            for row in table.get("rows", [])]
    return {"rows": rows}


def build_ontology_evidence(articles: dict[str, dict],
                            excerpt_ids: set[str] | None = None) -> dict:
    """온톨로지 excerpt ID의 원문·문맥·출처 메타를 만든다.

    입력: articles oid/article_id→기사 사전, excerpt_ids 검증 대상이 참조한 ID(선택).
    출력: sources·excerpts 사전. excerpt 텍스트는 프로그램이 계산하며 모델 문구를 쓰지 않는다."""
    sources, excerpts = {}, {}
    wanted = set(excerpt_ids or ())
    for key, article in articles.items():
        content = article["content"]
        for item in article_excerpts(key, content):
            if wanted and item["excerpt_id"] not in wanted:
                continue
            start = content.index(item["text"])
            sources[key] = {"source_id": key, "title": article["title"],
                            "base_date": article["base_date"], "article_url": article["article_url"]}
            excerpts[item["excerpt_id"]] = {
                "source_id": key, "text": item["text"],
                "context": content[max(0, start - 200):start + len(item["text"]) + 200],
            }
    return {"sources": sources, "excerpts": excerpts}


def build_report_evidence(result: dict, evidence_ids: set[str] | None = None) -> dict:
    """보고서 검증에 필요한 선택 구간·프로그램 검사 결과를 만든다.

    입력: run_report 결과, evidence_ids 검증 대상이 참조한 ID(선택).
    출력: segments·program 사전. 원문 전문을 새로 만들지 않는다."""
    state = result.get("state") or {}
    selected = result.get("evidence") or {}
    wanted = set(evidence_ids or ())
    segments = {key: value for key, value in selected.items() if not wanted or key in wanted}
    return {"segments": segments,
            "program": {"issues": state.get("issues", []),
                        "coverage": state.get("coverage", [])},
            "limitations": result.get("limitations", [])}


def load_shadow_gate(path: Path, rubric_version: str = RUBRIC_VERSION) -> ShadowMeasurement:
    """live 자동 공개 전에 통과한 섀도 측정 파일을 검사한다.

    입력: path ShadowMeasurement JSON, rubric_version 현재 규칙 버전.
    출력: 검증된 ShadowMeasurement. 버전 불일치·미통과·표본 없음은 ValueError다."""
    measurement = ShadowMeasurement.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if measurement.rubric_version != rubric_version:
        raise ValueError("shadow gate rubric version mismatch")
    if not measurement.activation_allowed:
        raise ValueError("shadow gate did not allow activation")
    if measurement.known_bad_total == 0 or measurement.known_good_total == 0:
        raise ValueError("shadow gate sample is empty")
    return measurement


def run_gate(target_kind: TargetKind, target: dict, evidence: dict, *,
             mode: VerificationMode, role_callers, output_dir: Path, run_id: str,
             created_at: str, rubric_version: str = RUBRIC_VERSION,
             shadow_gate: Path | None = None) -> VerificationRecord:
    """대상 하나를 적대 검증하고 내용 주소 기록을 저장한다.

    입력: target_kind/target/evidence, mode shadow/live, role_callers 역할 호출자,
        output_dir 실행 폴더, run_id, created_at, rubric_version, shadow_gate live용 섀도 측정 파일.
    출력: VerificationRecord. live인데 통과한 섀도 게이트가 없으면 ValueError다.
    shadow는 기록만 남기며 activation_allowed는 항상 False다."""
    if mode == "live":
        if shadow_gate is None:
            raise ValueError("live verification requires --shadow-gate")
        load_shadow_gate(shadow_gate, rubric_version)
    if not target:
        raise ValueError("verification target is empty")
    record = run_verification(target_kind, target, evidence, role_callers, mode=mode,
                              run_id=run_id, rubric_version=rubric_version, created_at=created_at)
    write_verification_record(output_dir, record)
    return record


def verify_result(target_kind: TargetKind, result: dict, *, mode: VerificationMode,
                  output_dir: Path, settings, run_id: str, created_at: str,
                  articles: dict[str, dict] | None = None,
                  shadow_gate: Path | None = None,
                  values: Mapping[str, str | None] | None = None,
                  verifier_config: Path | None = None) -> tuple[VerificationRecord, object]:
    """CLI 결과에서 블라인드 대상을 만들어 역할별 모델로 게이트를 실행한다.

    입력: target_kind, result 실행 결과, mode, output_dir, settings 생성 모델 설정, run_id,
        created_at, articles 온톨로지 원문(선택), shadow_gate live용 섀도 측정 파일,
        values 공급자 키가 있는 환경값, verifier_config 역할별 provider/model JSON.
    출력: (VerificationRecord, 사용량 요약). 대상이 비면 ValueError다.
    verifier_config가 없거나 같은 모델이면 self_check=True로 기록한다."""
    if target_kind == "ontology":
        target = blind_ontology_target(ontology_target(result))
        excerpt_ids = {example.get("excerpt_id")
                       for definition in [*target.get("types", []), *target.get("relations", [])]
                       for example in definition.get("examples", []) if example.get("excerpt_id")}
        evidence = build_ontology_evidence(articles or {}, excerpt_ids)
    else:
        target = blind_report_target(report_target(result))
        evidence_ids = {row.get("evidence_id") for row in target.get("rows", [])
                        if row.get("evidence_id")}
        evidence = build_report_evidence(result, evidence_ids)
    config = {}
    if verifier_config is not None and verifier_config.exists():
        config = json.loads(verifier_config.read_text(encoding="utf-8"))
    role_specs = config.get("roles", {})
    default_spec = config.get("default", {})
    models, callers, role_callers = {}, [], {}
    for role in ROLE_CHECKS[target_kind]:
        spec = role_specs.get(role, default_spec)
        provider = spec.get("provider") or settings.provider
        model_name = spec.get("model")
        if not model_name and provider == settings.provider:
            model_name = settings.model
        if not model_name and values:
            model_name = values.get(PROVIDERS[provider][0])
        if not model_name:
            raise ValueError(f"{PROVIDERS[provider][0]} is required for verifier")
        if provider == settings.provider and model_name == settings.model:
            vsettings = settings
        else:
            if values is None:
                raise ValueError("verifier config requires environment values")
            vsettings = settings_from({**values, "LLM_PROVIDER": provider,
                                       PROVIDERS[provider][0]: model_name})
        # 추론형 모델이 출력 상한을 reasoning에 소진해 JSON이 잘리지 않도록 여유를 둔다.
        output_tokens = 16000 if provider in {"ollama_local", "ollama_cloud"} else 8000
        key = (provider, model_name, getattr(vsettings, "base_url", None))
        if key not in models:
            # Ollama는 JSON 형식 강제로 역할 출력 누락·스키마 위반을 줄인다.
            models[key] = make_chat_model(vsettings, max_output_tokens=output_tokens,
                                          json_mode=provider in {"ollama_local", "ollama_cloud"})
        caller = RoleCallers(
            models[key], model_id=vsettings.model, target_kind=target_kind, output=output_dir,
            structured=supports_structured_output(vsettings),
            structured_method="function_calling" if provider == "openai" else None,
            self_check=(provider == settings.provider and model_name == settings.model),
            max_calls=1, output_tokens=output_tokens,
            seconds=600 if provider == "nvidia" else 180,
            journal_name=f"verification-calls-{role}.json")
        callers.append(caller)
        role_callers[role] = caller
    record = run_gate(target_kind, target, evidence, mode=mode, role_callers=role_callers,
                      output_dir=output_dir, run_id=run_id, created_at=created_at,
                      shadow_gate=shadow_gate)
    usage = SimpleNamespace(
        journal=[entry for caller in callers for entry in caller.journal],
        reserved=sum(caller.reserved for caller in callers))
    return record, usage


def verification_metadata(record: VerificationRecord, callers,
                          mode: VerificationMode) -> dict:
    """run.json에 넣을 검증 요약을 만든다.

    입력: record 판정, callers journal·reserved가 있는 사용량 객체, mode shadow/live.
    출력: ID·판정·활성·호출 수 사전."""
    return {"verification_mode": mode, "verification_id": record.verification_id,
            "verification_decision": record.final_decision,
            "verification_activation_allowed": record.activation_allowed,
            "verification_calls": len(callers.journal),
            "verification_reserved_text_token_upper_bound": callers.reserved}


def verification_feedback(record: VerificationRecord) -> list[str]:
    """검증 기록에서 다음 생성 수정에 넘길 실패·소견 문자열을 만든다.

    입력: record 검증 기록. 출력: 역할/검사 실패와 red-team 소견 목록(최대 40개).
    원문 전문이 아니라 검사 ID와 짧은 사유만 넘긴다."""
    lines = []
    for role in record.roles:
        for check in role.checks:
            if check.verdict != "PASS":
                lines.append(f"{role.role}/{check.check_id}: {check.reason or check.evidence}".strip())
        for finding in role.findings:
            lines.append(f"{role.role}: {finding}".strip())
    return lines[:40]


def live_status(record: VerificationRecord) -> str:
    """live 검증 결과를 상태값으로 바꾼다.

    입력: record 검증 기록. 출력: verified 또는 needs_revision/blocked.
    verified여도 실제 공개 저장소 쓰기는 별도 미구현이며 상태 라벨만 바꾼다."""
    if record.final_decision == "verified" and record.activation_allowed:
        return "verified"
    return "needs_revision" if record.final_decision == "verified" else record.final_decision
