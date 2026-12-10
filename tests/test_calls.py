"""호출 공통 헬퍼(예산·해시·파싱·저널)의 단위 테스트. 네트워크를 쓰지 않는다."""
from newscontext.com.calls import (
    CallJournal, parse_json_text, prompt_hash, reservation_chars,
)


def test_parse_json_text_handles_fences_and_prose():
    """입력: 코드펜스·앞뒤 설명·비사전. 출력: 없음. 첫 JSON 객체 추출을 검증한다."""
    assert parse_json_text('```json\n{"a":1}\n```') == {"a": 1}
    assert parse_json_text('설명 {"a":2} 끝') == {"a": 2}
    assert parse_json_text('[]') == {}
    assert parse_json_text('no json') == {}


def test_reservation_chars_uses_characters():
    """입력: 짧은 한글 프롬프트. 출력: 없음. 바이트가 아니라 문자 기준임을 검증한다."""
    assert reservation_chars("가나", "다라", 10) == len("가나다라") + 10 + 2048
    assert reservation_chars("가나", "다라", 10, extra=0) == len("가나다라") + 10


def test_prompt_hash_is_stable():
    """입력: 같은 system·body. 출력: 없음. 해시가 안정적이고 64자리임을 검증한다."""
    assert prompt_hash("a", "b") == prompt_hash("a", "b")
    assert len(prompt_hash("a", "b")) == 64


def test_call_journal_saves_json(tmp_path):
    """입력: 임시 경로. 출력: 없음. 저널이 JSON 파일로 저장되는지 검증한다."""
    journal = CallJournal(tmp_path / "calls.json")
    journal.append({"call": 1, "status": "reserved"})
    journal.save()
    assert (tmp_path / "calls.json").read_text(encoding="utf-8").strip().startswith("[")
