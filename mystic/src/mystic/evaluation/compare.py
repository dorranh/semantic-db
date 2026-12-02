"""Positional, typed comparison of benchmark query results."""

from __future__ import annotations

import math
from collections import Counter, deque
from collections.abc import Sequence
from typing import Any

import pyarrow as pa

from .dataset import Comparison, Expected, Tolerance
from .types import arrow_type, decode

type Row = tuple[Any, ...]


def _equal(left: Any, right: Any, tolerance: Tolerance | None) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if left == right:
        return True
    if tolerance and left is not None and right is not None:
        try:
            return math.isclose(
                left, right, abs_tol=tolerance.absolute, rel_tol=tolerance.relative
            )
        except (TypeError, OverflowError):
            return False
    return False


def _row_matches(a: Row, b: Row, tolerances: Sequence[Tolerance | None]) -> bool:
    return all(_equal(x, y, t) for x, y, t in zip(a, b, tolerances, strict=True))


def _unordered_match(
    actual: list[Row], expected: list[Row], tolerances: list[Tolerance | None]
) -> bool:
    def key(row: Row) -> tuple:
        # A boolean cannot stand in for an integer, even when widths are ignored.
        return tuple((isinstance(val, bool), val) for val in row)

    try:
        if Counter(map(key, actual)) == Counter(map(key, expected)):
            return True
    except TypeError:
        return False  # A candidate projected a nested value against a scalar oracle.
    if not any(tolerances):
        return False

    # Find a one-to-one assignment when measurement tolerance intervals overlap.
    # An augmenting path can reassign an earlier row to another admissible value.
    edges = [
        [j for j, row in enumerate(actual) if _row_matches(row, want, tolerances)]
        for want in expected
    ]
    owner: dict[int, int] = {}
    for start in range(len(expected)):
        queue = deque([start])
        parent: dict[int, tuple[int, int]] = {}
        visited = {start}
        while queue:
            current = queue.popleft()
            for j in edges[current]:
                if j not in owner:
                    owner[j] = current
                    while current in parent:
                        previous, matched = parent[current]
                        owner[matched] = previous
                        current = previous
                    break
                next_expected = owner[j]
                if next_expected not in visited:
                    visited.add(next_expected)
                    parent[next_expected] = (current, j)
                    queue.append(next_expected)
            else:
                continue
            break
        else:
            return False
    return True


def _rows(table: pa.Table) -> list[Row]:
    return list(
        zip(
            *(table.column(i).to_pylist() for i in range(table.num_columns)),
            strict=True,
        )
    )


def compare(
    actual: pa.Table, expected: Expected | pa.Table, rules: Comparison
) -> str | None:
    """Return a bounded mismatch explanation, or None when the rows match."""
    tolerances: list[Tolerance | None]
    if isinstance(expected, Expected):
        fields = [pa.field(c.name, arrow_type(c.type)) for c in expected.columns]
        tolerances = [c.tolerance for c in expected.columns]
        gold = [
            tuple(decode(v, c.type) for v, c in zip(row, expected.columns, strict=True))
            for row in expected.rows
        ]
    else:
        fields = list(expected.schema)
        tolerances = [None] * len(fields)
        gold = _rows(expected)
    if rules.bird_ex:
        try:
            return (
                None if set(_rows(actual)) == set(gold) else "BIRD EX row sets differ"
            )
        except TypeError:
            return "BIRD EX requires hashable result rows"
    if actual.num_columns != len(fields):
        return f"expected {len(fields)} columns, got {actual.num_columns}"
    if actual.num_rows != len(gold):
        return f"expected {len(gold)} rows, got {actual.num_rows}"
    for i, column in enumerate(fields):
        field = actual.schema.field(i)
        if rules.assert_names and field.name != column.name:
            return f"column {i + 1}: expected name {column.name!r}, got {field.name!r}"
        if rules.assert_physical_types and field.type != column.type:
            return f"column {i + 1}: expected {column.type}, got {field.type}"
    rows = _rows(actual)
    if rules.ordered:
        for index, (a, b) in enumerate(zip(rows, gold, strict=True), 1):
            if not _row_matches(a, b, tolerances):
                return f"row {index}: expected {b!r}, got {a!r}"[:512]
    elif not _unordered_match(rows, gold, tolerances):
        return f"row multisets differ; expected sample {gold[:2]!r}, actual sample {rows[:2]!r}"[
            :512
        ]
    return None
