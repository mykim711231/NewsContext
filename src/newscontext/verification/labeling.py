"""독립 채점자(adjudicator) 호출과 비용 가드.

검증자 역할과 분리된 제3 모델이 blind 패킷을 보고 known_bad/known_good를 제안한다.
원문·응답은 Git 제외 `data/`에만 쓰고, 호출 전 예상 비용이 예산을 넘으면 중단한다.
"""
import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from dotenv import dotenv_values
from langchain_core.messages import HumanMessage, SystemMessage

from newscontext.com.calls import parse_json_text
from newscontext.com.evidence import article_excerpts
from newscontext.com.llm import LLMSettings, make_chat_model, message_text

# 모델별 (입력, 출력) 백만 토큰당 USD. Ollama Cloud 공식 요금표(2026-12-11) 기준.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-oss:20b": (0.07, 0.30),
    "gpt-oss:120b": (0.15, 0.60),
    "glm-5.3-flash": (0.15, 0.50),
    "glm-5.4": (1.40, 4.40),
    "mistral-large-4": (0.70, 2.10),
    "kimi-k3.1-pro": (2.00, 10.00),
    "kimi-k2.6": (0.95, 4.00),
    "nemotron-3-super": (0.015, 0.60),
    "nemotron-3-ultra": (0.10, 3.00),
    "minimax-m3.1-flash": (0.15, 0.60),
    "mimo-v2.6-pro": (0.435, 0.87),
    "mimo-v2.6-flash": (0.14, 0.28),
    "gemma4": (0.14, 0.40),
    "deepseek-v4.1-flash": (0.30, 1.20),
}

SYSTEM = (
    "당신은 온톨로지 후보를 독립적으로 채점하는 adjudicator입니다. 생성자·검증자와 다른 모델이며, "
    "검증자 판정은 주어지지 않습니다. 후보와 원문 구간만 보고 실제 결함 여부를 판정하세요. "
    "근거 없는 통과를 금지하고, 불확실하면 unknown으로 두세요."
)


