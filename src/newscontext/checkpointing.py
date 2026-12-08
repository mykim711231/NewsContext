"""LangGraph 체크포인터 선택·생성과 PostgreSQL 연결 수명을 담당한다. 비밀값은 출력하지 않는다."""
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

DEFAULT_SCHEMA = "langgraph"
SCHEMA_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def checkpoint_dsn(values: Mapping[str, str | None]) -> str:
    """PG* 설정값으로 libpq 연결 문자열을 만든다.

    입력: values PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE 매핑.
    출력: make_conninfo가 만든 연결 문자열. 비밀번호는 이스케이프되며 호출부가 출력하지 않는다."""
    params = {
        "host": values.get("PGHOST") or "127.0.0.1",
        "port": values.get("PGPORT") or "5432",
        "user": values.get("PGUSER") or "postgres",
        "dbname": values.get("PGDATABASE") or "newscontext",
    }
    password = values.get("PGPASSWORD")
    if password:
        params["password"] = password
    return make_conninfo(**params)


def checkpoint_schema(values: Mapping[str, str | None]) -> str:
    """체크포인트 스키마 이름을 읽고 식별자 형식을 검사한다.

    입력: values CHECKPOINT_DATABASE_SCHEMA 매핑. 출력: 기본값 langgraph 또는 지정 스키마.
    search_path와 CREATE SCHEMA를 일치시키기 위해 소문자·숫자·밑줄만 허용하며 그 외는 ValueError다."""
    schema = (values.get("CHECKPOINT_DATABASE_SCHEMA") or DEFAULT_SCHEMA).strip()
    if not SCHEMA_PATTERN.fullmatch(schema):
        raise ValueError("invalid checkpoint schema name")
    return schema


@contextmanager
def postgres_checkpointer(values: Mapping[str, str | None], *,
                          create_schema: bool = True, setup: bool = True) -> Iterator[PostgresSaver]:
    """PostgreSQL 영속 체크포인터를 열고 그래프 실행 동안 유지한다.

    입력: values PG*·스키마 설정, create_schema가 참이면 스키마를 먼저 만든다,
        setup이 참이면 PostgresSaver.setup()으로 체크포인트 테이블·마이그레이션을 적용한다.
    출력: autocommit·search_path가 지정된 PostgresSaver. 연결·권한 오류는 전파한다.
    스키마·테이블 생성은 대상 DB에 쓰기를 수행하므로 호출 전에 대상·권한을 확인해야 한다."""
    dsn = checkpoint_dsn(values)
    schema = checkpoint_schema(values)
    if create_schema:
        # setup()이 만드는 테이블이 langgraph 스키마에 들어가도록 먼저 스키마를 보장한다.
        with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
    # search_path를 고정해야 PostgresSaver의 unqualified DDL이 langgraph 스키마에 생성된다.
    effective = make_conninfo(dsn, options=f"-c search_path={schema}")
    # PostgresSaver는 autocommit, prepare_threshold=0, dict_row 연결을 전제로 한다.
    with psycopg.connect(effective, autocommit=True, prepare_threshold=0,
                         row_factory=dict_row, connect_timeout=10) as conn:
        saver = PostgresSaver(conn)
        if setup:
            # setup()은 CREATE TABLE IF NOT EXISTS와 버전별 마이그레이션을 반복 실행해도 안전하다.
            saver.setup()
        yield saver


@contextmanager
def open_checkpointer(kind: str, values: Mapping[str, str | None]) -> Iterator:
    """실행 모드에 맞는 체크포인터를 연다.

    입력: kind memory 또는 postgres, values PostgreSQL 설정.
    출력: InMemorySaver 또는 PostgresSaver. 알 수 없는 kind는 ValueError다."""
    if kind == "memory":
        yield InMemorySaver()
        return
    if kind == "postgres":
        with postgres_checkpointer(values) as saver:
            yield saver
        return
    raise ValueError("unsupported checkpoint mode")


def checkpoint_exists(saver, thread_id: str) -> bool:
    """스레드에 저장된 체크포인트가 있는지 확인한다.

    입력: saver 체크포인터, thread_id 확인할 스레드. 출력: 존재 여부.
    재개 전에 확인해 새 빈 스레드로 잘못 재개하는 일을 막는다."""
    config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    # 재개 전에 확인해 오타 난 thread_id로 빈 스레드를 새로 시작하는 일을 막는다.
    return saver.get_tuple(config) is not None
