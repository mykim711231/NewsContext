"""명시적 모델 호출과 비공개 파일 산출물. DB·웹·자동 승인 없음."""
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
from pydantic import ValidationError

from newscontext.checkpointing import checkpoint_exists, open_checkpointer
from newscontext.com.contracts import sha256
from newscontext.com.llm import invoke_model, make_chat_model, settings_from, supports_structured_output
from newscontext.com.prompts import (
    REPORT_QUOTES_SYSTEM, REPORT_REVISE_SYSTEM, REPORT_SELECT_SYSTEM, REPORT_SYSTEM as SYSTEM,
    REPORT_USER_RULES, json_block, render_user_prompt,
)
from newscontext.report.contracts import Patch, Quotes, Row, SLOTS, Selection, Source, Table
from newscontext.report.orchestration import revise_report_table, run_report
from newscontext.report.render import render_report
from newscontext.review_runtime import build_decision, file_hashes, load_run_record, verify_resume, write_review_result
from newscontext.verification.gate import live_status, verification_feedback, verify_result


# 이 실험(관세 회고) 전용 규칙. 다른 도메인은 이 상수를 교체한다.
PILOT_DOMAIN_RULES = "- policy_scope: 상호관세 reciprocal, 자동차 automobile, 그 외 other/unspecified."


def load_sources(path: Path, expected_hash: str | None = None) -> tuple[Source, ...]:
    """저장 입력 파일을 읽고 실험 범위를 검사한다.

    입력: path sources 목록이 있는 JSON 경로, expected_hash 파일 SHA-256(선택).
    출력: Source 튜플. 해시 불일치·중복·1~30건/본문 총 12만 자 범위 위반은 ValueError다."""
    raw = path.read_bytes()
    if expected_hash and sha256(raw) != expected_hash:
        raise ValueError("input hash mismatch")
    payload = json.loads(raw)
    rows = payload["sources"]
    if not 1 <= len(rows) <= 30:
        raise ValueError("pilot requires 1..30 sources")
    result = tuple(Source(source_id=r["source_id"], url=r["url"], content=r["content"],
                          list_date=r.get("date")) for r in rows)
    if sum(len(s.content) for s in result) > 120_000:
        raise ValueError("pilot content limit exceeded")
    if len({s.source_id for s in result}) != len(result):
        raise ValueError("duplicate source ID")
    return result

def compact_evidence(evidence: dict | None, context_limit: int = 120) -> dict:
    """선택·수정 프롬프트에 넣을 후보 근거를 짧게 만든다.

    입력: evidence evidence_id→구간 사전, context_limit 앞뒤 문맥 최대 길이.
    출력: evidence_id→source_id·text·짧은 context 사전. 원문 전체·기사 본문은 넣지 않는다."""
    compact = {}
    for key, item in (evidence or {}).items():
        if not isinstance(item, dict):
            continue
        compact[key] = {"source_id": item.get("source_id", ""),
                        "text": item.get("text", ""),
                        "context": (item.get("context") or "")[:context_limit]}
    return compact


def selection_to_table(selection: Selection, quotes: Quotes | None) -> Table:
    """1단계 선택과 2단계 인용을 Table로 합친다.

    입력: selection 근거 선택 결과, quotes 인용 결과(없으면 None). 출력: 검증 전 Table.
    인용이 없는 행은 빈 문자열로 두며, 최종 검증은 validate_table이 담당한다."""
    by_row = {}
    for item in quotes.rows if quotes else ():
        by_row.setdefault(item.row_id, item)
    rows = []
    for item in selection.rows:
        quote = by_row.get(item.row_id)
        rows.append(Row(row_id=item.row_id, status=item.status, evidence_id=item.evidence_id,
                        actor_quote=quote.actor_quote if quote else "",
                        time_quote=quote.time_quote if quote else "",
                        policy_scope=item.policy_scope, reason=item.reason))
    return Table(rows=tuple(rows))


