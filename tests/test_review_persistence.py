"""LangGraph interrupt/재개와 체크포인터 설정의 단위 테스트. 실제 DB·모델은 호출하지 않는다."""
import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from psycopg.conninfo import conninfo_to_dict

from newscontext.checkpointing import (
    checkpoint_dsn, checkpoint_schema, open_checkpointer,
)
from newscontext.review_runtime import build_decision, verify_resume, write_review_result
from newscontext.com.evidence import article_excerpts
from newscontext.ontology.pilot import run_loop
from newscontext.report_contracts import Row, SLOTS, Source, Table
from newscontext.report_orchestration import run_report
from newscontext.report_search import retrieve_candidates, segment_sources

ARTICLES = {"009/demo": {"content": "[합성] 다음달 시행할 예정이다.", "title": "합성 기사",
                         "base_date": "20250707", "article_url": "https://example.org/demo"}}
SOURCES = (
    Source(source_id="before", url="https://example.org/before", list_date="20250801",
           content="장관은 다음달 발효될 예정이라고 말했다.\n장관은 협상을 긍정 평가했다.\n"),
    Source(source_id="after", url="https://example.org/after", list_date="20250807",
           content="7일 상호관세가 정식 시행됐다.\n이날 환율 종가는 1381.2원이다.\n"),
)


def _excerpt_id(needle: str) -> str:
    """합성 원문에서 needle을 포함한 excerpt_id를 찾는다. 입력: needle 문구. 출력: excerpt_id."""
    for item in article_excerpts("009/demo", ARTICLES["009/demo"]["content"]):
        if needle in item["text"]:
            return item["excerpt_id"]
    raise AssertionError(needle)


def _proposal() -> dict:
    """검사를 통과하는 합성 온톨로지 후보를 만든다. 입력: 없음. 출력: 제안 사전."""
    return {"rationale": "합성 시험", "types": [{"name": "Policy", "meaning": "정책 후보",
            "extract_when": "base", "examples": [{"excerpt_id": _excerpt_id("시행할 예정이다")}]}],
            "relations": [], "supported_questions": ["시행이 예정됐는가?"], "limitations": ["의미 검토 전"]}


def _empty_table() -> Table:
    """자료 부족 상태의 고정 8행 근거표를 만든다. 입력: 없음. 출력: Table."""
    return Table(rows=tuple(Row(row_id=key, status="insufficient", evidence_id=None,
                               policy_scope="unspecified", reason="합성 원문에 자료 부족") for key in SLOTS))


def _covered_table() -> Table:
    """커버리지 기준을 충족하는 합성 근거표를 만든다. 입력: 없음. 출력: 8행 Table."""
    segments = segment_sources(SOURCES)
    candidates = retrieve_candidates(segments)

    def pick(slot: str, needle: str) -> str:
        """해당 문구를 포함한 후보 구간 ID를 고른다. 입력: slot 항목, needle 문구. 출력: evidence_id."""
        return next(key for key in candidates[slot] if needle in segments[key].text)

    rows = {row.row_id: row for row in _empty_table().rows}
    rows["scheduled"] = Row(row_id="scheduled", status="partial", evidence_id=pick("scheduled", "예정"),
                            policy_scope="reciprocal", reason="시행 예정 보도")
    rows["observed"] = Row(row_id="observed", status="supported", evidence_id=pick("observed", "시행"),
                           time_quote="7일", policy_scope="reciprocal", reason="시행 보도")
    rows["assessment_a"] = Row(row_id="assessment_a", status="supported",
                               evidence_id=pick("assessment_a", "평가"),
                               actor_quote="장관", policy_scope="unspecified", reason="긍정 평가 보도")
    rows["market"] = Row(row_id="market", status="partial", evidence_id=pick("market", "환율"),
                         time_quote="이날", policy_scope="unspecified", reason="시장 수치")
    return Table(rows=tuple(rows[key] for key in SLOTS))


def _forbidden_generate(*args):
    """재개 중 모델 호출을 금지한다. 입력: 모델 요청 인자. 출력: 없음(AssertionError)."""
    raise AssertionError("model must not be called on review resume")


def test_ontology_interrupt_then_resume_approves():
    """입력: InMemorySaver와 합성 후보. 출력: 없음. interrupt 후 재개 승인을 검증한다."""
    saver = InMemorySaver()
    first = run_loop(lambda p, e: _proposal(), ARTICLES, checkpointer=saver,
                     thread_id="ontology-review", review=True)
    assert first["status"] == "awaiting_human_review"
    assert first["review_request"]["kind"] == "ontology"
    assert "__interrupt__" not in first

    final = run_loop(_forbidden_generate, ARTICLES, checkpointer=saver,
                     thread_id="ontology-review", resume={
                         "decision": "approved", "reviewer": "tester", "note": "근거 확인"})
    assert final["status"] == "approved"
    assert final["review"]["reviewer"] == "tester"
    assert final["review"]["note"] == "근거 확인"


