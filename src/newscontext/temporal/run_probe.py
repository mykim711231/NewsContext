"""작은 시행 판단 두 단계를 실제 모델로 실행한다. 원문·환경파일은 변경하지 않는다."""
import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context

from newscontext.com.contracts import sha256
from newscontext.com.llm import make_chat_model, settings_from
from newscontext.com.prompts import TEMPORAL_PROMPTS as PROMPTS, json_block, render_user_prompt
from newscontext.report.search import segment_sources
from newscontext.report.run import load_sources
from newscontext.temporal.probe import Candidate, Stages, run_probe, select_candidates, time_options
from newscontext.temporal.windows import run_window_selection


def main():
    """두 번 이하의 호출로 시행 판단을 실행한다.

    입력: CLI input/--env-file/필수 --live 및 선택 --expected-hash/--reuse-classification.
    출력: 없음; 비공개 실행 기록·분류·시점·검토표를 저장하고 경로·상태 출력. 자동 수정은 없다."""
    parser = argparse.ArgumentParser(description="시행 상태·시점 분리 실험")
    parser.add_argument("input", type=Path)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--expected-hash")
    parser.add_argument("--reuse-classification", type=Path,
                        help="같은 원문·후보·모델의 이전 분류 폴더. 시간 선택만 1회 호출")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live가 필요합니다")
    sources = load_sources(args.input, args.expected_hash)
    candidates = select_candidates(segment_sources(sources))
    settings = settings_from(dotenv_values(args.env_file, interpolate=False))
    if settings.provider != "openai":
        raise ValueError("이번 비교는 명시적으로 선택한 openai만 사용합니다")
    reused = None
    if args.reuse_classification:
        parent = args.reuse_classification
        prior = json.loads((parent/"run.json").read_text(encoding="utf-8"))
        if (prior["input_file_hash"] != sha256(args.input.read_bytes())
                or (prior["provider"], prior["model"]) != (settings.provider, settings.model)):
            raise ValueError("classification parent input/model mismatch")
        snapshot_path = parent/"candidates.private.json"
        if not snapshot_path.exists():
            snapshot_path = parent.parent/"candidates.private.json"
        snapshot = tuple(Candidate.model_validate({k: c[k] for k in ["candidate_id", "segment"]})
                         for c in json.loads(snapshot_path.read_text(encoding="utf-8")))
        if snapshot != candidates:
            raise ValueError("classification parent candidates mismatch")
        previous = json.loads((parent/"result.json").read_text(encoding="utf-8"))
        reused = Stages.model_validate(previous["stages"])
    output = Path("data/temporal-probes") / uuid4().hex[:12]
    output.mkdir(parents=True, exist_ok=False)
    metadata = dict(provider=settings.provider, model=settings.model, status="started", calls=[],
                    input_file_hash=sha256(args.input.read_bytes()), candidate_count=len(candidates),
                    max_calls=1 if reused else 2, output_limit_per_call=1200, token_reservation_limit=64000,
                    classification_parent=str(args.reuse_classification) if reused else None,
                    reserved=0, retries=0, historical_replay_verified=False)
    (output/"candidates.private.json").write_text(json.dumps(
        [c.model_dump(mode="json") | {"time_options": time_options(c)} for c in candidates],
        ensure_ascii=False, indent=2), encoding="utf-8")
    model = make_chat_model(settings, max_output_tokens=1200)
    started = time.monotonic()

    def save():
        """진행 기록을 저장한다. 입력: 없음(실행 메타데이터 참조). 출력: 없음(run.json 갱신)."""
        (output/"run.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    def generate(step, request):
        """단계별 단일 요청을 호출한다. 입력: step 단계·request 사전. 출력: JSON 값. 재시도는 없다."""
        body = render_user_prompt(f"{step} 요청", [("입력", "input", json_block(request))])
        system = PROMPTS[step]
        reservation = len((system+body).encode()) + 1200 + 2048
        if (len(metadata["calls"]) >= metadata["max_calls"] or metadata["reserved"]+reservation > 64000
                or time.monotonic()-started >= 180):
            raise ValueError("probe request budget exceeded")
        entry = dict(step=step, status="reserved", prompt_hash=sha256((system+body).encode()))
        metadata["calls"].append(entry)
        metadata["reserved"] += reservation
        (output/f"{step}-input.private.json").write_text(body, encoding="utf-8")
        (output/f"{step}-system.txt").write_text(system, encoding="utf-8")
        save()
        tick = time.monotonic()
        try:
            with tracing_context(enabled=False):
                response = model.invoke([SystemMessage(system), HumanMessage(body)])
            entry.update(status="received", seconds=round(time.monotonic()-tick, 3),
                         usage=response.usage_metadata or {})
            text = response.content
            if not isinstance(text, str):
                raise ValueError("text response required")
            (output/f"{step}-response.private.txt").write_text(text, encoding="utf-8")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                entry["parse_error"] = True
                return {}
        except Exception as exc:
            entry.update(status="failed_or_unknown", error_type=type(exc).__name__)
            raise
        finally:
            save()

    save()
    try:
        result = run_window_selection(generate, candidates, reused) if reused else run_probe(generate, candidates)
        (output/"result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        metadata["status"] = result["status"]
        metadata["issues"] = result["issues"]
    except Exception as exc:
        metadata.update(status="failed_or_budget_stopped", error_type=type(exc).__name__)
    metadata["usage"] = {key: sum(c.get("usage", {}).get(key, 0) for c in metadata["calls"])
                         for key in ["input_tokens", "output_tokens", "total_tokens"]}
    metadata["seconds"] = round(time.monotonic()-started, 3)
    save()
    print("결과:", output.resolve(), json.dumps(metadata, ensure_ascii=False))
    if metadata["status"] != "awaiting_verification":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