def estimate_tokens(text: str) -> int:
    """문자열의 토큰 수를 보수적으로 어림한다.

    입력: text 문자열. 출력: 추정 토큰 수(문자 수/2, 최소 1).
    한글은 문자당 토큰이 많을 수 있어 과소평가를 피하려는 근사다.
    """
    return max(1, len(text) // 2)


def build_case_packet(case: dict) -> dict:
    """config 케이스에서 채점용 blind 패킷을 만든다.

    입력: case(case_id·path·pilot_dir). 출력: {case_id, types, relations, excerpts}.
    검증 기록·판정은 넣지 않고, 후보 정의와 인용 구간만 담는다.
    """
    run_dir = Path(case["path"])
    proposal = json.loads((run_dir / "result.json").read_text(encoding="utf-8")).get("proposal") or {}
    rows = json.loads((Path(case["pilot_dir"]) / "articles.private.json").read_text(encoding="utf-8"))
    id2text = {}
    for row in rows:
        key = f"{row['oid']}/{row['article_id']}"
        for excerpt in article_excerpts(key, row["content"]):
            id2text[excerpt["excerpt_id"]] = (key, excerpt["text"])
    types = [{"name": item.get("name"), "meaning": (item.get("meaning") or "")[:400],
              "extract_when": (item.get("extract_when") or "")[:200]}
             for item in proposal.get("types", [])]
    relations = [{"name": item.get("name"), "meaning": (item.get("meaning") or "")[:300],
                  "source_type": item.get("source_type"), "target_type": item.get("target_type")}
                 for item in proposal.get("relations", [])]
    cited = set()
    for item in proposal.get("types", []) + proposal.get("relations", []):
        for example in item.get("examples", []):
            if example.get("excerpt_id"):
                cited.add(example["excerpt_id"])
    excerpts = []
    for excerpt_id in sorted(cited)[:12]:
        key, text = id2text.get(excerpt_id, ("?", ""))
        excerpts.append({"excerpt_id": excerpt_id, "source": key, "text": text[:500]})
    return {"case_id": case["case_id"], "types": types, "relations": relations, "excerpts": excerpts}


def build_messages(packet: dict) -> list:
    """채점 요청 메시지를 만든다.

    입력: build_case_packet 결과. 출력: [SystemMessage, HumanMessage].
    출력 스키마와 판정 기준을 포함하며 검증자 정보는 넣지 않는다.
    """
    rules = (
        "다음 온톨로지 후보를 원문 구간과 대조해 판정하세요.\n"
        "절차:\n"
        "1) 각 타입의 meaning이 인용 구간으로 실제 지지되는지 확인한다.\n"
        "2) 각 관계의 source_type→target_type이 인용 구간의 서술과 맞는지 확인한다.\n"
        "3) 범위 밖, 타입 중복·경계 모호, 발언/시행·예정/발생 혼동을 확인한다.\n"
        "판정:\n"
        "- known_bad: 위반이 하나 이상. reason에 위반한 excerpt_id와 내용을 적는다.\n"
        "- known_good: 확인한 범위에서 위반이 없다.\n"
        "- unknown: 근거가 부족하거나 모호하다.\n"
        "출력은 JSON 하나만: {\"expected\":\"known_bad|known_good|unknown\",\"reason\":\"짧은 사유\"}"
    )
    body = rules + "\n\n" + json.dumps(packet, ensure_ascii=False)
    return [SystemMessage(SYSTEM), HumanMessage(body)]


def _tokens(usage: dict, *keys) -> int:
    """사용량 사전에서 토큰 수를 찾는다.

    입력: usage 사용량 사전, keys 후보 키. 출력: 정수 토큰 수(없으면 0).
    """
    for key in keys:
        value = usage.get(key)
        if isinstance(value, int):
            return value
    return 0


def label_cost(usage: dict, model: str) -> dict:
    """호출 사용량으로 실제 비용을 계산한다.

    입력: usage 사용량 사전, model 모델 ID. 출력: {input_tokens, output_tokens, usd}.
    요금표에 없는 모델은 단가 0으로 두며, 이는 비용 0이 아니라 미확인을 뜻한다.
    """
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    input_tokens = _tokens(usage, "input_tokens", "prompt_tokens", "prompt_eval_count")
    output_tokens = _tokens(usage, "output_tokens", "completion_tokens", "eval_count")
    usd = input_tokens / 1_000_000 * price_in + output_tokens / 1_000_000 * price_out
    return {"input_tokens": input_tokens, "output_tokens": output_tokens, "usd": round(usd, 6)}


def parse_label(text: str) -> dict:
    """채점 응답에서 라벨을 복구한다.

    입력: 모델 응답 텍스트. 출력: {expected, reason} 또는 {}.
    JSON이 깨져도 `expected` 필드를 정규식으로 복구해, 모델의 형식 오류가 라벨을 잃지 않게 한다.
    """
    label = parse_json_text(text)
    if label.get("expected") in {"known_bad", "known_good", "unknown"}:
        return {"expected": label["expected"], "reason": (label.get("reason") or "")[:1000]}
    match = re.search(r'"expected"\s*:\s*"(known_bad|known_good|unknown)"', text)
    if not match:
        return {}
    reason_match = re.search(r'"reason"\s*:\s*"(.*)', text, re.DOTALL)
    reason = reason_match.group(1) if reason_match else ""
    reason = reason.strip().rstrip("}").rstrip('"').strip()
    return {"expected": match.group(1), "reason": reason[:1000]}


def precheck_cost(messages, model: str, output_tokens: int) -> dict:
    """호출 전 예상 비용을 계산한다.

    입력: messages 메시지 목록, model 모델 ID, output_tokens 출력 상한.
    출력: {est_input_tokens, est_usd}. 예산 비교는 호출자가 한다.
    """
    text = "".join(getattr(message, "content", "") for message in messages)
    est_input = estimate_tokens(text)
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    est_usd = est_input / 1_000_000 * price_in + output_tokens / 1_000_000 * price_out
    return {"est_input_tokens": est_input, "est_usd": round(est_usd, 6)}


def make_settings(model: str, values: dict) -> LLMSettings:
    """Ollama Cloud 채점자 설정을 만든다.

    입력: model 모델 ID, values 환경값 매핑. 출력: LLMSettings.
    OLLAMA_API_KEY가 없으면 ValueError다. 비밀값은 반환 객체 repr에서 제외된다.
    """
    key = (values.get("OLLAMA_API_KEY") or "").strip()
    if not key:
        raise ValueError("OLLAMA_API_KEY is required")
    base = (values.get("OLLAMA_CLOUD_BASE_URL") or "https://ollama.com").strip()
    timeout = float(values.get("LLM_TIMEOUT_SECONDS") or 60)
    return LLMSettings("ollama_cloud", model, key, base, timeout)


def main() -> None:
    """blind 패킷 생성 또는 채점자 1회 호출을 실행한다.

    입력: --config/--dump-packet(패킷 생성), 또는 --packet/--case/--model/--budget-usd(채점).
    출력: 반환값 없이 비공개 패킷·결과 JSON을 쓰고 사용량·비용을 출력한다.
    예상 비용이 예산을 넘으면 호출하지 않고 SystemExit로 중단한다.
    """
    parser = argparse.ArgumentParser(description="독립 채점자 호출(비용 가드)")
    parser.add_argument("--config", type=Path, default=Path("configs/holdout-20261210.json"))
    parser.add_argument("--dump-packet", type=Path)
    parser.add_argument("--packet", type=Path)
    parser.add_argument("--case")
    parser.add_argument("--model", default="gpt-oss:20b")
    parser.add_argument("--budget-usd", type=float, default=0.01)
    parser.add_argument("--output-tokens", type=int, default=512)
    parser.add_argument("--json-mode", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--reasoning", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    if args.dump_packet:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        packets = {case["case_id"]: build_case_packet(case) for case in config["cases"]}
        args.dump_packet.parent.mkdir(parents=True, exist_ok=True)
        args.dump_packet.write_text(json.dumps(packets, ensure_ascii=False, indent=2), encoding="utf-8")
        print("packets", len(packets), "out", args.dump_packet.resolve())
        return

    if not (args.packet and args.case):
        parser.error("--packet and --case are required unless --dump-packet is used")
    packets = json.loads(args.packet.read_text(encoding="utf-8"))
    if args.case not in packets:
        raise SystemExit("case not found in packet")
    messages = build_messages(packets[args.case])
    estimate = precheck_cost(messages, args.model, args.output_tokens)
    if estimate["est_usd"] > args.budget_usd:
        raise SystemExit(f"estimated cost {estimate['est_usd']} exceeds budget {args.budget_usd}")

    values = {**dotenv_values(args.env_file, interpolate=False)}
    settings = make_settings(args.model, values)
    model = make_chat_model(settings, max_output_tokens=args.output_tokens,
                            json_mode=args.json_mode, reasoning=args.reasoning)
    message = model.invoke(messages)
    text = message_text(message)
    usage = message.usage_metadata or {}
    raw_meta = message.response_metadata or {}
    metadata = {key: raw_meta[key] for key in
                ("done_reason", "eval_count", "prompt_eval_count", "model") if key in raw_meta}
    label = parse_label(text)
    expected = label.get("expected") if label.get("expected") in {"known_bad", "known_good", "unknown"} else "unknown"
    cost = label_cost(usage, args.model)
    if cost["usd"] > args.budget_usd:
        raise SystemExit(f"actual cost {cost['usd']} exceeds budget {args.budget_usd}")
    result = {"case_id": args.case, "model": args.model, "expected": expected,
              "reason": (label.get("reason") or "")[:1000], "raw_text": text[:4000],
              "usage": usage, "cost": cost, "estimate": estimate, "metadata": metadata,
              "additional_keys": sorted((message.additional_kwargs or {}).keys()),
              "created_at": datetime.now(UTC).isoformat()}
    out = args.out or (Path("data/holdout/labeling") / f"probe-{args.model.replace(':', '-')}-{args.case}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("case", args.case, "model", args.model, "expected", expected, flush=True)
    print("cost", cost, "estimate", estimate, flush=True)
    print("out", out.resolve(), flush=True)


if __name__ == "__main__":
    main()
