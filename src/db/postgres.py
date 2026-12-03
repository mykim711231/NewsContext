# ==========================================
# PostgreSQL 접속 공통 모듈
# ==========================================
# 접속 정보는 표준 PG* 환경 변수(또는 프로젝트 루트 .env)로 지정한다. 비밀번호 기본값은 두지 않는다.
#   PGHOST (127.0.0.1) / PGPORT (5432) / PGUSER (postgres)
#   PGPASSWORD (필수, 서버가 trust 인증이면 생략 가능) / PGDATABASE (newscontext)
# 테이블은 README 정본대로 `newscontext` 스키마에 둔다.
import os
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

try:  # 프로젝트 루트의 .env 가 있으면 읽되, 이미 설정된 환경 변수는 덮어쓰지 않는다.
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
except ImportError:
    pass

SCHEMA = "newscontext"

Error = psycopg.Error


def _params(database: str | None = None) -> dict:
    return {
        "host": os.getenv("PGHOST", "127.0.0.1"),
        "port": int(os.getenv("PGPORT", "5432")),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD") or None,
        "dbname": database or os.getenv("PGDATABASE", "newscontext"),
    }


def connect(database: str | None = None) -> psycopg.Connection:
    """PostgreSQL에 연결한다.

    반환값은 psycopg 연결이며 `with` 블록이 정상 종료되면 commit, 예외가 나면 rollback 후 닫는다.
    행은 dict로 돌려주고, search_path 는 newscontext 스키마로 고정한다.
    """
    return psycopg.connect(
        **_params(database), row_factory=dict_row, connect_timeout=10,
        options=f"-c search_path={SCHEMA}",
    )


def ensure_database() -> None:
    """대상 데이터베이스가 없으면 만든다(기본 `postgres` DB에 접속해 CREATE DATABASE)."""
    target = _params()["dbname"]
    with psycopg.connect(**_params("postgres"), autocommit=True) as server:
        exists = server.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target,)
        ).fetchone()
        if exists is None:
            server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))


def describe() -> str:
    p = _params()
    return f"postgresql://{p['user']}@{p['host']}:{p['port']}/{p['dbname']} (schema={SCHEMA})"
