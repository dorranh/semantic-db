"""Disposable native PostgreSQL fixture for direct SQL evaluation."""

from __future__ import annotations

import math
import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import LiteralString, cast
from zoneinfo import ZoneInfo

import psycopg
import pyarrow as pa
from psycopg import sql
from sqlglot.errors import SqlglotError

from .dataset import Dataset, Table
from .fixture_sql import freeze_clock, validate_fixture_query
from .types import arrow_type

_IMAGE = "postgres:16-alpine"
# PostgreSQL's built-in scalar type OIDs are stable across server versions.
_RESULT_TYPES = {
    16: pa.bool_(),
    17: pa.binary(),
    20: pa.int64(),
    21: pa.int16(),
    23: pa.int32(),
    25: pa.string(),
    1042: pa.string(),
    1043: pa.string(),
    700: pa.float32(),
    701: pa.float64(),
    1082: pa.date32(),
    1083: pa.time64("us"),
    1114: pa.timestamp("us"),
    1184: pa.timestamp("us", tz="UTC"),
}


def _docker(*args: str, password: str | None = None) -> str:
    env = {**os.environ, "POSTGRES_PASSWORD": password} if password else None
    proc = subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=False, env=env
    )
    if proc.returncode:
        raise RuntimeError(f"Docker {args[0]} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _postgres_type(name: str) -> sql.Composable:
    typ = arrow_type(name)
    for pg_type, arrow in (
        ("smallint", pa.int16()),
        ("integer", pa.int32()),
        ("bigint", pa.int64()),
        ("real", pa.float32()),
        ("double precision", pa.float64()),
        ("text", pa.string()),
        ("boolean", pa.bool_()),
        ("date", pa.date32()),
        ("bytea", pa.binary()),
    ):
        if typ == arrow:
            return sql.SQL(cast("LiteralString", pg_type))
    if pa.types.is_decimal(typ):
        return sql.SQL("numeric({},{})").format(typ.precision, typ.scale)
    if pa.types.is_timestamp(typ):
        return sql.SQL("timestamptz" if typ.tz else "timestamp")
    if pa.types.is_time(typ):
        return sql.SQL("time")
    raise ValueError(f"Unsupported PostgreSQL fixture type {name!r}")


def _load_table(conn: psycopg.Connection, name: str, table: Table) -> None:
    relation = sql.Identifier(name)
    fields = [
        sql.SQL("{} {} {}").format(
            sql.Identifier(col.name),
            _postgres_type(col.type),
            sql.SQL("" if col.nullable else "NOT NULL"),
        )
        for col in table.columns
    ]
    if table.primary_key:
        keys = sql.SQL(", ").join(map(sql.Identifier, table.primary_key))
        fields.append(sql.SQL("PRIMARY KEY ({})").format(keys))
    conn.execute(
        sql.SQL("CREATE TABLE {} ({})").format(relation, sql.SQL(", ").join(fields))
    )
    copy = sql.SQL(
        "COPY {} FROM STDIN WITH (FORMAT CSV, HEADER MATCH, NULL {})"
    ).format(relation, sql.Literal(table.null_marker))
    with (
        conn.cursor() as cursor,
        cursor.copy(copy) as writer,
        table.path.open("rb") as stream,
    ):
        while chunk := stream.read(1 << 20):
            writer.write(chunk)
    if table.row_count is not None:
        count = conn.execute(
            sql.SQL("SELECT count(*) FROM {}").format(relation)
        ).fetchone()
        if count != (table.row_count,):
            raise ValueError(
                f"{table.path.name}: expected {table.row_count} rows, got {count}"
            )


class PostgresEngine:
    """Execute fixture SELECTs as an unprivileged reader, preserving projection order."""

    def __init__(self, conn: psycopg.Connection, dataset: Dataset, version: str):
        self.version = version
        self._conn = conn
        self._relations = {name.lower() for name in (*dataset.tables, *dataset.views)}
        self._clock = datetime.fromisoformat(dataset.clock).astimezone(
            ZoneInfo(dataset.timezone)
        )

    def execute(
        self, sql: str, timeout: float = 30, *, limit: int | None = None
    ) -> pa.Table:
        """Execute one query with a server deadline and bounded result transfer."""
        try:
            validate_fixture_query(sql, self._relations)
            query = freeze_clock(sql, self._clock)
            with self._conn.transaction():
                self._conn.execute("SET TRANSACTION READ ONLY")
                self._conn.execute(
                    "SELECT set_config('statement_timeout', %s, true)",
                    (str(max(1, math.ceil(timeout * 1000))),),
                )
                with self._conn.cursor(name="mystic_query") as cursor:
                    cursor.execute(query.encode("utf-8"))
                    rows = (
                        cursor.fetchall() if limit is None else cursor.fetchmany(limit)
                    )
                    columns = cursor.description
                    if columns is None:
                        raise ValueError("Expected a query result")
                    arrays = [
                        pa.array(
                            [row[i] for row in rows],
                            type=_RESULT_TYPES.get(col.type_code),
                        )
                        for i, col in enumerate(columns)
                    ]
                    return pa.Table.from_arrays(
                        arrays, names=[col.name for col in columns]
                    )
        except psycopg.errors.QueryCanceled as exc:
            raise TimeoutError(f"PostgreSQL query exceeded {timeout:g}s") from exc
        except (
            psycopg.Error,
            SqlglotError,
            pa.ArrowException,
            OverflowError,
            TypeError,
        ) as exc:
            raise ValueError(str(exc)) from exc


@contextmanager
def postgres_fixture(dataset: Dataset) -> Iterator[PostgresEngine]:
    """Start a private PostgreSQL server, load typed CSVs, then discard the server."""
    admin_password = secrets.token_urlsafe(30)
    reader_password = secrets.token_urlsafe(30)
    container = _docker(
        "run",
        "--detach",
        "--rm",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD",
        _IMAGE,
        password=admin_password,
    )
    try:
        port = int(_docker("port", container, "5432/tcp").rsplit(":", 1)[1])
        address = f"host=127.0.0.1 port={port} dbname=postgres connect_timeout=2"
        deadline = time.monotonic() + 90
        while True:
            try:
                admin = psycopg.connect(
                    address, user="postgres", password=admin_password
                )
                break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("PostgreSQL fixture startup timed out") from None
                time.sleep(0.25)
        with admin:
            for name, table in dataset.tables.items():
                _load_table(admin, name, table)
            for name, view in dataset.views.items():
                admin.execute(
                    sql.SQL("CREATE VIEW {} AS {}").format(
                        sql.Identifier(name), sql.SQL(cast("LiteralString", view))
                    )
                )
            admin.execute(
                sql.SQL("CREATE ROLE mystic_reader LOGIN PASSWORD {}").format(
                    sql.Literal(reader_password)
                )
            )
            admin.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            admin.execute("REVOKE TEMP ON DATABASE postgres FROM PUBLIC")
            admin.execute(
                "GRANT SELECT ON ALL TABLES IN SCHEMA public TO mystic_reader"
            )
            admin.execute("ANALYZE")
            version = admin.info.parameter_status("server_version") or str(
                admin.info.server_version
            )
        with psycopg.connect(
            address, user="mystic_reader", password=reader_password, autocommit=True
        ) as reader:
            reader.execute(
                "SELECT set_config('TimeZone', %s, false)", (dataset.timezone,)
            )
            yield PostgresEngine(reader, dataset, version)
    except psycopg.Error as exc:
        raise ValueError(f"PostgreSQL fixture: {exc}") from exc
    finally:
        _docker("rm", "--force", "--volumes", container)