def test_report_interrupt_then_resume_rejects():
    """입력: InMemorySaver와 자료 부족 표. 출력: 없음. interrupt 후 재개 거절을 검증한다."""
    saver = InMemorySaver()
    first = run_report(lambda request: _covered_table().model_dump(), SOURCES, checkpointer=saver,
                       thread_id="report-review", review=True)
    assert first["state"]["status"] == "awaiting_human_review"
    assert first["state"]["review_request"]["kind"] == "report"

    final = run_report(_forbidden_generate, SOURCES, checkpointer=saver,
                       thread_id="report-review", resume={
                           "decision": "rejected", "reviewer": "tester", "note": "근거 부족"})
    assert final["state"]["status"] == "rejected"
    assert final["state"]["review"]["reviewer"] == "tester"


def test_blocked_report_does_not_interrupt():
    """입력: 빈 모델 응답. 출력: 없음. 차단 결과에는 interrupt가 없음을 검증한다."""
    saver = InMemorySaver()
    result = run_report(lambda request: {}, SOURCES, checkpointer=saver,
                        thread_id="report-blocked", review=True)
    assert result["state"]["status"] == "blocked"
    assert "review_request" not in result["state"]


def test_checkpoint_dsn_round_trip_and_schema_validation():
    """입력: PG* 설정. 출력: 없음. 연결 문자열 이스케이프와 스키마 검증을 확인한다."""
    values = {"PGHOST": "db.example", "PGPORT": "6543", "PGUSER": "user",
              "PGPASSWORD": "p a'ss", "PGDATABASE": "newscontext"}
    parsed = conninfo_to_dict(checkpoint_dsn(values))
    assert parsed == {"host": "db.example", "port": "6543", "user": "user",
                      "password": "p a'ss", "dbname": "newscontext"}
    assert checkpoint_schema({}) == "langgraph"
    assert checkpoint_schema({"CHECKPOINT_DATABASE_SCHEMA": "checkpoints"}) == "checkpoints"
    with pytest.raises(ValueError):
        checkpoint_schema({"CHECKPOINT_DATABASE_SCHEMA": "bad;drop schema"})
    with pytest.raises(ValueError):
        checkpoint_schema({"CHECKPOINT_DATABASE_SCHEMA": "LangGraph"})


def test_open_checkpointer_memory_and_unknown_mode():
    """입력: memory와 알 수 없는 모드. 출력: 없음. 메모리 체크포인터와 모드 거부를 확인한다."""
    with open_checkpointer("memory", {}) as saver:
        assert isinstance(saver, InMemorySaver)
    with pytest.raises(ValueError):
        with open_checkpointer("sqlite", {}):
            pass


def test_verify_resume_and_write_result(tmp_path):
    """입력: 임시 실행 기록. 출력: 없음. 재개 검증과 결정 기록을 확인한다."""
    record = {"checkpoint": "postgres", "thread_id": "thread-1",
              "status": "awaiting_human_review", "input_manifest_sha256": "input-hash",
              "code_hashes": {"run_ontology.py": "code-hash"}}
    (tmp_path / "run.json").write_text(json.dumps(record), encoding="utf-8")
    assert verify_resume(record, input_hashes={"input_manifest_sha256": "input-hash"},
                         code_hashes={"run_ontology.py": "code-hash"}) == "thread-1"
    with pytest.raises(ValueError, match="input mismatch"):
        verify_resume(record, input_hashes={"input_manifest_sha256": "other"},
                      code_hashes={"run_ontology.py": "code-hash"})
    with pytest.raises(ValueError, match="code mismatch"):
        verify_resume(record, input_hashes={"input_manifest_sha256": "input-hash"},
                      code_hashes={"run_ontology.py": "other"})
    with pytest.raises(ValueError, match="postgres"):
        verify_resume({**record, "checkpoint": "memory"},
                      input_hashes={"input_manifest_sha256": "input-hash"},
                      code_hashes={"run_ontology.py": "code-hash"})

    decision = build_decision("approved", "tester", "원문 대조 완료")
    payload = write_review_result(tmp_path, thread_id="thread-1",
                                  state={"status": "approved", "review": decision.model_dump()},
                                  decision=decision)
    updated = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert payload["decision"]["reviewer"] == "tester"
    assert updated["status"] == "approved"
    assert updated["human_approval"] == "approved"
    assert (tmp_path / "review-decision.json").exists()
