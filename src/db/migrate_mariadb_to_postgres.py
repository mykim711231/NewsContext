# ==========================================
# MariaDB(articles) → PostgreSQL(newscontext.articles) 일회성 데이터 이관
# ==========================================
# 원본은 읽기만 하고, 대상에는 ON CONFLICT DO NOTHING 으로 넣으므로 여러 번 실행해도 안전하다.
# 원본 접속: MARIADB_HOST/PORT/USER/PASSWORD/DATABASE (기본 127.0.0.1/3306/root/root/economic_news)
# 대상 접속: PG* 환경 변수 (src/db/postgres.py 참고). 이관 전에 create_tables 를 먼저 실행해야 한다.
# loaded_at 은 MariaDB 의 시간대 없는 DATETIME 이므로 --source-tz (기본 Asia/Seoul)로 해석해 TIMESTAMPTZ 로 넣는다.
import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pymysql
from pymysql.cursors import SSCursor

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.db import postgres  # noqa: E402

COLUMNS = ("oid", "base_date", "page", "article_id", "article_url", "title", "content", "loaded_at")
BATCH = 200


def migrate(source_tz: str, dry_run: bool) -> None:
    tz = ZoneInfo(source_tz)
    src = pymysql.connect(
        host=os.getenv("MARIADB_HOST", "127.0.0.1"), port=int(os.getenv("MARIADB_PORT", "3306")),
        user=os.getenv("MARIADB_USER", "root"), password=os.getenv("MARIADB_PASSWORD", "root"),
        database=os.getenv("MARIADB_DATABASE", "economic_news"), charset="utf8mb4", connect_timeout=10,
    )
    try:
        with src.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM articles")
            source_count = cur.fetchone()[0]
        print(f"원본 MariaDB articles: {source_count}건")
        if dry_run:
            print("--dry-run: 대상 DB에 쓰지 않고 종료합니다.")
            return

        sql = (
            f"INSERT INTO articles ({', '.join(COLUMNS)}) VALUES ({', '.join(['%s'] * len(COLUMNS))}) "
            "ON CONFLICT DO NOTHING"
        )
        inserted = 0
        with postgres.connect() as dst, src.cursor(SSCursor) as cur:
            cur.execute(f"SELECT {', '.join(COLUMNS)} FROM articles ORDER BY oid, article_id")
            while rows := cur.fetchmany(BATCH):
                params = []
                for row in rows:
                    row = list(row)
                    loaded_at: datetime = row[-1]
                    row[-1] = loaded_at.replace(tzinfo=tz) if loaded_at.tzinfo is None else loaded_at
                    params.append(tuple(row))
                with dst.cursor() as dcur:
                    dcur.executemany(sql, params)
                    inserted += dcur.rowcount if dcur.rowcount > 0 else 0
                dst.commit()
            target_count = dst.execute("SELECT count(*) AS n FROM articles").fetchone()["n"]
        print(f"이번 실행으로 삽입(추정): {inserted}건 / 대상 PostgreSQL articles 총 {target_count}건")
        if target_count != source_count:
            raise SystemExit(f"건수 불일치: 원본 {source_count} ≠ 대상 {target_count}. 원인 확인 전까지 원본을 지우지 마세요.")
        print("✅ 건수 일치. 원본 MariaDB 데이터는 삭제하지 않았습니다.")
    finally:
        src.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MariaDB articles 를 PostgreSQL 로 이관합니다(원본 유지).")
    parser.add_argument("--source-tz", default="Asia/Seoul", help="MariaDB DATETIME 의 시간대 (기본 Asia/Seoul)")
    parser.add_argument("--dry-run", action="store_true", help="원본 건수만 확인합니다.")
    return parser.parse_args()


if __name__ == "__main__":
    a = parse_args()
    migrate(a.source_tz, a.dry_run)
