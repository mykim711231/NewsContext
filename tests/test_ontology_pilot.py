import copy
import json

import pytest
from langchain_core.messages import AIMessage

from newscontext.com.evidence import article_excerpts, load_inputs
from newscontext.com.llm import PROVIDERS, settings_from, make_chat_model
from newscontext.ontology.pilot import render_cards, run_loop
from newscontext.ontology.run import BudgetExceeded, PilotCaller
from newscontext.com.contracts import sha256


ARTICLES = {"009/demo": {"content": "[합성] 다음달 시행할 예정이다.", "title": "합성 기사",
                         "base_date": "20250707", "article_url": "https://example.org/demo"}}


def excerpt_id(needle):
    """합성 원문에서 needle을 포함한 excerpt_id를 찾는다. 입력: needle 문구. 출력: excerpt_id."""
    for item in article_excerpts("009/demo", ARTICLES["009/demo"]["content"]):
        if needle in item["text"]:
            return item["excerpt_id"]
    raise AssertionError(needle)


def proposal():
    return {"rationale": "합성 시험", "types": [{"name": "Policy", "meaning": "정책 후보",
            "extract_when": "base", "examples": [{"excerpt_id": excerpt_id("시행할 예정이다")}]}],
            "relations": [], "supported_questions": ["시행이 예정됐는가?"], "limitations": ["의미 검토 전"]}


@pytest.mark.parametrize("provider", list(PROVIDERS))
def test_provider_construction_without_network(provider):
    model_key, key = PROVIDERS[provider]
    values = {"LLM_PROVIDER": provider, model_key: "synthetic-model"}
    if key:
        values[key] = "synthetic-not-a-real-api-key"
    settings = settings_from(values)
    assert settings.provider == provider
    assert "synthetic-not-a-real-api-key" not in repr(settings)
    assert make_chat_model(settings) is not None


def test_nvidia_provider_uses_nim_base_url():
    """입력: NVIDIA NIM 설정. 출력: 없음. 기본 base URL과 비밀값 비노출을 확인한다."""
    settings = settings_from({"LLM_PROVIDER": "nvidia", "NVIDIA_MODEL": "synthetic-model",
                              "NVIDIA_API_KEY": "synthetic-not-a-real-api-key"})
    assert settings.base_url == "https://integrate.api.nvidia.com/v1"
    assert "synthetic-not-a-real-api-key" not in repr(settings)


def test_selected_provider_only_and_no_implicit_fallback():
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        settings_from({"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "demo", "OPENAI_API_KEY": "other"})
    with pytest.raises(ValueError, match="unsupported"):
        settings_from({"LLM_PROVIDER": "ollama"})


def test_local_ollama_rejects_remote_host_and_cloud_model():
    for extra in [{"OLLAMA_LOCAL_BASE_URL": "https://ollama.com"}, {"OLLAMA_LOCAL_MODEL": "demo-cloud"}]:
        with pytest.raises(ValueError):
            settings_from({"LLM_PROVIDER": "ollama_local", "OLLAMA_LOCAL_MODEL": "demo"} | extra)


def test_valid_first_pass_waits_for_human_and_cards_have_evidence():
    result = run_loop(lambda p, e: proposal(), ARTICLES)
    assert result["attempt"] == 1
    assert result["status"] == "awaiting_verification"
    cards = render_cards(result, ARTICLES)
    assert "https://example.org/demo" in cards
    assert "의미 정확성은 미판정" in cards
    assert "거절" in cards and "보류" in cards


def test_bad_quote_then_repair():
    bad = proposal()
    bad["types"][0]["examples"][0]["excerpt_id"] = "no-such-excerpt"
    candidates = iter([bad, proposal()])
    result = run_loop(lambda p, e: next(candidates), ARTICLES)
    assert result["attempt"] == 2
    assert result["status"] == "awaiting_verification"


def test_repeated_error_stops_without_approval():
    bad = proposal()
    bad["types"][0]["examples"][0]["excerpt_id"] = "missing"
    result = run_loop(lambda p, e: bad, ARTICLES)
    assert result["attempt"] == 2
    assert result["status"] == "stopped_no_improvement"
    assert "원문 검증 실패" in render_cards(result, ARTICLES)
    assert "승인/적재 차단" in render_cards(result, ARTICLES)


def test_explicit_continuation_preserves_attempts():
    bad = proposal()
    bad["types"][0]["examples"][0]["excerpt_id"] = "not present"
    stopped = run_loop(lambda p, e: bad, ARTICLES)
    continued = run_loop(lambda p, e: proposal(), ARTICLES, initial_state=stopped)
    assert continued["attempt"] == 3
    assert len(continued["history"]) == 3
    assert continued["status"] == "awaiting_verification"
    with pytest.raises(ValueError, match="exhausted"):
        run_loop(lambda p, e: proposal(), ARTICLES, initial_state=continued)


def test_five_attempts_only_with_measured_progress():
    def candidate(n):
        p = proposal()
        p["relations"] = [{"name": f"r{i}", "meaning": "합성", "source_type": "missing",
                           "target_type": "Policy", "examples": copy.deepcopy(p["types"][0]["examples"])}
                          for i in range(n)]
        return p
    candidates = iter([candidate(n) for n in [4, 3, 2, 1, 0]])
    result = run_loop(lambda p, e: next(candidates), ARTICLES, 5)
    assert result["attempt"] == 5 and result["status"] == "awaiting_verification"
    candidates = iter([candidate(n) for n in [4, 3, 2]])
    result = run_loop(lambda p, e: next(candidates), ARTICLES)
    assert result["attempt"] == 3 and result["status"] == "stopped_attempt_limit"


def test_corrupt_pilot_source_fails_before_generation(tmp_path):
    raw = json.dumps([{"oid": "009", "article_id": "demo", "content": "changed"}]).encode()
    (tmp_path / "articles.private.json").write_bytes(raw)
    (tmp_path / "manifest.json").write_text(json.dumps({"private_articles_file_sha256": sha256(raw),
        "articles": [{"oid": "009", "article_id": "demo", "content_sha256": "0" * 64}]}))
    with pytest.raises(ValueError, match="content hash"):
        load_inputs(tmp_path)


def test_budget_stops_before_call_and_persists_reservation(tmp_path):
    class FakeModel:
        def invoke(self, messages):
            return AIMessage(content=json.dumps(proposal(), ensure_ascii=False))
    caller = PilotCaller(FakeModel(), ARTICLES, tmp_path, max_calls=1)
    assert caller(None, [])["types"]
    with pytest.raises(BudgetExceeded):
        caller(None, [])
    assert len(json.loads((tmp_path / "calls.json").read_text())) == 1
    tiny = PilotCaller(FakeModel(), ARTICLES, tmp_path, token_budget=1)
    with pytest.raises(BudgetExceeded):
        tiny(None, [])
    assert tiny.calls == 0