class ReportCaller:
    """외부 모델 호출의 예산과 비공개 실행 기록을 관리한다.

    입력: 생성자에 모델·저장 경로·질문·상한을 전달한다.
    출력: 요청 사전을 모델 결과 사전으로 바꾸는 호출 객체. 호출/파일 저장은 이 경계에서만 수행한다."""
    def __init__(self, model, output: Path, question: str, *, max_calls=3, token_budget=250_000,
                 output_tokens=3500, seconds=180, clock=time.monotonic, structured=False,
                 structured_method: str | None = None):
        """호출 환경과 상한을 준비한다.

        입력: model LangChain 모델, output 기존 결과 폴더, question 연구 질문,
            max_calls 최대 호출 수, token_budget 누적 예약 상한, output_tokens 호출당 출력 상한,
            seconds 요청 시작 허용 시간, clock 주입 가능한 단조 시계(초),
            structured이면 지원 공급자에 with_structured_output을 사용한다.
            structured_method 공급자별 구조화 출력 방식(예: openai function_calling).
        출력: 없음. seconds는 요청 전 검사이며 실행 중 요청을 취소하는 타이머가 아니다."""
        self.model, self.output, self.question = model, output, question
        self.max_calls, self.token_budget, self.output_tokens = max_calls, token_budget, output_tokens
        self.clock, self.deadline = clock, clock() + seconds
        self.structured, self.structured_method = structured, structured_method
        self.journal = []
        self.reserved = 0

    def __call__(self, request):
        """요청 모드에 따라 2단계 추출 또는 부분 수정을 실행한다.

        입력: request 모드(extract/patch)와 근거·계약 사전.
        출력: extract는 2단계 Table 사전, patch는 파싱한 JSON. 예산 초과는 ValueError다."""
        if request.get("mode") == "extract":
            return self._two_stage(request)
        if request.get("mode") == "revise":
            template = [dict(row_id=key, status="insufficient", evidence_id=None, actor_quote="",
                             time_quote="", policy_scope="unspecified", reason="근거 미확인")
                        for key in SLOTS]
            sections = [
                ("항목과 후보", "candidates", json_block({"candidates": request.get("candidates")})),
                ("후보 근거", "evidence", json_block(compact_evidence(request.get("evidence")))),
                ("이전 결과", "previous", json_block(request.get("previous"))),
                ("검증 지적", "verification", json_block(request.get("findings") or [])),
                ("질문", "question", self.question),
                ("작업", "task", "검증 지적과 관련된 행만 최소 수정하고 다른 행·필드는 유지한다. "
                                 "근거가 없으면 insufficient로 둔다."),
                ("추출 규칙", "rules", REPORT_USER_RULES + "\n" + PILOT_DOMAIN_RULES),
                ("출력 스키마", "output_schema", json_block(Table.model_json_schema())),
                ("행 템플릿", "row_template", json_block(template)),
            ]
            return self._send("revise", REPORT_REVISE_SYSTEM,
                              render_user_prompt("검증 피드백 수정 요청", sections), Table)
        sections = [
            ("항목과 후보", "candidates", json_block({"candidates": request.get("candidates")})),
            ("후보 근거 원문", "evidence", json_block(compact_evidence(request.get("evidence")))),
            ("이전 결과", "previous", json_block(request.get("previous"))),
            ("수정 지시", "issues", json_block(request.get("issues", []))),
            ("질문", "question", self.question),
            ("작업", "task", "patch: issues가 지정한 행·필드만 바꾸는 changes JSON을 만든다."),
            ("추출 규칙", "rules", REPORT_USER_RULES + "\n" + PILOT_DOMAIN_RULES),
            ("출력 스키마", "output_schema", json_block(Patch.model_json_schema())),
        ]
        return self._send(request.get("mode", "patch"), SYSTEM,
                          render_user_prompt("보고서 부분 수정 요청", sections), Patch)

    def _two_stage(self, request):
        """근거 선택 후 선택 구간에서 인용을 추출해 Table 사전을 만든다.

        입력: request extract 요청(candidates/evidence 등). 출력: Table 사전 또는 {}.
        선택 스키마 실패는 {}로 돌려 재시도를 허용하고, 인용 실패는 빈 인용으로 진행한다."""
        template = [
            {"row_id": key, "status": "insufficient", "evidence_id": None,
             "policy_scope": "unspecified", "reason": "근거 미확인"} for key in SLOTS
        ]
        select_body = render_user_prompt("근거 선택 요청", [
            ("항목과 후보", "candidates", json_block({"candidates": request.get("candidates")})),
            ("후보 근거", "evidence", json_block(compact_evidence(request.get("evidence")))),
            ("질문", "question", self.question),
            ("작업", "task", "각 evidence_id의 text·context를 읽고 질문에 맞는 근거만 고른다. "
                             "status·evidence_id·policy_scope·reason만 정하고 인용문은 쓰지 않는다."),
            ("추출 규칙", "rules", REPORT_USER_RULES + "\n" + PILOT_DOMAIN_RULES),
            ("출력 스키마", "output_schema", json_block(Selection.model_json_schema())),
            ("행 템플릿", "row_template", json_block(template)),
        ])
        try:
            selection = Selection.model_validate(
                self._send("select", REPORT_SELECT_SYSTEM, select_body, Selection))
        except ValidationError:
            return {}
        evidence = request.get("evidence") or {}
        articles = request.get("articles") or {}
        rows = []
        for item in selection.rows:
            segment = evidence.get(item.evidence_id) if item.evidence_id else None
            source_id = (segment or {}).get("source_id", "")
            rows.append({"row_id": item.row_id, "status": item.status,
                         "evidence_id": item.evidence_id, "source_id": source_id,
                         "context": (segment or {}).get("context", ""),
                         "article": articles.get(source_id, "")})
        quote_body = render_user_prompt("인용 추출 요청", [
            ("선택 결과", "rows", json_block(rows)),
            ("작업", "task", "선택된 같은 기사 본문에서 actor_quote·time_quote만 그대로 복사한다."),
            ("출력 스키마", "output_schema", json_block(Quotes.model_json_schema())),
        ])
        try:
            quotes = Quotes.model_validate(
                self._send("quotes", REPORT_QUOTES_SYSTEM, quote_body, Quotes))
        except ValidationError:
            quotes = None
        return selection_to_table(selection, quotes).model_dump()

    def _send(self, mode, system, body, schema=None):
        """예산을 예약하고 모델을 한 번 호출해 JSON을 파싱한다.

        입력: mode 기록용 모드, system 시스템 프롬프트, body 사용자 프롬프트,
            schema 지원 시 with_structured_output에 쓸 Pydantic 모델(선택).
        출력: 파싱한 값; 파싱 실패는 빈 사전. 예산 초과는 ValueError, 호출 오류는 전파한다."""
        # 토큰 상한 추정은 문자 수를 쓴다. UTF-8 바이트는 한글에서 약 3배 과대평가된다.
        reservation = len(system + body) + self.output_tokens + 2048
        if (len(self.journal) >= self.max_calls or self.reserved + reservation > self.token_budget
                or self.clock() >= self.deadline):
            raise ValueError("request budget exhausted")
        self.reserved += reservation
        number = len(self.journal) + 1
        entry = dict(call=number, mode=mode, status="reserved", reservation=reservation,
                     prompt_hash=sha256((system + body).encode()))
        self.journal.append(entry)
        self.save()
        (self.output / f"input-{number}.private.txt").write_text(body, encoding="utf-8")
        tick = self.clock()
        use_schema = schema if self.structured else None
        try:
            with tracing_context(enabled=False):
                text, parsed, parsing_error, usage = invoke_model(
                    self.model, [SystemMessage(system), HumanMessage(body)], use_schema,
                    self.structured_method)
            entry.update(status="received", seconds=round(self.clock()-tick, 3), usage=usage)
            # function_calling 구조화 출력은 메시지 본문이 비므로 파싱 결과를 기록한다.
            recorded = text if text.strip() or parsed is None else json.dumps(parsed, ensure_ascii=False, indent=2)
            (self.output / f"response-{number}.private.txt").write_text(recorded, encoding="utf-8")
            if parsing_error is not None:
                entry["structured_error"] = type(parsing_error).__name__
                return {}
            if use_schema is not None:
                return parsed if isinstance(parsed, dict) else {}
            if text.strip().startswith("```"):
                text = "\n".join(text.strip().splitlines()[1:-1])
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                entry["parse_error"] = True
                return {}
        except Exception as exc:
            entry.update(status="failed_or_unknown", error_type=type(exc).__name__)
            raise
        finally:
            self.save()

    def save(self):
        """현재 호출 이력을 저장한다. 입력: 없음(self의 journal/output 사용). 출력: 없음(calls.json 갱신)."""
        (self.output / "calls.json").write_text(json.dumps(self.journal, ensure_ascii=False, indent=2),
                                                encoding="utf-8")


