"""명시적 온톨로지 실험 실행 도구. 모델 호출과 비공개 파일 기록을 담당한다."""
import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context

from newscontext.checkpointing import checkpoint_exists, open_checkpointer
from newscontext.com.contracts import sha256
from newscontext.com.llm import invoke_model, make_chat_model, settings_from, supports_structured_output
from newscontext.com.evidence import article_excerpts, load_inputs
from newscontext.ontology.pilot import OntologyProposal, prune_examples, render_cards, run_loop
from newscontext.com.prompts import ONTOLOGY_SYSTEM as SYSTEM, ONTOLOGY_USER_RULES, json_block, render_user_prompt
from newscontext.review_runtime import build_decision, file_hashes, load_run_record, verify_resume, write_review_result
from newscontext.verification.gate import failed_example_ids, live_status, verification_feedback, verify_result


# 이 실험(관세 온톨로지) 전용 입력. 다른 도메인은 이 상수를 교체한다.
PILOT_QUESTION = "한미 상호관세의 발언·발표·확정·시행 과정에서 무엇이 달라졌고 해석이 어떻게 갈리는가?"
PILOT_DOMAIN_RULES = "- 한국/일본, 상호관세/자동차, 장중/마감도 구분한다.\n" \
                     "- 타입·관계·예시는 한미 상호관세 파일럿 범위만 쓴다. 한국·미국 외 국가(일본·인도네시아·필리핀 등) 사례나 일반 Country/President 타입은 쓰지 않는다."


class BudgetExceeded(RuntimeError):
    """모델 호출 예약 예산이 부족할 때 발생하는 예외. 입력: 오류 메시지. 출력: RuntimeError 하위 예외 객체."""
    pass


