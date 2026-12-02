"""Offline validation of fixture inputs and reference executions."""

from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pyarrow as pa

from .backends import QueryEngine, open_engine
from .compare import compare
from .dataset import Dataset, load_dataset
from .types import decode


def validate(
    dataset: Dataset, engine: QueryEngine, timeout: float, dialect: str
) -> tuple[dict[str, Any], dict[str, pa.Table]]:
    """Check every result contract and retain gold tables for reference-only cases."""
    failures: list[dict[str, str]] = []
    companions: dict[str, list[str]] = {}
    references: dict[str, pa.Table] = {}
    executed = 0
    for case in dataset.cases:
        if not case.scored:
            assert case.expected is not None
            companions.setdefault(case.expected.outcome, []).append(case.id)
            continue
        try:
            reference = (
                case.datafusion_sql if dialect == "datafusion" else None
            ) or case.sql
            if reference:
                limit = (
                    len(case.expected.rows) + 1
                    if case.expected and not case.comparison.bird_ex
                    else None
                )
                actual = engine.execute(reference, timeout, limit=limit)
                if case.expected:
                    error = compare(actual, case.expected, case.comparison)
                    if error:
                        raise ValueError(error)
                else:
                    references[case.id] = actual
                executed += 1
            elif case.expected:
                # An authored row oracle is sufficient for a user-defined dataset.
                for row in case.expected.rows:
                    for column, value in zip(case.expected.columns, row, strict=True):
                        decode(value, column.type)
            else:
                raise ValueError("missing case oracle")
        except (ValueError, RuntimeError, TimeoutError) as exc:
            failures.append({"case_id": case.id, "error": str(exc)[:1024]})
    scheduled = sum(c.scored for c in dataset.cases)
    if (
        dataset.id == "bird-minidev-formula1-v1"
        and executed != scheduled
        and not failures
    ):
        failures.append(
            {
                "case_id": "dataset",
                "error": "Formula 1 requires an executable reference for every case",
            }
        )
    return {
        "dataset": dataset.id,
        "engine": dialect,
        "engine_version": engine.version,
        "version": dataset.version,
        "fingerprint": dataset.fingerprint,
        "tables": len(dataset.tables),
        "scheduled": scheduled,
        "references_passed": executed,
        "companions": companions,
        "errors": failures,
        "complete": not failures,
    }, references


def check_dataset(
    path: Path, timeout: float = 30, dialect: str | None = None
) -> dict[str, Any]:
    """Validate a benchmark offline and return its machine-readable summary."""
    try:
        dataset = load_dataset(path)
        dialect = dialect or dataset.native_engine
        with ExitStack() as stack:
            engine = stack.enter_context(open_engine(dataset, dialect))
            reference = dataset.reference_engine or dialect
            oracle = (
                engine
                if reference == dialect
                else stack.enter_context(open_engine(dataset, reference))
            )
            report, _ = validate(dataset, oracle, timeout, reference)
            report.update(
                reference_engine=reference,
                reference_engine_version=oracle.version,
                engine=dialect,
                engine_version=engine.version,
            )
            return report
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        return {
            "complete": False,
            "errors": [{"case_id": "dataset", "error": str(exc)[:1024]}],
        }