CODE_FILES = ["run_report.py", "report_orchestration.py", "report_contracts.py", "llm.py",
              "checkpointing.py", "review_contracts.py", "review_runtime.py",
              "verification_contracts.py", "adversarial_verification.py",
              "verification_runtime.py", "verification_llm.py", "verification_gate.py"]
FINAL_REVIEW_STATUSES = {"approved", "rejected", "held"}


def _resume_generate(request):
    """검토 재개 중 모델 호출을 차단한다.

    입력: request 생성/수정 요청. 출력: 없음(항상 RuntimeError).
    재개는 interrupt 이후 review 노드만 다시 실행하므로 생성 호출이 필요 없다."""
    raise RuntimeError("model calls are not allowed during review resume")


def main():
    """CLI 인자로 원문·모델을 준비하고 실험 산출물을 저장하거나 검토를 재개한다.

    입력: 명령행의 input/--question/--env-file 및 선택 --expected-hash/--max-attempts·--checkpoint·
        --thread-id·--verification off|shadow|live/--shadow-gate, --verification-attempts,
        또는 --resume 실행 폴더/--decision/--reviewer/--review-note, 필수 --live.
    출력: 반환값 없음; data/report-runs 또는 기존 실행 폴더에 파일 저장 후 경로·상태 출력.
    기본 shadow는 LLM 적대 검증 기록을 남기고, --verification off + postgres일 때만 사람 검토 interrupt를 쓴다.
    검토 대기·승인·거절·보류가 아니면 종료 코드 1이며 자동 승인·DB 쓰기는 하지 않는다."""
    parser = argparse.ArgumentParser(description="저장 원문 근거표 실험. 자동 승인·DB 쓰기 없음")
    parser.add_argument("input", type=Path)
    parser.add_argument("--expected-hash")
    parser.add_argument("--question", required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--max-attempts", type=int, choices=range(1, 4), default=3)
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
        parser.error("모델 호출·체크포인트 쓰기는 --live가 필요합니다")
    sources = load_sources(args.input, args.expected_hash)
    values = {**dotenv_values(args.env_file, interpolate=False), **os.environ}
    code_hashes = file_hashes({name: Path(__file__).resolve().parent.parent / name for name in CODE_FILES})
    input_hash = sha256(args.input.read_bytes())

    if args.resume:
        if args.checkpoint != "postgres" or not args.decision or not args.reviewer:
            parser.error("--resume requires --checkpoint postgres, --decision and --reviewer")
        try:
            decision = build_decision(args.decision, args.reviewer, args.review_note)
        except ValueError as exc:
            parser.error(str(exc))
        record = load_run_record(args.resume)
        if record.get("question") != args.question:
            raise ValueError("resume question mismatch")
        thread_id = verify_resume(record, input_hashes={"input_file_hash": input_hash},
                                  code_hashes=code_hashes)
        # 재개는 체크포인트의 review 노드만 다시 실행한다. 모델 호출은 일어나지 않는다.
        with open_checkpointer("postgres", values) as saver:
            if not checkpoint_exists(saver, thread_id):
                raise ValueError("checkpoint thread not found")
            result = run_report(_resume_generate, sources, record.get("max_attempts", 3),
                                checkpointer=saver, thread_id=thread_id, review=True,
                                resume=decision.model_dump())
        write_review_result(args.resume, thread_id=thread_id, state=result["state"], decision=decision)
        print("재개:", args.resume.resolve(), "검토 상태:", result["state"]["status"])
        if result["state"]["status"] not in FINAL_REVIEW_STATUSES:
            raise SystemExit(1)
        return

    settings = settings_from(values)
    output = Path("data/report-runs") / uuid4().hex[:12]
    output.mkdir(parents=True, exist_ok=False)
    structured = supports_structured_output(settings)
    thread_id = args.thread_id or ("report-" + uuid4().hex[:12])
    record = dict(provider=settings.provider, model=settings.model, status="started",
                  input_file_hash=input_hash, question=args.question,
                  source_count=len(sources), max_attempts=args.max_attempts,
                  structured_output=structured, checkpoint=args.checkpoint, thread_id=thread_id,
                  checkpoint_schema=values.get("CHECKPOINT_DATABASE_SCHEMA") or "langgraph",
                  code_hashes=code_hashes, verification_mode=args.verification,
                  human_approval="pending" if args.verification == "off" else "not_required",
                  historical_replay_verified=False, automatic_approval=False)
    slow = settings.provider in {"nvidia", "ollama_local", "ollama_cloud"}
    ollama = settings.provider in {"ollama_local", "ollama_cloud"}
    generation_tokens = 32000 if ollama else 16000 if slow else 3500
    caller = ReportCaller(make_chat_model(
        settings, max_output_tokens=generation_tokens,
        json_mode=settings.provider in {"ollama_local", "ollama_cloud"}), output,
                          args.question, max_calls=args.max_attempts + 1, structured=structured,
                          output_tokens=generation_tokens,
                          seconds=900 if settings.provider in {"ollama_local", "ollama_cloud"} else 600 if slow else 180,
                          structured_method="function_calling" if settings.provider == "openai" else None)
    try:
        # 실행 동안 saver 연결을 유지한다. 함수 종료 시 연결이 닫힌다.
        with open_checkpointer(args.checkpoint, values) as saver:
            # 같은 thread_id에 새 입력을 겹쳐 쓰지 않는다. 검토 후 재개는 --resume으로만 한다.
            if args.checkpoint == "postgres" and checkpoint_exists(saver, thread_id):
                raise ValueError("checkpoint thread already exists; use --resume")
            # 검증 모드에서는 사람 interrupt를 열지 않는다(ADR-015).
            result = run_report(caller, sources, args.max_attempts, checkpointer=saver,
                                thread_id=thread_id,
                                review=args.verification == "off" and args.checkpoint == "postgres")
        if args.verification != "off":
            verification_history = []
            verification_calls = 0
            verification_reserved = 0
            revision_calls = 0
            revision_reserved = 0
            last_verification = None
            for index in range(args.verification_attempts):
                state = result["state"]
                if (not state.get("table")
                        or state["status"] not in {"awaiting_human_review", "needs_review"}):
                    break
                vdir = output / f"verification-{index + 1}"
                vdir.mkdir(exist_ok=True)
                try:
                    verification, verifier = verify_result(
                        "report", result, mode=args.verification, output_dir=vdir,
                        settings=settings, run_id=thread_id,
                        created_at=datetime.now(UTC).isoformat(), shadow_gate=args.shadow_gate,
                        values=values, verifier_config=args.verifier_config)
                except Exception as exc:
                    record.update(verification_error=type(exc).__name__)
                    if args.verification == "live":
                        result["state"]["status"] = "blocked"
                    break
                last_verification = verification
                verification_history.append({
                    "round": index + 1, "verification_id": verification.verification_id,
                    "final_decision": verification.final_decision,
                    "activation_allowed": verification.activation_allowed,
                    "mode": args.verification, "calls": len(verifier.journal),
                    "reserved": verifier.reserved})
                verification_calls += len(verifier.journal)
                verification_reserved += verifier.reserved
                result["state"]["verification"] = {
                    "verification_id": verification.verification_id,
                    "final_decision": verification.final_decision,
                    "activation_allowed": verification.activation_allowed,
                    "mode": args.verification}
                if (args.verification == "live" and verification.final_decision == "verified"
                        and verification.activation_allowed):
                    result["state"]["status"] = "verified"
                    break
                if verification.final_decision != "needs_revision":
                    break
                if index + 1 >= args.verification_attempts:
                    break
                findings = verification_feedback(verification)
                if not findings:
                    break
                revision_dir = output / f"revision-{index + 1}"
                revision_dir.mkdir(exist_ok=True)
                revision_caller = ReportCaller(
                    make_chat_model(settings, max_output_tokens=generation_tokens,
                                    json_mode=settings.provider in {"ollama_local", "ollama_cloud"}),
                    revision_dir,
                    args.question, max_calls=1, token_budget=150_000, structured=structured,
                    output_tokens=generation_tokens,
                    seconds=600 if settings.provider == "nvidia" else 180,
                    structured_method="function_calling" if settings.provider == "openai" else None)
                try:
                    revision = revise_report_table(revision_caller, sources, result, findings)
                except Exception as exc:
                    record.setdefault("revision_history", []).append({
                        "round": index + 1, "status": "error",
                        "error_type": type(exc).__name__,
                        "calls": len(revision_caller.journal),
                        "reserved": revision_caller.reserved})
                    break
                revision_calls += len(revision_caller.journal)
                revision_reserved += revision_caller.reserved
                record.setdefault("revision_history", []).append({
                    "round": index + 1, "status": revision["state"]["status"],
                    "attempt": revision["state"].get("attempt"),
                    "issues": revision["state"].get("issues", []),
                    "calls": len(revision_caller.journal),
                    "reserved": revision_caller.reserved})
                # 프로그램·커버리지 회귀 수정은 폐기하고 직전 검증 후보를 유지한다.
                if revision["state"]["status"] != "awaiting_human_review":
                    break
                result = revision
            if (args.verification == "live" and last_verification is not None
                    and result["state"].get("status") == "awaiting_human_review"):
                result["state"]["status"] = live_status(last_verification)
            record.update(verification_history=verification_history,
                          verification_calls=verification_calls,
                          verification_reserved_text_token_upper_bound=verification_reserved,
                          revision_calls=revision_calls,
                          revision_reserved_text_token_upper_bound=revision_reserved)
            if last_verification is not None:
                record.update(verification_id=last_verification.verification_id,
                              verification_decision=last_verification.final_decision,
                              verification_activation_allowed=last_verification.activation_allowed,
                              verification_mode=args.verification)
        (output / "result.private.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
        (output / "report.private.md").write_text(render_report(result, sources), encoding="utf-8")
        record.update(status=result["state"]["status"], attempts=result["state"]["attempt"],
                      coverage=result["state"].get("coverage"),
                      review_request=result["state"].get("review_request"))
    except Exception as exc:
        record.update(status="failed_or_budget_stopped", error_type=type(exc).__name__)
    record.update(calls=len(caller.journal), reserved=caller.reserved,
                  usage={key: sum(c.get("usage", {}).get(key, 0) for c in caller.journal)
                         for key in ["input_tokens", "output_tokens", "total_tokens"]})
    (output / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("결과:", output.resolve(), "검토 상태:", record["status"], "thread:", thread_id)
    if record["status"] not in {"awaiting_human_review", "needs_review", "verified",
                                *FINAL_REVIEW_STATUSES}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
