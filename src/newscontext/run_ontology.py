"""명시적 온톨로지 실험 실행 도구. 모델 호출과 비공개 파일 기록을 담당한다."""
import argparse
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context

from .contracts import sha256
from .llm import invoke_model, make_chat_model, settings_from, supports_structured_output
from .ontology_pilot import OntologyProposal, article_excerpts, load_inputs, render_cards, run_loop
from .prompts import ONTOLOGY_SYSTEM as SYSTEM, ONTOLOGY_USER_RULES, json_block, render_user_prompt


# 이 실험(관세 온톨로지) 전용 입력. 다른 도메인은 이 상수를 교체한다.
PILOT_QUESTION = "한미 상호관세의 발언·발표·확정·시행 과정에서 무엇이 달라졌고 해석이 어떻게 갈리는가?"
PILOT_DOMAIN_RULES = "- 한국/일본, 상호관세/자동차, 장중/마감도 구분한다."


class BudgetExceeded(RuntimeError):
    """모델 호출 예약 예산이 부족할 때 발생하는 예외. 입력: 오류 메시지. 출력: RuntimeError 하위 예외 객체."""
    pass


class PilotCaller:
    """온톨로지 모델 호출과 예산·기록을 관리한다.

    입력: 생성자에 모델·원문·출력 경로·호출 상한을 전달한다.
    출력: (이전 후보, 오류)→새 후보 사전으로 호출 가능한 객체. 외부 호출·파일 저장은 여기서 처리한다."""
    def __init__(self, model, articles, output: Path, *, max_calls=3, token_budget=250_000,
                 timeout_seconds=300, output_tokens=4096, structured=False):
        """요청 환경과 예산을 준비한다.

        입력: model 채팅 모델, articles 기사 사전, output 기존 결과 폴더, max_calls 최대 호출 수,
            token_budget 누적 예약 상한, timeout_seconds 요청 시작 허용 초, output_tokens 출력 상한,
            structured이면 지원 공급자에 with_structured_output을 사용한다.
        출력: 없음. 시간 제한은 호출 전 게이트이며 진행 중 요청의 강제 취소 타이머가 아니다."""
        self.model, self.articles, self.output = model, articles, output
        self.max_calls, self.token_budget, self.output_tokens = max_calls, token_budget, output_tokens
        self.deadline = time.monotonic() + timeout_seconds
        self.structured = structured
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
        reservation = len((SYSTEM + body).encode()) + self.output_tokens + 2048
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
                    self.model, [SystemMessage(SYSTEM), HumanMessage(body)], use_schema)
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


def main():
    """명시적으로 승인된 표본 실험 또는 계속 실행을 수행한다.

    입력: CLI의 pilot_dir/--env-file/필수 --live 및 선택 --max-attempts/--continue-run.
    출력: 반환값 없이 결과·검토 카드·실행 이력을 새 폴더에 저장하고 경로·상태를 출력한다.
    계속 실행은 입력·모델·기존 횟수/예약을 대조하며 검토 대기 외 결과는 종료 코드 1이다."""
    parser = argparse.ArgumentParser(description="Generate an ontology candidate, never approve or write the KG")
    parser.add_argument("pilot_dir", type=Path)
    parser.add_argument("--env-file", type=Path, required=True, help="Explicit environment-file authorization")
    parser.add_argument("--live", action="store_true", help="Allow model calls")
    parser.add_argument("--max-attempts", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--continue-run", type=Path, help="Explicit continuation; preserves prior attempts and reservation")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required; no calls were made")
    values = {**dotenv_values(args.env_file, interpolate=False), **os.environ}
    settings = settings_from(values)
    manifest, articles = load_inputs(args.pilot_dir)
    if len(articles) > 30:
        raise ValueError("pilot is limited to at most 30 articles")
    initial = None
    prior_calls = 0
    prior_reserved = 0
    prior_run = None
    manifest_hash = sha256((args.pilot_dir / "manifest.json").read_bytes())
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
    metadata = {"provider": settings.provider, "model": settings.model, "status": "running",
                "input_manifest_sha256": manifest_hash,
                "article_count": len(articles), "max_attempts": args.max_attempts,
                "token_reservation_budget": 250_000, "output_token_limit_per_call": 4096,
                "time_limit_seconds": 300, "sdk_retries": 0,
                "mode": "retrospective", "human_approval": "pending",
                "structured_output": supports_structured_output(settings),
                "checkpoint": "in-memory: no automatic resume; durable PostgresSaver not applied",
                "parent_run": str(args.continue_run) if args.continue_run else None,
                "code_hashes": {name: sha256(Path(__file__).with_name(name).read_bytes())
                                for name in ["run_ontology.py", "ontology_pilot.py", "llm.py"]},
                "source_status": manifest["status"]}
    meta_path = output / "run.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Provider={settings.provider}, model={settings.model}, articles={len(articles)}", flush=True)
    try:
        caller = PilotCaller(make_chat_model(settings), articles, output,
                             max_calls=args.max_attempts - prior_calls, token_budget=250_000 - prior_reserved,
                             timeout_seconds=max(1, 300 - sum(c.get("seconds", 0) for c in
                                 json.loads((args.continue_run / "calls.json").read_text(encoding="utf-8"))))
                             if args.continue_run else 300,
                             structured=supports_structured_output(settings))
        result = run_loop(caller, articles, args.max_attempts, initial_state=initial)
        (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        (output / "review-cards.md").write_text(render_cards(result, articles), encoding="utf-8")
        metadata.update(status=result["status"], calls=prior_calls + caller.calls,
                        reserved_text_token_upper_bound=prior_reserved + caller.reserved)
    except Exception as exc:
        # 예외 본문에는 키·원문이 포함될 수 있으므로 예외 종류만 기록한다.
        metadata.update(status="failed_or_budget_stopped", error_type=type(exc).__name__)
    finally:
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Run:", output.resolve(), "status:", metadata["status"], flush=True)
    if metadata["status"] != "awaiting_human_review":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
