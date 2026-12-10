"""실제 holdout 기사 선별·비공개 번들·매니페스트 생성.

DB는 읽기 전용으로만 접근하고, 원문은 Git 제외 `data/holdout/`에만 쓴다.
Git에는 기사 식별자·해시·선별 파라미터만 남긴다.
"""
import argparse
import json
import random
from datetime import UTC, datetime
from pathlib import Path

from newscontext.com.contracts import sha256

DEFAULT_KEYWORDS = ("관세", "상호관세", "무역", "통상", "한미", "수출", "수입", "협상")


def article_key(row: dict) -> str:
    """기사 행의 안정 키를 만든다.

    입력: oid·article_id가 있는 사전. 출력: `oid/article_id` 문자열.
    """
    return f"{row['oid']}/{row['article_id']}"


def select_articles(rows, *, exclude_keys, start, end, keywords=DEFAULT_KEYWORDS,
                    limit=60, seed=20261210, min_chars=400) -> list[dict]:
    """파일럿과 겹치지 않는 실제 기사를 결정론적으로 선별한다.

    입력: rows (oid·article_id·base_date·title·content 사전 목록), exclude_keys 제외 키 집합,
        start/end YYYYMMDD 창, keywords 부분 문자열, limit 최대 건수, seed 섞기 시드,
        min_chars 최소 본문 길이.
    출력: content_sha256을 붙인 기사 목록. oid별로 섞은 뒤 라운드로빈해 편향을 줄인다.
    창·키워드·최소 길이를 벗어나거나 키·본문 해시가 중복이면 제외한다.
    """
    buckets: dict[str, list[dict]] = {}
    seen_keys: set[str] = set()
    seen_hashes: set[str] = set()
    for row in rows:
        key = article_key(row)
        if key in exclude_keys or key in seen_keys:
            continue
        base_date = str(row.get("base_date") or "")
        if not (start <= base_date <= end):
            continue
        content = row.get("content") or ""
        if len(content.strip()) < min_chars:
            continue
        probe = f"{row.get('title') or ''}\n{content}"
        if keywords and not any(word in probe for word in keywords):
            continue
        digest = sha256(content.encode())
        if digest in seen_hashes:
            continue
        seen_keys.add(key)
        seen_hashes.add(digest)
        buckets.setdefault(row["oid"], []).append({
            "oid": row["oid"], "article_id": row["article_id"], "base_date": base_date,
            "title": row.get("title") or "", "content": content,
            "article_url": row.get("article_url") or "", "content_sha256": digest,
        })
    for bucket in buckets.values():
        random.Random(seed).shuffle(bucket)
    oids = sorted(buckets)
    selected: list[dict] = []
    index = 0
    while len(selected) < limit and any(buckets[oid] for oid in oids):
        oid = oids[index % len(oids)]
        if buckets[oid]:
            selected.append(buckets[oid].pop())
        index += 1
    return selected[:limit]


def group_articles(selected: list[dict], group_size: int) -> list[list[dict]]:
    """선별 기사를 온톨로지 파일럿 단위로 나눈다.

    입력: selected 선별 기사 목록, group_size 그룹 크기(1 이상 30 이하).
    출력: 순서를 보존한 그룹 목록. group_size가 1 미만이거나 30을 넘으면 ValueError.
    """
    if not 1 <= group_size <= 30:
        raise ValueError("group_size must be between 1 and 30")
    return [selected[index:index + group_size] for index in range(0, len(selected), group_size)]


def selection_digest(selected: list[dict]) -> str:
    """선별 기사 해시 집합의 대표 해시를 계산한다.

    입력: content_sha256이 붙은 선별 기사 목록. 출력: 정렬한 해시 연결의 SHA-256.
    """
    joined = "\n".join(sorted(item["content_sha256"] for item in selected))
    return sha256(joined.encode())


def load_exclusions(paths) -> set[str]:
    """파일럿 매니페스트에서 제외할 기사 키를 모은다.

    입력: manifest.json 경로 목록. 출력: `oid/article_id` 키 집합.
    없는 경로는 건너뛰며, articles 항목에 oid·article_id가 없으면 무시한다.
    """
    keys: set[str] = set()
    for path in paths:
        file = Path(path)
        if not file.exists():
            continue
        manifest = json.loads(file.read_text(encoding="utf-8"))
        for item in manifest.get("articles", []):
            if "oid" in item and "article_id" in item:
                keys.add(article_key(item))
    return keys


def fetch_articles(conn, *, start: str, end: str, oids, keywords) -> list[dict]:
    """PostgreSQL에서 창·oid·키워드에 맞는 기사를 읽기 전용으로 조회한다.

    입력: conn psycopg 연결, start/end YYYYMMDD, oids 목록, keywords 부분 문자열.
    출력: oid·article_id·base_date·title·content·article_url 사전 목록.
    연결을 read-only로 표시하며 INSERT·UPDATE 등 쓰기는 하지 않는다.
    """
    conn.read_only = True
    patterns = [f"%{word}%" for word in keywords]
    return conn.execute(
        "SELECT oid, article_id, base_date, title, content, article_url FROM articles "
        "WHERE oid = ANY(%s) AND base_date >= %s AND base_date <= %s "
        "AND char_length(btrim(content)) > 0 "
        "AND (title ILIKE ANY(%s) OR content ILIKE ANY(%s))",
        (list(oids), start, end, patterns, patterns),
    ).fetchall()


