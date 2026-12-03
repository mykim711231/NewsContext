# ==========================================
# articles 테이블 생성 (PostgreSQL)
# ==========================================
# 기본 동작은 "없으면 만든다"이며 기존 데이터를 지우지 않는다.
# 테이블을 비우고 다시 만들려면 `--reset --confirm articles` 를 함께 줘야 하고,
# 이미 행이 있으면 건수를 출력한 뒤 `--force-nonempty` 까지 줘야 한다.
import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.db import postgres  # noqa: E402

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS articles (
    oid         VARCHAR(10)  NOT NULL,   -- 언론사 코드 (예: '015')
    base_date   CHAR(8)      NOT NULL,   -- 목록 기준 날짜 (예: '20261020')
    page        INTEGER      NOT NULL,   -- 기사가 위치한 목록 페이지 번호
    article_id  VARCHAR(30)  NOT NULL,   -- 언론사별 기사 번호
    article_url VARCHAR(500) NOT NULL,   -- 기사 원본 URL
    title       TEXT         NOT NULL,
    content     TEXT         NOT NULL,
    loaded_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (oid, article_id),
    UNIQUE (article_url)
)
"""
CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_articles_oid_date_page ON articles (oid, base_date, page)
"""


def create_tables(*, reset: bool = False, confirm: str | None = None, force_nonempty: bool = False) -> None:
    print(f"🗄️ 데이터베이스: {postgres.describe()}")
    postgres.ensure_database()

    with postgres.connect() as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {postgres.SCHEMA}")

        if reset:
            if confirm != "articles":
                raise SystemExit("초기화하려면 --confirm articles 를 함께 지정하세요. 아무것도 삭제하지 않았습니다.")
            exists = conn.execute("SELECT to_regclass('articles') AS t").fetchone()["t"]
            if exists:
                count = conn.execute("SELECT count(*) AS n FROM articles").fetchone()["n"]
                if count and not force_nonempty:
                    raise SystemExit(
                        f"articles 에 {count}건이 있습니다. 정말 삭제하려면 --force-nonempty 를 추가하세요. "
                        "아무것도 삭제하지 않았습니다."
                    )
                print(f"⚠️ articles {count}건을 삭제하고 다시 만듭니다.")
                conn.execute("DROP TABLE articles")

        conn.execute(CREATE_TABLE)
        conn.execute(CREATE_INDEX)

    print("✅ articles 테이블 준비 완료 (기존 데이터는 유지)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="articles 테이블을 PostgreSQL에 만듭니다(기본: 데이터 보존).")
    parser.add_argument("--reset", action="store_true", help="테이블을 삭제하고 다시 만듭니다.")
    parser.add_argument("--confirm", help="--reset 확인용. 'articles' 를 입력하세요.")
    parser.add_argument("--force-nonempty", action="store_true", help="행이 있어도 삭제를 허용합니다.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    create_tables(reset=args.reset, confirm=args.confirm, force_nonempty=args.force_nonempty)
