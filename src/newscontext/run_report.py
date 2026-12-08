"""명시적 모델 호출과 비공개 파일 산출물. DB·웹·자동 승인 없음."""
import argparse
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values
from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context
from pydantic import ValidationError

from .contracts import sha256
from .llm import invoke_model, make_chat_model, settings_from, supports_structured_output
from .prompts import (
    REPORT_QUOTES_SYSTEM, REPORT_SELECT_SYSTEM, REPORT_SYSTEM as SYSTEM,
    REPORT_USER_RULES, json_block, render_user_prompt,
)
from .report_contracts import Patch, Quotes, Row, SLOTS, Selection, Source, Table
from .report_orchestration import run_report
from .report_render import render_report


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

def selection_to_table(selection: Selection, quotes: Quotes | None) -> Table:
    """1단계 선택과 2단계 인용을 Table로 합친다.

    입력: selection 근거 선택 결과, quotes 인용 결과(없으면 None). 출력: 검증 전 Table.
    인용이 없는 행은 빈 문자열로 두며, 최종 검증은 validate_table이 담당한다."""
    by_row = {q.row_id: q for q in quotes.rows} if quotes else {}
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
                 output_tokens=3500, seconds=180, clock=time.monotonic, structured=False):
        """호출 환경과 상한을 준비한다.

        입력: model LangChain 모델, output 기존 결과 폴더, question 연구 질문,
            max_calls 최대 호출 수, token_budget 누적 예약 상한, output_tokens 호출당 출력 상한,
            seconds 요청 시작 허용 시간, clock 주입 가능한 단조 시계(초),
            structured이면 지원 공급자에 with_structured_output을 사용한다.
        출력: 없음. seconds는 요청 전 검사이며 실행 중 요청을 취소하는 타이머가 아니다."""
        self.model, self.output, self.question = model, output, question
        self.max_calls, self.token_budget, self.output_tokens = max_calls, token_budget, output_tokens
        self.clock, self.deadline = clock, clock() + seconds
        self.structured = structured
        self.journal = []
        self.reserved = 0

    def __call__(self, request):
        """요청 모드에 따라 2단계 추출 또는 부분 수정을 실행한다.

        입력: request 모드(extract/patch)와 근거·계약 사전.
        출력: extract는 2단계 Table 사전, patch는 파싱한 JSON. 예산 초과는 ValueError다."""
        if request.get("mode") == "extract":
            return self._two_stage(request)
        sections = [
            ("항목과 후보", "candidates", json_block({"candidates": request.get("candidates")})),
            ("후보 근거 원문", "evidence", json_block(request.get("evidence"))),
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
            ("질문", "question", self.question),
            ("작업", "task", "각 행의 status·evidence_id·policy_scope·reason만 정한다. 인용문은 쓰지 않는다."),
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
        reservation = len((system + body).encode()) + self.output_tokens + 2048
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
                    self.model, [SystemMessage(system), HumanMessage(body)], use_schema)
            entry.update(status="received", seconds=round(self.clock()-tick, 3), usage=usage)
            (self.output / f"response-{number}.private.txt").write_text(text, encoding="utf-8")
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


def main():
    """CLI 인자로 원문·모델을 준비하고 실험 산출물을 저장한다.

    입력: 명령행의 input/--question/--env-file 및 선택 --expected-hash/--max-attempts, 필수 --live.
    출력: 반환값 없음; data/report-runs에 파일 저장 후 경로·상태 출력.
    검토 대기가 아닌 결과는 종료 코드 1이며 자동 승인·DB 쓰기는 하지 않는다."""
    parser = argparse.ArgumentParser(description="저장 원문 근거표 실험. 자동 승인·DB 쓰기 없음")
    parser.add_argument("input", type=Path)
    parser.add_argument("--expected-hash")
    parser.add_argument("--question", required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--max-attempts", type=int, choices=range(1, 4), default=3)
    args = parser.parse_args()
    if not args.live:
        parser.error("모델 호출은 --live가 필요합니다")
    sources = load_sources(args.input, args.expected_hash)
    settings = settings_from({**dotenv_values(args.env_file, interpolate=False), **os.environ})
    output = Path("data/report-runs") / uuid4().hex[:12]
    output.mkdir(parents=True, exist_ok=False)
    structured = supports_structured_output(settings)
    record = dict(provider=settings.provider, model=settings.model, status="started",
                  input_file_hash=sha256(args.input.read_bytes()), question=args.question,
                  source_count=len(sources), max_attempts=args.max_attempts,
                  structured_output=structured,
                  checkpoint="in-memory: no automatic resume; durable PostgresSaver not applied",
                  historical_replay_verified=False, automatic_approval=False)
    caller = ReportCaller(make_chat_model(settings, max_output_tokens=3500), output, args.question,
                          max_calls=args.max_attempts + 1, structured=structured)
    try:
        result = run_report(caller, sources, args.max_attempts)
        (output / "result.private.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")
        (output / "report.private.md").write_text(render_report(result, sources), encoding="utf-8")
        record.update(status=result["state"]["status"], attempts=result["state"]["attempt"])
    except Exception as exc:
        record.update(status="failed_or_budget_stopped", error_type=type(exc).__name__)
    record.update(calls=len(caller.journal), reserved=caller.reserved,
                  usage={key: sum(c.get("usage", {}).get(key, 0) for c in caller.journal)
                         for key in ["input_tokens", "output_tokens", "total_tokens"]})
    (output / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("결과:", output.resolve(), "검토 상태:", record["status"])
    if record["status"] != "awaiting_human_review":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
