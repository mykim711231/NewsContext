"""고정 평가셋 섀도 측정 실행. 실제 모델 호출은 명시적 --live에서만 한다."""
import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values

from newscontext.com.llm import settings_from
from newscontext.ontology.pilot import load_inputs
from newscontext.verification.contracts import ShadowCase
from newscontext.verification.gate import verify_result
from newscontext.verification.runtime import run_shadow_measurement


def _load_case(spec: dict, root: Path) -> tuple[dict, dict | None] | None:
    """평가 케이스의 실행 결과와 온톨로지 원문을 읽는다.

    입력: spec 케이스 정의, root 프로젝트 루트. 출력: (result, articles|None), 없으면 None."""
    run_dir = root / spec["path"]
    if spec["target_kind"] == "ontology":
        result_path = run_dir / "result.json"
        if not result_path.exists() or "pilot_dir" not in spec:
            return None
        _, articles = load_inputs(root / spec["pilot_dir"])
        return json.loads(result_path.read_text(encoding="utf-8")), articles
    result_path = run_dir / "result.private.json"
    if not result_path.exists():
        return None
    return json.loads(result_path.read_text(encoding="utf-8")), None


def main():
    """사전 등록 평가셋을 섀도 측정하고 집계 파일을 저장한다.

    입력: manifest 경로, --env-file, 필수 --live, 선택 --output·--root.
    출력: 반환값 없음; shadow-measurement.json·shadow-run.json 저장 후 요약 출력.
    live 활성은 하지 않으며 known_good 표본이 없으면 activation_allowed는 False다."""
    parser = argparse.ArgumentParser(description="고정 평가셋 LLM 적대 검증 섀도 측정")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--verifier-config", type=Path, default=Path("configs/verifier-roles.json"))
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required; no calls were made")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    values = {**dotenv_values(args.env_file, interpolate=False), **os.environ}
    settings = settings_from(values)
    created_at = datetime.now(UTC).isoformat()
    output = args.output or (Path("data/shadow-measurements") / uuid4().hex[:12])
    output.mkdir(parents=True, exist_ok=False)

    loaded, cases, unavailable = {}, [], []
    for spec in manifest["cases"]:
        found = _load_case(spec, args.root)
        if found is None:
            unavailable.append({"case_id": spec["case_id"], "path": spec["path"],
                                "expected": spec["expected"], "reason": "input_missing"})
            continue
        loaded[spec["case_id"]] = found
        cases.append(ShadowCase(case_id=spec["case_id"], target_kind=spec["target_kind"],
                                target={"path": spec["path"]}, expected=spec["expected"]))
    if not cases:
        raise ValueError("no shadow cases available")

    specs = {spec["case_id"]: spec for spec in manifest["cases"]}
    calls, reserved = [], 0

    def verifier(case: ShadowCase):
        """사례 하나를 적대 검증한다. 입력: case. 출력: VerificationRecord."""
        nonlocal reserved
        spec = specs[case.case_id]
        result, articles = loaded[case.case_id]
        case_dir = output / case.case_id
        case_dir.mkdir()
        record, callers = verify_result(
            spec["target_kind"], result, mode="shadow", output_dir=case_dir,
            settings=settings, run_id=case.case_id, created_at=created_at,
            articles=articles, values=values, verifier_config=args.verifier_config)
        calls.append(len(callers.journal))
        reserved += callers.reserved
        return record

    measurement = run_shadow_measurement(
        tuple(cases), verifier, rubric_version=manifest["rubric_version"],
        max_false_fail=manifest.get("max_false_fail", 0))
    measurement_path = output / "shadow-measurement.json"
    measurement_path.write_text(measurement.model_dump_json(indent=2), encoding="utf-8")
    run = {"manifest": str(args.manifest), "provider": settings.provider, "model": settings.model,
           "created_at": created_at, "rubric_version": manifest["rubric_version"],
           "registration": manifest.get("registration", {}),
           "cases": [case.case_id for case in cases], "unavailable": unavailable,
           "calls_per_case": calls, "verification_calls": sum(calls),
           "verification_reserved_text_token_upper_bound": reserved,
           "measurement": measurement.model_dump(mode="json")}
    (output / "shadow-run.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    print("cases", len(cases), "unavailable", len(unavailable), flush=True)
    print("known_bad", measurement.known_bad_failed, "/", measurement.known_bad_total,
          "known_good", measurement.known_good_passed, "/", measurement.known_good_total, flush=True)
    print("activation_allowed", measurement.activation_allowed,
          "reason", measurement.reason, flush=True)
    print("output", output.resolve(), flush=True)


if __name__ == "__main__":
    main()
