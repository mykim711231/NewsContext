"""원문 excerpt 분할·표본 로딩 공통 헬퍼. LLM·DB 호출은 없다.

- `article_excerpts`: 기사 원문을 220자 조각으로 나눠 excerpt_id를 붙인다(근거 후보).
- `load_inputs`: 파일럿 manifest와 기사 파일을 읽고 해시를 대조한다.
"""
import json
from pathlib import Path

from newscontext.com.contracts import sha256

EXCERPT_LIMIT = 220


def article_excerpts(source_id: str, content: str) -> list[dict]:
    """원문을 고정 길이 구간으로 나누고 선택 가능한 excerpt_id를 부여한다.

    입력: source_id 기사 키, content 정규화 원문. 출력: [{"excerpt_id", "text"}] 목록.
    ID는 source_id·구간 위치·문구로 계산한 안정 해시이며 모델은 문구를 복사하지 않고 ID만 선택한다."""
    result = []
    for index in range(0, len(content), EXCERPT_LIMIT):
        text = content[index:index + EXCERPT_LIMIT]
        if text:
            result.append({"excerpt_id": sha256(f"{source_id}:{index}:{text}".encode())[:12],
                           "text": text})
    return result


def load_inputs(root: Path) -> tuple[dict, dict[str, dict]]:
    """고정 표본 manifest와 기사 파일을 읽고 대조한다.

    입력: root manifest.json/articles.private.json이 있는 폴더.
    출력: (manifest 사전, oid/article_id→기사 사전). 파일/본문 해시·구성원 불일치는 ValueError다."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    raw = (root / "articles.private.json").read_bytes()
    if sha256(raw) != manifest["private_articles_file_sha256"]:
        raise ValueError("input file hash mismatch")
    rows = json.loads(raw)
    articles = {r["oid"] + "/" + r["article_id"]: r for r in rows}
    if len(rows) != len(articles) or len(rows) != len(manifest["articles"]):
        raise ValueError("duplicate or missing input articles")
    expected_ids = set()
    for item in manifest["articles"]:
        key = item["oid"] + "/" + item["article_id"]
        expected_ids.add(key)
        article = articles.get(key)
        if article is None or sha256(article["content"].encode()) != item["content_sha256"]:
            raise ValueError("article content hash mismatch")
    if expected_ids != set(articles):
        raise ValueError("manifest source membership mismatch")
    return manifest, articles
