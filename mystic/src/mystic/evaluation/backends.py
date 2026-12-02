"""Dispatch evaluation to the requested optional database backend."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

import pyarrow as pa

from .dataset import Dataset


class QueryEngine(Protocol):
    """A loaded fixture session returning typed rows in projection order."""

    version: str

    def execute(
        self, sql: str, timeout: float = 30, *, limit: int | None = None
    ) -> pa.Table: ...


@contextmanager
def open_engine(dataset: Dataset, dialect: str) -> Iterator[QueryEngine]:
    """Open the selected engine and release its fixture resources after use."""
    try:
        if dialect == "datafusion":
            from .engine import Engine

            manager = Engine(dataset)
        elif dialect in {"postgres", "postgresql"}:
            from .postgres import postgres_fixture

            manager = postgres_fixture(dataset)
        else:
            raise ValueError(f"Unknown evaluation engine {dialect}")
    except ModuleNotFoundError as exc:
        raise ValueError(
            f"Install the {dialect} evaluation extra with uv sync --extra {dialect}"
        ) from exc
    with manager as session:
        yield session