class PilotCaller:
    """온톨로지 모델 호출과 예산·기록을 관리한다.

    입력: 생성자에 모델·원문·출력 경로·호출 상한을 전달한다.
    출력: (이전 후보, 오류)→새 후보 사전으로 호출 가능한 객체. 외부 호출·파일 저장은 여기서 처리한다."""
    def __init__(self, model, articles, output: Path, *, max_calls=3, token_budget=250_000,
                 timeout_seconds=300, output_tokens=4096, structured=False,
                 structured_method: str | None = None):
        """요청 환경과 예산을 준비한다.

        입력: model 채팅 모델, articles 기사 사전, output 기존 결과 폴더, max_calls 최대 호출 수,
            token_budget 누적 예약 상한, timeout_seconds 요청 시작 허용 초, output_tokens 출력 상한,
            structured이면 지원 공급자에 with_structured_output을 사용한다.
            structured_method 공급자별 구조화 출력 방식(예: openai function_calling).
        출력: 없음. 시간 제한은 호출 전 게이트이며 진행 중 요청의 강제 취소 타이머가 아니다."""
        self.model, self.articles, self.output = model, articles, output
        self.max_calls, self.token_budget, self.output_tokens = max_calls, token_budget, output_tokens
        self.deadline = time.monotonic() + timeout_seconds
        self.structured, self.structured_method = structured, structured_method
        self.calls = 0
        self.reserved = 0
        self.journal = []

    def __call__(self, previous, errors):
        """원문·계약·이전 오류를 모델에 보내 후보를 받는다.

        입력: previous 이전 후보/None, errors 검사 오류 목록. 출력: 응답 후보 사전(파싱 실패/사전 아님은 빈 사전).
        호출 전 예약·원문 응답·사용량을 기록한다. 예산 초과는 BudgetExceeded, 호출/파일 오류는 전파한다."""
        articles_payload = [
            {"source_id": key, "title": a["title"], "base_date": a["base_date"],
             "excerpts": article_excerpts(key, a["content"])}
            for key, a in self.articles.items()
        ]
        body = render_user_prompt("온톨로지 제안 요청", [
            ("원문 후보", "documents", json_block(articles_payload)),
            ("이전 후보", "previous", json_block(previous)),
            ("검증 오류", "issues", json_block(errors)),
            ("질문", "question", PILOT_QUESTION),
            ("도메인 규칙", "domain_rules", ONTOLOGY_USER_RULES + "\n" + PILOT_DOMAIN_RULES),
            ("출력 스키마", "output_schema", json_block(OntologyProposal.model_json_schema())),
        ])
        # 입력 UTF-8 바이트에 출력 상한·메시지 여유를 더해 보수적으로 예약한다.
        # 토큰 상한 추정은 문자 수를 쓴다. UTF-8 바이트는 한글에서 약 3배 과대평가된다.
        reservation = len(SYSTEM + body) + self.output_tokens + 2048
        if (self.calls >= self.max_calls or self.reserved + reservation > self.token_budget
                or time.monotonic() >= self.deadline):
            raise BudgetExceeded("pilot request budget reached")
        self.calls += 1
        self.reserved += reservation
        entry = {"call": self.calls, "status": "reserved", "reserved_text_token_upper_bound": reservation,
                 "prompt_sha256": sha256((SYSTEM + body).encode())}
        self.journal.append(entry)
        self._save()
        started = time.monotonic()
        use_schema = OntologyProposal if self.structured else None
        try:
            with tracing_context(enabled=False):
                text, parsed, parsing_error, usage = invoke_model(
                    self.model, [SystemMessage(SYSTEM), HumanMessage(body)], use_schema,
                    self.structured_method)
            entry.update(status="received", seconds=round(time.monotonic() - started, 3), usage=usage)
            (self.output / f"response-{self.calls}.private.txt").write_text(text, encoding="utf-8")
            if parsing_error is not None:
                entry["structured_error"] = type(parsing_error).__name__
                return {}
            if use_schema is not None:
                return parsed if isinstance(parsed, dict) else {}
            if text.strip().startswith("```"):
                text = "\n".join(text.strip().splitlines()[1:-1])
            try:
                candidate = json.loads(text)
                return candidate if isinstance(candidate, dict) else {}
            except json.JSONDecodeError:
                entry["parse_status"] = "invalid_json"
                return {}
        except Exception as exc:
            entry.update(status="failed_or_unknown", error_type=type(exc).__name__)
            raise
        finally:
            self._save()

    def _save(self):
        """호출 이력을 저장한다. 입력: 없음(self의 journal/output 사용). 출력: 없음(calls.json 갱신)."""
        (self.output / "calls.json").write_text(json.dumps(self.journal, ensure_ascii=False, indent=2),
                                                encoding="utf-8")


CODE_FILES = ["run_ontology.py", "ontology_pilot.py", "llm.py", "checkpointing.py",
              "review_contracts.py", "review_runtime.py", "verification_contracts.py",
              "adversarial_verification.py", "verification_runtime.py",
              "verification_llm.py", "verification_gate.py"]
FINAL_REVIEW_STATUSES = {"approved", "rejected", "held"}


def _resume_generate(previous, errors):
    """검토 재개 중 모델 호출을 차단한다.

    입력: previous 이전 후보, errors 검사 오류. 출력: 없음(항상 RuntimeError).
    재개는 interrupt 이후 review 노드만 다시 실행하므로 생성 호출이 필요 없다."""
    raise RuntimeError("model calls are not allowed during review resume")


