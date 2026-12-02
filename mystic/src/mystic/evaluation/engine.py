"""Read-only DataFusion fixture execution with a killable per-query deadline."""

from __future__ import annotations

import multiprocessing as mp
from datetime import datetime
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Any, Self
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.csv as pcsv
from datafusion import SessionConfig, SessionContext, SQLOptions
from sqlglot import Tokenizer, exp, parse

from .dataset import Dataset, Table
from .types import arrow_type, decode


def _load_table(table: Table) -> pa.Table:
    schema = pa.schema(
        [
            pa.field(c.name, arrow_type(c.type), nullable=c.nullable)
            for c in table.columns
        ]
    )
    read_types = {
        f.name: pa.string() if pa.types.is_time(f.type) else f.type for f in schema
    }
    data = pcsv.read_csv(
        table.path,
        convert_options=pcsv.ConvertOptions(
            column_types=read_types,
            strings_can_be_null=True,
            null_values=[table.null_marker],
        ),
    )
    if data.column_names != schema.names:
        raise ValueError(f"{table.path.name}: header differs from declared columns")
    if table.row_count is not None and data.num_rows != table.row_count:
        raise ValueError(
            f"{table.path.name}: expected {table.row_count} rows, got {data.num_rows}"
        )
    columns = []
    for i, field in enumerate(schema):
        column = data.column(i)
        if not field.nullable and column.null_count:
            raise ValueError(f"{table.path.name}: NULL in required field {field.name}")
        if pa.types.is_time(field.type):
            column = pa.array(
                [decode(x, table.columns[i].type) for x in column.to_pylist()],
                type=field.type,
            )
        columns.append(column)
    return pa.Table.from_arrays(columns, schema=schema)


def _freeze_clock(sql: str, clock: datetime) -> str:
    """Replace SQL clock expressions at token boundaries, preserving literal text."""
    tokens = Tokenizer().tokenize(sql)
    expressions = {
        "current_date": f"DATE '{clock.date().isoformat()}'",
        "current_timestamp": f"TIMESTAMPTZ '{clock.isoformat()}'",
        "now": f"TIMESTAMPTZ '{clock.isoformat()}'",
        "localtimestamp": f"TIMESTAMP '{clock.replace(tzinfo=None).isoformat()}'",
        "current_time": f"TIME '{clock.time().isoformat()}'",
        "localtime": f"TIME '{clock.time().isoformat()}'",
    }
    for i in reversed(range(len(tokens))):
        token = tokens[i]
        word = sql[token.start : token.end + 1].lower()
        if word not in expressions:
            continue
        has_call = i + 2 < len(tokens) and [t.text for t in tokens[i + 1 : i + 3]] == [
            "(",
            ")",
        ]
        if word == "now" and not has_call:
            continue
        end = tokens[i + 2].end if has_call else token.end
        sql = sql[: token.start] + expressions[word] + sql[end + 1 :]
    return sql


def _session(dataset: Dataset) -> SessionContext:
    config = SessionConfig().with_target_partitions(1)
    config.set("datafusion.execution.time_zone", dataset.timezone)
    ctx = SessionContext(config)
    for name, table in dataset.tables.items():
        data = _load_table(table)
        batches = data.to_batches() or [
            pa.RecordBatch.from_arrays(
                [pa.array([], type=f.type) for f in data.schema], schema=data.schema
            )
        ]
        ctx.register_record_batches(name, [batches])
    for name, sql in dataset.views.items():
        ctx.register_view(name, ctx.sql(sql))
    return ctx


def _fixture_query(sql: str, relations: set[str]) -> None:
    """Allow SELECT queries over registered tables, views and query-local CTEs."""
    statements = parse(sql, read="postgres")
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise ValueError("fixture execution requires a single read-only query")
    query = statements[0]
    local = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise TypeError("fixture execution requires named fixture relations")
        name = table.name.lower()
        if not table.db and not table.catalog and name in local:
            continue
        if (
            name not in relations
            or table.db.lower() not in {"", "public"}
            or table.catalog.lower() not in {"", "datafusion"}
        ):
            raise ValueError(f"unknown fixture relation {table.sql()}")


def _serve(pipe: Connection, dataset: Dataset) -> None:
    """Own a fresh native session in the process that enforces the query lifetime."""
    try:
        ctx = _session(dataset)
        clock = datetime.fromisoformat(dataset.clock).astimezone(
            ZoneInfo(dataset.timezone)
        )
        options = (
            SQLOptions()
            .with_allow_ddl(False)
            .with_allow_dml(False)
            .with_allow_statements(False)
        )
        relations = {name.lower() for name in (*dataset.tables, *dataset.views)}
        pipe.send((True, None))
        while request := pipe.recv():
            sql, limit = request
            try:
                _fixture_query(sql, relations)
                frame = ctx.sql(_freeze_clock(sql, clock), options=options)
                if limit is not None:
                    frame = frame.limit(limit)
                schema = frame.schema()
                result = pa.Table.from_batches(frame.collect(), schema=schema)
            except Exception as exc:  # noqa: BLE001 - serialize native worker exceptions across IPC.
                pipe.send((False, str(exc)))
            else:
                pipe.send((True, result))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:  # noqa: BLE001 - serialize native worker exceptions across IPC.
        pipe.send((False, str(exc)))
    finally:
        pipe.close()


class Engine:
    """Execute queries against typed fixture tables under a per-case deadline."""

    def __init__(self, dataset: Dataset):
        self.dataset = dataset
        self._worker: BaseProcess | None = None
        self._pipe: Connection | None = None

    def __enter__(self) -> Self:
        self._start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _start(self) -> None:
        context = mp.get_context("spawn")
        local, remote = context.Pipe()
        self._pipe = local
        self._worker = context.Process(
            target=_serve, args=(remote, self.dataset), daemon=True
        )
        self._worker.start()
        remote.close()
        try:
            self._receive(120)
        except BaseException:
            self.close()
            raise

    def _receive(self, timeout: float) -> Any:
        assert self._pipe is not None
        if not self._pipe.poll(timeout):
            self.close()
            raise TimeoutError(f"fixture worker exceeded {timeout:g}s")
        try:
            ok, value = self._pipe.recv()
        except (EOFError, OSError) as exc:
            self.close()
            raise RuntimeError("fixture worker exited") from exc
        if not ok:
            raise ValueError(value)
        return value

    def execute(
        self, sql: str, timeout: float = 30, *, limit: int | None = None
    ) -> pa.Table:
        """Return Arrow columns by position, preserving duplicate output names."""
        if self._worker is None:
            self._start()
        assert self._pipe is not None
        self._pipe.send((sql, limit))
        return self._receive(timeout)

    def close(self) -> None:
        """Release fixture memory and terminate any in-flight native operation."""
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None
        if self._worker is not None:
            if self._worker.is_alive():
                self._worker.kill()
            self._worker.join()
            self._worker.close()
            self._worker = None
