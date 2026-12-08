import json

import pytest
from langchain_core.messages import AIMessage

from newscontext.llm_runtime import BoundedJsonCaller


def test_reservation_precedes_io_and_second_call_is_blocked(tmp_path):
    """입력: 임시 폴더·합성 모델. 출력: 없음. 예약 선행과 호출 상한을 확인한다."""
    class Model:
        """호출 검사 대역. 입력: 메시지. 출력: 합성 JSON 응답."""
        def invoke(self, messages):
            """예약 파일을 확인한다. 입력: messages. 출력: 합성 AIMessage."""
            assert json.loads((tmp_path/"calls.json").read_text())[0]["status"] == "reserved"
            return AIMessage(content='{"ok":true}')
    caller = BoundedJsonCaller(Model(), tmp_path, {"one": "합성"}, max_calls=1)
    assert caller("one", {}) == {"ok": True}
    with pytest.raises(ValueError):
        caller("one", {})


@pytest.mark.parametrize("text", ["not-json", "[]"])
def test_invalid_json_is_recorded_without_retry(tmp_path, text):
    """입력: 비 JSON/비 객체 응답. 출력: 없음. 원본 보존·빈 결과·단일 호출을 확인한다."""
    class Model:
        """파싱 실패 대역. 입력: 메시지. 출력: 지정한 텍스트 응답."""
        def invoke(self, messages):
            """고정 응답을 반환한다. 입력: messages. 출력: AIMessage."""
            return AIMessage(content=text)
    caller = BoundedJsonCaller(Model(), tmp_path, {"one": "합성"})
    assert caller("one", {}) == {}
    assert len(caller.journal) == 1 and caller.journal[0]["parse_error"]


def test_token_and_time_limits_do_not_call_model(tmp_path):
    """입력: 부족한 토큰 예산·만료 시계. 출력: 없음. 외부 호출 전에 차단하는지 확인한다."""
    class Never:
        """호출되면 실패하는 대역. 입력: 메시지. 출력: 테스트 실패 예외."""
        def invoke(self, messages):
            """호출을 금지한다. 입력: messages. 출력: AssertionError."""
            raise AssertionError("unexpected call")
    caller = BoundedJsonCaller(Never(), tmp_path, {"one": "합성"}, token_budget=1)
    with pytest.raises(ValueError):
        caller("one", {})
    clock = iter([0, 121])
    caller = BoundedJsonCaller(Never(), tmp_path, {"one": "합성"}, clock=lambda: next(clock))
    with pytest.raises(ValueError):
        caller("one", {})


def test_error_body_is_never_written(tmp_path):
    """입력: 민감한 문구의 예외. 출력: 없음. 예외 종류만 기록하는지 확인한다."""
    class Broken:
        """실패 대역. 입력: 메시지. 출력: RuntimeError."""
        def invoke(self, messages):
            """예외를 발생시킨다. 입력: messages. 출력: RuntimeError."""
            raise RuntimeError("synthetic-secret")
    caller = BoundedJsonCaller(Broken(), tmp_path, {"one": "합성"})
    with pytest.raises(RuntimeError):
        caller("one", {})
    assert "synthetic-secret" not in (tmp_path/"calls.json").read_text()
