import argparse
import json

from .contracts import ArticleVersion, Claim


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline schemas; no crawl or LLM calls")
    parser.add_argument("command", choices=["schemas"])
    parser.parse_args()
    print(json.dumps({"ArticleVersion": ArticleVersion.model_json_schema(),
                      "Claim": Claim.model_json_schema()}, ensure_ascii=False, indent=2))