def write_bundle(out_dir: Path, selected: list[dict], *, window, oids, keywords, seed) -> dict:
    """선별 기사 비공개 번들과 해시 매니페스트를 쓴다.

    입력: out_dir 출력 폴더, selected 선별 기사, window/oids/keywords/seed 선별 파라미터.
    출력: {"bundle_sha256", "articles_file", "manifest_file", "count"}.
    `articles.private.json`은 `load_inputs`와 호환되도록 oid·article_id·content를 담는다.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [{key: item[key] for key in
             ("oid", "article_id", "base_date", "title", "content", "article_url")}
            for item in selected]
    articles_file = out_dir / "articles.private.json"
    articles_file.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    bundle_sha = sha256(articles_file.read_bytes())
    manifest = {
        "status": "holdout-selection",
        "created_at": datetime.now(UTC).isoformat(),
        "window": {"from": window[0], "to": window[1]},
        "oids": list(oids),
        "keywords": list(keywords),
        "seed": seed,
        "article_count": len(rows),
        "content_sha256_set_sha256": selection_digest(selected),
        "private_articles_file_sha256": bundle_sha,
        "articles": [{"oid": item["oid"], "article_id": item["article_id"],
                      "content_sha256": item["content_sha256"]} for item in selected],
    }
    manifest_file = out_dir / "manifest.json"
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"bundle_sha256": bundle_sha, "articles_file": str(articles_file),
            "manifest_file": str(manifest_file), "count": len(rows)}


def write_worksheet(path: Path, selected: list[dict]) -> None:
    """선별 기사 라벨링 준비 워크시트를 비공개로 쓴다.

    입력: path 출력 경로, selected 선별 기사. 출력: 없음.
    원문 문장 대신 식별자·날짜·제목·해시만 적어 Git에 두지 않는다.
    """
    lines = ["# Holdout 선별 워크시트 (비공개)", "",
             "라벨은 후보 생성 후 독립 adjudicator가 판정한다. 여기서는 대상을 고정한다.", ""]
    for index, item in enumerate(selected, start=1):
        lines += [f"## {index}. {article_key(item)}",
                  f"- base_date: {item['base_date']}",
                  f"- title: {item['title']}",
                  f"- content_sha256: {item['content_sha256']}",
                  "- expected: (pending)", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def update_config(path: Path, *, version: str, selection: dict, selected: list[dict]) -> None:
    """Git 매니페스트에 선별 결과를 기록한다.

    입력: path 기존 매니페스트, version 데이터셋 버전, selection 요약, selected 선별 기사.
    출력: 없음. 기존 registration/reconstruction/schema는 보존하고 status·selected를 갱신한다.
    기사 원문·제목은 쓰지 않고 식별자·해시만 남긴다.
    """
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    config["version"] = version
    config["status"] = "selection"
    config["selection"] = selection
    config["selected"] = [{"oid": item["oid"], "article_id": item["article_id"],
                           "base_date": item["base_date"],
                           "content_sha256": item["content_sha256"]} for item in selected]
    config.setdefault("cases", [])
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    """실제 기사 holdout 선별을 실행한다.

    입력: --version, --from, --to, --oids, --keywords, --limit, --group-size, --seed,
        --exclude(반복), --out, --config.
    출력: 반환값 없이 비공개 번들·매니페스트·워크시트와 Git 매니페스트를 쓰고 요약을 출력한다.
    DB는 읽기 전용이며 모델 호출·수집은 하지 않는다.
    """
    parser = argparse.ArgumentParser(description="실제 기사 holdout 선별 (DB read-only)")
    parser.add_argument("--version", required=True)
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--to", dest="end", required=True)
    parser.add_argument("--oids", default="009,011,015")
    parser.add_argument("--keywords", default=",".join(DEFAULT_KEYWORDS))
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--group-size", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--out", type=Path, default=Path("data/holdout"))
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()

    oids = [value.strip() for value in args.oids.split(",") if value.strip()]
    keywords = tuple(value.strip() for value in args.keywords.split(",") if value.strip())
    exclusions = load_exclusions(args.exclude)

    from src.db.postgres import connect

    with connect() as conn:
        rows = fetch_articles(conn, start=args.start, end=args.end, oids=oids, keywords=keywords)
    selected = select_articles(rows, exclude_keys=exclusions, start=args.start, end=args.end,
                               keywords=keywords, limit=args.limit, seed=args.seed)
    if not selected:
        raise SystemExit("no articles selected")
    groups = group_articles(selected, args.group_size)
    out_dir = args.out / args.version
    bundle = write_bundle(out_dir, selected, window=(args.start, args.end),
                          oids=oids, keywords=keywords, seed=args.seed)
    write_worksheet(out_dir / "worksheet.md", selected)
    selection = {
        "source": "postgres:newscontext.articles", "access": "read-only",
        "window": {"from": args.start, "to": args.end}, "oids": oids, "keywords": list(keywords),
        "seed": args.seed, "selected": len(selected), "pool": len(rows),
        "excluded_keys": len(exclusions), "bundle_sha256": bundle["bundle_sha256"],
        "grouping": {"group_size": args.group_size, "groups": len(groups)},
    }
    if args.config:
        update_config(args.config, version=f"holdout-{args.version}",
                      selection=selection, selected=selected)
    print("pool", len(rows), "selected", len(selected), "groups", len(groups), flush=True)
    print("bundle_sha256", bundle["bundle_sha256"], flush=True)
    print("out", out_dir.resolve(), flush=True)


if __name__ == "__main__":
    main()