def main():
    """명시적으로 승인된 표본 실험·계속 실행·검토 재개를 수행한다.

    입력: CLI의 pilot_dir/--env-file/필수 --live 및 선택 --max-attempts/--continue-run,
        --checkpoint(memory|postgres)/--thread-id, --verification off|shadow|live/--shadow-gate,
        --verification-attempts, --resume 실행 폴더/--decision/--reviewer/--review-note.
    출력: 반환값 없이 실행 폴더에 결과·검토 카드·이력을 저장하고 상태를 출력한다.
    기본 shadow는 LLM 적대 검증 기록을 남기고, --verification off + postgres일 때만 사람 검토 interrupt를 쓴다.
    재개는 입력·코드 해시가 일치하고 검토 대기 상태일 때만 허용하며 모델을 호출하지 않는다."""
    parser = argparse.ArgumentParser(description="Generate an ontology candidate, never approve or write the KG")
    parser.add_argument("pilot_dir", type=Path)
    parser.add_argument("--env-file", type=Path, required=True, help="Explicit environment-file authorization")
    parser.add_argument("--live", action="store_true", help="Allow model calls and checkpoint writes")
    parser.add_argument("--max-attempts", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--continue-run", type=Path, help="Explicit continuation; preserves prior attempts and reservation")
    parser.add_argument("--checkpoint", choices=["memory", "postgres"], default="memory")
    parser.add_argument("--thread-id", help="Stable checkpoint thread ID; generated when omitted")
    parser.add_argument("--resume", type=Path, help="Prior postgres run folder to resume after review")
    parser.add_argument("--decision", choices=["approved", "rejected", "held"])
    parser.add_argument("--reviewer", help="Reviewer identifier recorded with the decision")
    parser.add_argument("--review-note", default="")
    parser.add_argument("--verification", choices=["off", "shadow", "live"], default=None,
                        help="off: legacy human review, shadow: log only (default), live: requires gate")
    parser.add_argument("--shadow-gate", type=Path, help="Passing ShadowMeasurement JSON for live")
    parser.add_argument("--verification-attempts", type=int, choices=range(1, 4), default=1,
                        help="Verification/feedback rounds (default 1)")
    parser.add_argument("--verifier-config", type=Path, default=Path("configs/verifier-roles.json"),
                        help="Role-specific verifier provider/model JSON")
    args = parser.parse_args()
    if args.resume:
        if args.verification not in (None, "off"):
            parser.error("legacy review resume requires --verification off")
        args.verification = "off"
    elif args.verification is None:
        args.verification = "shadow"
    if args.verification == "live" and args.shadow_gate is None:
        parser.error("--verification live requires --shadow-gate")
    if not args.live:
        parser.error("--live is required; no calls were made")
    values = {**dotenv_values(args.env_file, interpolate=False), **os.environ}
    manifest, articles = load_inputs(args.pilot_dir)
    if len(articles) > 30:
        raise ValueError("pilot is limited to at most 30 articles")
    manifest_hash = sha256((args.pilot_dir / "manifest.json").read_bytes())
    code_hashes = file_hashes({name: Path(__file__).resolve().parent.parent / name for name in CODE_FILES})

    if args.resume:
        if args.continue_run:
            parser.error("--resume and --continue-run are mutually exclusive")
        if args.checkpoint != "postgres" or not args.decision or not args.reviewer:
            parser.error("--resume requires --checkpoint postgres, --decision and --reviewer")
        try:
            decision = build_decision(args.decision, args.reviewer, args.review_note)
        except ValueError as exc:
            parser.error(str(exc))
        record = load_run_record(args.resume)
        thread_id = verify_resume(record, input_hashes={"input_manifest_sha256": manifest_hash},
                                  code_hashes=code_hashes)
        # 재개는 체크포인트의 review 노드만 다시 실행한다. 모델 호출은 일어나지 않는다.
        with open_checkpointer("postgres", values) as saver:
            if not checkpoint_exists(saver, thread_id):
                raise ValueError("checkpoint thread not found")
            result = run_loop(_resume_generate, articles, record.get("max_attempts", 3),
                              checkpointer=saver, thread_id=thread_id, review=True,
                              resume=decision.model_dump())
        write_review_result(args.resume, thread_id=thread_id, state=result, decision=decision)
        print("Resume:", args.resume.resolve(), "status:", result["status"], flush=True)
        if result["status"] not in FINAL_REVIEW_STATUSES:
            raise SystemExit(1)
        return

    settings = settings_from(values)
    initial = None
    prior_calls = 0
    prior_reserved = 0
    if args.continue_run:
        prior_run = json.loads((args.continue_run / "run.json").read_text(encoding="utf-8"))
        initial = json.loads((args.continue_run / "result.json").read_text(encoding="utf-8"))
        if (prior_run["input_manifest_sha256"] != manifest_hash or prior_run["provider"] != settings.provider
                or prior_run["model"] != settings.model or initial["status"] == "awaiting_human_review"):
            raise ValueError("continuation input, model or status mismatch")
        prior_calls = prior_run["calls"]
        prior_reserved = prior_run["reserved_text_token_upper_bound"]
        if initial["attempt"] >= args.max_attempts or prior_calls >= args.max_attempts:
            raise ValueError("continuation cannot reset the attempt/call budget")
    output = args.pilot_dir / ("ontology-run-" + uuid4().hex[:8])
    output.mkdir(exist_ok=False)
    thread_id = args.thread_id or ("ontology-" + uuid4().hex[:12])
    metadata = {"provider": settings.provider, "model": settings.model, "status": "running",
                "input_manifest_sha256": manifest_hash,
                "article_count": len(articles), "max_attempts": args.max_attempts,
                "token_reservation_budget": 250_000, "output_token_limit_per_call": 4096,
                "time_limit_seconds": 300, "sdk_retries": 0,
                "mode": "retrospective",
                "human_approval": "pending" if args.verification == "off" else "not_required",
                "verification_mode": args.verification,
                "structured_output": supports_structured_output(settings),
                "checkpoint": args.checkpoint, "thread_id": thread_id,
                "checkpoint_schema": values.get("CHECKPOINT_DATABASE_SCHEMA") or "langgraph",
                "parent_run": str(args.continue_run) if args.continue_run else None,
                "code_hashes": code_hashes, "source_status": manifest["status"]}
    meta_path = output / "run.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Provider={settings.provider}, model={settings.model}, articles={len(articles)}", flush=True)
    try:
        slow = settings.provider in {"nvidia", "ollama_local", "ollama_cloud"}
        ollama = settings.provider in {"ollama_local", "ollama_cloud"}
        generation_tokens = 32000 if ollama else 16000 if slow else 4096
        time_limit = 900 if settings.provider in {"ollama_local", "ollama_cloud"} else 600 if slow else 300
        caller = PilotCaller(make_chat_model(
            settings, max_output_tokens=generation_tokens,
            json_mode=settings.provider in {"ollama_local", "ollama_cloud"}),
            articles, output,
                             max_calls=args.max_attempts - prior_calls, token_budget=250_000 - prior_reserved,
                             timeout_seconds=max(1, time_limit - sum(c.get("seconds", 0) for c in
                                 json.loads((args.continue_run / "calls.json").read_text(encoding="utf-8"))))
                             if args.continue_run else time_limit,
                             output_tokens=generation_tokens,
                             structured=supports_structured_output(settings),
                             structured_method="function_calling" if settings.provider == "openai" else None)
        # 실행 동안 saver 연결을 유지한다. 함수 종료 시 연결이 닫힌다.
        with open_checkpointer(args.checkpoint, values) as saver:
            # 같은 thread_id에 새 입력을 겹쳐 쓰지 않는다. 검토 후 재개는 --resume으로만 한다.
            if args.checkpoint == "postgres" and checkpoint_exists(saver, thread_id):
                raise ValueError("checkpoint thread already exists; use --resume")
            result = run_loop(caller, articles, args.max_attempts, initial_state=initial,
                              checkpointer=saver, thread_id=thread_id,
                              # 검증 모드에서는 사람 interrupt를 열지 않는다(ADR-015).
                              review=args.verification == "off" and args.checkpoint == "postgres")
        if args.verification != "off":
            verification_history = []
            verification_calls = 0
            verification_reserved = 0
            last_record = None
            for index in range(args.verification_attempts):
                if not result.get("proposal") or result["status"] != "awaiting_human_review":
                    break
                vdir = output / f"verification-{index + 1}"
                vdir.mkdir(exist_ok=True)
                try:
                    record, verifier = verify_result(
                        "ontology", result, mode=args.verification, output_dir=vdir,
                        settings=settings, run_id=thread_id,
                        created_at=datetime.now(UTC).isoformat(), articles=articles,
                        shadow_gate=args.shadow_gate, values=values,
                        verifier_config=args.verifier_config)
                except Exception as exc:
                    metadata.update(verification_error=type(exc).__name__)
                    if args.verification == "live":
                        result["status"] = "blocked"
                    break
                last_record = record
                verification_history.append({
                    "round": index + 1, "verification_id": record.verification_id,
                    "final_decision": record.final_decision,
                    "activation_allowed": record.activation_allowed,
                    "mode": args.verification, "calls": len(verifier.journal),
                    "reserved": verifier.reserved})
                verification_calls += len(verifier.journal)
                verification_reserved += verifier.reserved
                result["verification"] = {"verification_id": record.verification_id,
                                          "final_decision": record.final_decision,
                                          "activation_allowed": record.activation_allowed,
                                          "mode": args.verification}
                if (args.verification == "live" and record.final_decision == "verified"
                        and record.activation_allowed):
                    result["status"] = "verified"
                    break
                if record.final_decision != "needs_revision":
                    break
                if index + 1 >= args.verification_attempts or result["attempt"] >= args.max_attempts:
                    break
                feedback = verification_feedback(record)
                if not feedback:
                    break
                initial_state = {key: result.get(key) for key in
                                 ("attempt", "proposal", "errors", "history", "status", "review")}
                # 검증 실패가 지목한 excerpt 예시를 다음 제안 전에 정규화로 제거한다.
                remove_examples = failed_example_ids(record)
                if remove_examples and isinstance(initial_state.get("proposal"), dict):
                    pruned, removed = prune_examples(initial_state["proposal"], remove_examples)
                    if removed:
                        initial_state["proposal"] = pruned
                        metadata.setdefault("feedback_pruned_examples", []).extend(removed)
                initial_state.update(errors=feedback, status="starting")
                try:
                    candidate = run_loop(caller, articles, args.max_attempts,
                                         initial_state=initial_state, review=False)
                except Exception as exc:
                    # 피드백 호출 예산·오류는 직전 후보를 유지하고 실행 실패로 승격하지 않는다.
                    metadata.setdefault("feedback_discarded", []).append({
                        "round": index + 1, "status": "error",
                        "error_type": type(exc).__name__})
                    break
                # 피드백 제안이 프로그램 검사를 통과하지 못하면 직전 후보를 유지한다.
                if candidate.get("status") != "awaiting_human_review":
                    metadata.setdefault("feedback_discarded", []).append({
                        "round": index + 1, "status": candidate.get("status"),
                        "errors": candidate.get("errors", [])})
                    break
                result = candidate
            if (args.verification == "live" and last_record is not None
                    and result.get("status") == "awaiting_human_review"):
                result["status"] = live_status(last_record)
            metadata.update(status=result["status"], verification_history=verification_history,
                            verification_calls=verification_calls,
                            verification_reserved_text_token_upper_bound=verification_reserved)
            if last_record is not None:
                metadata.update(verification_id=last_record.verification_id,
                                verification_decision=last_record.final_decision,
                                verification_activation_allowed=last_record.activation_allowed,
                                verification_mode=args.verification)
        (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        cards = render_cards(result, articles)
        if args.verification != "off":
            cards += (f"\n\n---\n검증 모드: {args.verification}. "
                      "LLM 적대 검증 기록(verification-*.json)을 따릅니다. "
                      "사람 승인 필수 게이트는 없습니다.\n")
        (output / "review-cards.md").write_text(cards, encoding="utf-8")
        metadata.update(status=result["status"], calls=prior_calls + caller.calls,
                        reserved_text_token_upper_bound=prior_reserved + caller.reserved,
                        review_request=result.get("review_request"))
    except Exception as exc:
        # 예외 본문에는 키·원문이 포함될 수 있으므로 예외 종류만 기록한다.
        metadata.update(status="failed_or_budget_stopped", error_type=type(exc).__name__)
    finally:
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Run:", output.resolve(), "status:", metadata["status"], "thread:", thread_id, flush=True)
    if metadata["status"] not in {"awaiting_human_review", "needs_review", "verified",
                                  *FINAL_REVIEW_STATUSES}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
