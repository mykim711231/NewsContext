"""프롬프트가 다른 소규모 JSON 실험에서 재사용하는 호출·예산·비공개 기록 경계."""
import json
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import tracing_context

from .contracts import sha256


class BoundedJsonCaller:
    """단계별 JSON 요청을 상한 안에서 기록·호출한다.

    입력: 생성자에 모델·경로·프롬프트·상한을 전달한다. 출력: (단계명,요청)으로 호출 가능한 객체.
    생성 계약 검증·자동 재시도·다른 공급자 전환은 하지 않는다."""

    def __init__(self, model, output: Path, prompts: dict[str, str], *, max_calls=2,
                 token_budget=32000, output_tokens=600, seconds=120, clock=time.monotonic):
        """실험 호출 환경을 준비한다.

        입력: model 채팅 모델, output 기존 비공개 폴더, prompts 단계별 시스템 문구,
            max_calls 호출 상한(1~3), token_budget 예약 총량, output_tokens 출력 상한,
            seconds 새 요청 시작 허용 초, clock 주입 시계. 출력: 없음. 실행 중 강제 취소 타이머는 아니다."""
        if not 1 <= max_calls <= 3 or min(token_budget, output_tokens, seconds) <= 0:
            raise ValueError("invalid runtime budget")
        self.model, self.output, self.prompts = model, output, dict(prompts)
        self.max_calls, self.token_budget, self.output_tokens = max_calls, token_budget, output_tokens
        self.clock, self.deadline = clock, clock()+seconds
        self.journal, self.reserved = [], 0

    def save(self):
        """호출 이력을 저장한다. 입력: 없음(self 상태). 출력: 없음(calls.json 갱신)."""
        (self.output/"calls.json").write_text(json.dumps(self.journal, ensure_ascii=False, indent=2), encoding="utf-8")

    def __call__(self, step: str, request: dict) -> dict:
        """단계 요청을 한 번 호출한다.

        입력: step 등록된 프롬프트 키, request JSON 사전. 출력: 응답 사전(파싱 실패는 빈 사전).
        요청 전 예산·기록을 확정한다. 예산 초과와 I/O 예외는 전파하며 예외 본문은 기록하지 않는다."""
        system = self.prompts[step]
        body = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
        reserve = len((system+body).encode())+self.output_tokens+2048
        if (len(self.journal) >= self.max_calls or self.reserved+reserve > self.token_budget
                or self.clock() >= self.deadline):
            raise ValueError("runtime request budget exhausted")
        number = len(self.journal)+1
        entry = dict(call=number, step=step, status="reserved", reservation=reserve,
                     prompt_hash=sha256((system+body).encode()))
        self.reserved += reserve
        self.journal.append(entry)
        self.save()
        (self.output/f"input-{number}.private.json").write_text(body, encoding="utf-8")
        (self.output/f"system-{number}.txt").write_text(system, encoding="utf-8")
        started = self.clock()
        try:
            with tracing_context(enabled=False):
                response = self.model.invoke([SystemMessage(system), HumanMessage(body)])
            entry.update(status="received", seconds=round(self.clock()-started, 3), usage=response.usage_metadata or {})
            text = response.content
            if isinstance(text, list):
                text = "".join(b.get("text", "") for b in text if isinstance(b, dict) and b.get("type") == "text")
            if not isinstance(text, str):
                raise ValueError("JSON text response required")
            (self.output/f"response-{number}.private.txt").write_text(text, encoding="utf-8")
            try:
                result = json.loads(text)
            except json.JSONDecodeError:
                entry["parse_error"] = True
                return {}
            if not isinstance(result, dict):
                entry["parse_error"] = True
                return {}
            return result
        except Exception as exc:
            entry.update(status="failed_or_unknown", error_type=type(exc).__name__)
            raise
        finally:
            self.save()
