"""LLM 호출 공통 헬퍼: 예산 산술·프롬프트 해시·JSON 파싱·호출 저널. 모델 호출은 하지 않는다."""
import json
from pathlib import Path

from newscontext.com.contracts import sha256


class BudgetExceeded(RuntimeError):
    """호출 예산을 넘었을 때 발생하는 예외. 입력: 메시지. 출력: RuntimeError 하위 객체."""


def prompt_hash(system: str, body: str) -> str:
    """시스템·본문을 합친 UTF-8 SHA-256을 돌려준다. 입력: system·body. 출력: 64자리 해시."""
    return sha256((system + body).encode())


def reservation_chars(system: str, body: str, output_tokens: int, extra: int = 2048) -> int:
    """토큰 상한 추정을 문자 기준으로 계산한다.

    입력: system·body·output_tokens·extra. 출력: 예약 문자 수.
    UTF-8 바이트는 한글에서 약 3배 과대평가되므로 문자 수를 쓴다."""
    return len(system + body) + output_tokens + extra


def parse_json_text(text: str) -> dict:
    """앞뒤 설명·코드펜스가 있어도 첫 JSON 객체를 꺼낸다. 입력: text. 출력: 사전(실패는 빈 사전)."""
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = "\n".join(candidate.splitlines()[1:-1]).strip()
    try:
        value = json.loads(candidate)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        pass
    start = candidate.find("{")
    if start == -1:
        return {}
    depth = 0
    for index in range(start, len(candidate)):
        if candidate[index] == "{":
            depth += 1
        elif candidate[index] == "}":
            depth -= 1
            if depth == 0:
                try:
                    value = json.loads(candidate[start:index + 1])
                except json.JSONDecodeError:
                    return {}
                return value if isinstance(value, dict) else {}
    return {}


class CallJournal(list):
    """호출 이력을 모아 JSON으로 저장하는 리스트. 입력: path 선택. 출력: list처럼 쓰는 저널."""

    def __init__(self, path: Path | None = None):
        super().__init__()
        self.path = path

    def save(self) -> None:
        """현재 이력을 path에 저장한다. 입력: 없음. 출력: 없음(path가 없으면 생략)."""
        if self.path is not None:
            self.path.write_text(json.dumps(list(self), ensure_ascii=False, indent=2),
                                 encoding="utf-8")
