"""외부 호출 없이 최소 데이터 계약의 JSON Schema를 출력하는 CLI."""
import argparse
import json

from .contracts import ArticleVersion, Claim


def main() -> None:
    """기본 데이터 계약의 JSON Schema를 출력한다.

    입력: 명령행 command=schemas. 출력: 반환값 없이 ArticleVersion/Claim 스키마를 표준 출력에 표시.
    수집·LLM·DB 호출은 하지 않는다."""
    parser = argparse.ArgumentParser(description="Offline schemas; no crawl or LLM calls")
    parser.add_argument("command", choices=["schemas"])
    parser.parse_args()
    print(json.dumps({"ArticleVersion": ArticleVersion.model_json_schema(),
                      "Claim": Claim.model_json_schema()}, ensure_ascii=False, indent=2))
