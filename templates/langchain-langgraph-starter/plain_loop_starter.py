"""LangChain/LangGraph 시작 템플릿: 일반 루프(모델 호출→검사→재시도) 최소 예제.

API 키 없이 실행: python templates/langchain-langgraph-starter/plain_loop_starter.py
실제 모델 연결은 model_adapter.py, 사람 승인(HITL)은 graph_hitl_starter.py를 참고한다.
"""
import json
import re


class BudgetError(RuntimeError):
    """호출 수·문자 예산을 넘었을 때 발생한다."""


class Budget:
    """호출 수와 문자 예산을 관리한다. 예산은 바이트가 아니라 문자 기준이다."""

    def __init__(self, max_calls: int = 3, max_chars: int = 20000):
        self.max_calls = max_calls
        self.max_chars = max_chars
        self.calls = 0
        self.used = 0

    def reserve(self, prompt: str, output_chars: int = 2000) -> None:
        """호출 전에 예산을 확보한다. 초과하면 BudgetError다."""
        need = len(prompt) + output_chars
        if self.calls >= self.max_calls or self.used + need > self.max_chars:
            raise BudgetError("budget exhausted")
        self.calls += 1
        self.used += need


def extract_json(text: str) -> dict:
    """앞뒤 설명이 있어도 첫 JSON 객체를 꺼낸다. 실패하면 빈 사전을 돌려준다."""
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


class FakeModel:
    """API 키 없이 흐름을 보여 주는 가짜 모델. 첫 호출은 일부러 깨진 JSON을 준다."""

    def __init__(self):
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        self.calls += 1
        if self.calls == 1:
            return "설명만 있고 JSON은 잘렸다 {"
        return json.dumps({"answer": "ok", "evidence": ["e1"]}, ensure_ascii=False)


def call_json(model, prompt: str, budget: Budget) -> dict:
    """모델을 호출해 JSON을 파싱한다. 파싱 실패는 빈 사전으로 돌려준다."""
    budget.reserve(prompt)
    return extract_json(model(prompt))


def validate(candidate: dict) -> list[str]:
    """결과 계약을 검사한다. 오류가 없으면 빈 목록이다."""
    errors = []
    if not candidate.get("answer"):
        errors.append("answer 누락")
    if not candidate.get("evidence"):
        errors.append("evidence 누락")
    return errors


def run_loop(model, max_attempts: int = 3) -> dict:
    """호출→검사→재시도를 예산 안에서 반복한다. 통과하면 결과를 돌려준다."""
    budget = Budget(max_calls=max_attempts)
    errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        prompt = f"attempt {attempt}: JSON으로 answer와 evidence를 반환하라. 이전 오류: {errors}"
        candidate = call_json(model, prompt, budget)
        errors = validate(candidate)
        print(f"attempt {attempt}: errors={errors}")
        if not errors:
            return candidate
    return {"status": "failed", "errors": errors}


if __name__ == "__main__":
    print("결과:", run_loop(FakeModel()))
