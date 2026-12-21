"""독립 채점자 패킷·메시지·비용 가드의 오프라인 단위 테스트. 네트워크를 쓰지 않는다."""
from langchain_core.messages import HumanMessage, SystemMessage

from newscontext.verification.labeling import (
    build_messages, estimate_tokens, label_cost, parse_label, precheck_cost,
)


def test_estimate_tokens_scales():
    """입력: 긴 문자열. 출력: 없음. 토큰 추정이 길이에 비례하는지 확인한다."""
    assert estimate_tokens("가나다라") == 2
    assert estimate_tokens("") == 1


def test_build_messages_contains_schema_and_no_verifier_fields():
    """입력: blind 패킷. 출력: 없음. 스키마 포함·검증자 필드 제외를 확인한다."""
    packet = {"case_id": "c1", "types": [{"name": "T", "meaning": "뜻"}],
              "relations": [], "excerpts": [{"excerpt_id": "a" * 12, "source": "009/1", "text": "원문"}]}
    messages = build_messages(packet)
    assert isinstance(messages[0], SystemMessage) and isinstance(messages[1], HumanMessage)
    text = messages[1].content
    assert "known_bad" in text and "known_good" in text
    assert "final_decision" not in text and "verification" not in text
    assert "c1" in text


def test_label_cost_uses_usage_tokens():
    """입력: 입력·출력 토큰. 출력: 없음. 단가표 기반 비용 계산을 확인한다."""
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    cost = label_cost(usage, "gpt-oss:20b")
    assert cost["input_tokens"] == 1_000_000
    assert cost["usd"] == 0.37


def test_precheck_cost_flags_over_budget():
    """입력: 큰 output 상한. 출력: 없음. 예상 비용이 커지는지 확인한다."""
    messages = [SystemMessage("s"), HumanMessage("가" * 1000)]
    estimate = precheck_cost(messages, "kimi-k3.1-pro", 100_000)
    assert estimate["est_usd"] > 1.0


def test_parse_label_salvages_unterminated_reason():
    """입력: 닫는 따옴표가 빠진 JSON. 출력: 없음. expected 복구를 확인한다."""
    text = '{"expected":"known_bad","reason":"excerpt 1abedf70a4d6 is an expert interpretation}'
    label = parse_label(text)
    assert label["expected"] == "known_bad"
    assert "1abedf70a4d6" in label["reason"]


def test_parse_label_returns_empty_without_expected():
    """입력: expected 없는 텍스트. 출력: 없음. 빈 사전을 확인한다."""
    assert parse_label("판정할 수 없음") == {}
