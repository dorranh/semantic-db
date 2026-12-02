"""Reproducible per-configuration and paired experiment reports."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import combinations
from pathlib import Path
from sqlite3 import OperationalError, connect
from typing import Any


def digest(value: Any) -> str:
    """Hash a JSON value in canonical order."""
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def write_json(path: Path, value: Any) -> None:
    """Publish a report atomically."""
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    temp.replace(path)


@contextmanager
def output_lock(directory: Path) -> Iterator[None]:
    """Hold an OS-backed writer lock that is released on process exit."""
    directory.mkdir(parents=True, exist_ok=True)
    db = connect(directory / ".lock.sqlite", timeout=0)
    try:
        try:
            db.execute("BEGIN IMMEDIATE")
        except OperationalError as exc:
            raise ValueError(f"another process owns {directory}") from exc
        yield
    finally:
        db.close()


def read_records(path: Path) -> list[dict[str, Any]]:
    """Recover complete JSONL records, discarding a torn final append on resume."""
    if not path.exists():
        return []
    records = []
    with path.open("rb+") as stream:
        while True:
            start = stream.tell()
            line = stream.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                stream.truncate(start)
                break
            records.append(json.loads(line))
    return records


def _usage(rows: list[dict[str, Any]], key: str) -> dict[str, int | None]:
    known = [r["metadata"][key] for r in rows if r["metadata"].get(key) is not None]
    return {
        "total_reported": sum(known) if known else None,
        "cases_reporting": len(known),
    }


def summarize(
    records: list[dict[str, Any]], scheduled: int, configuration_ids: list[str]
) -> dict[str, Any]:
    """Summarize all scheduled cases and pair outcomes across configurations."""
    by_configuration: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_configuration[record["configuration"]].append(record)
    configs: dict[str, Any] = {}
    cases_by_config = {}
    for config in configuration_ids:
        rows = by_configuration[config]
        counts = Counter(r["status"] for r in rows)
        complete = len(rows) == scheduled and not counts["benchmark_error"]
        fitted = sum(
            r["metadata"].get("assembled_input_tokens") is not None
            and r["status"] != "budget_overflow"
            for r in rows
        )
        difficulty: dict[str, Counter] = defaultdict(Counter)
        for row in rows:
            difficulty[row["group"]][row["status"]] += 1
        configs[config] = {
            "scheduled": scheduled,
            "finished": len(rows),
            "complete": complete,
            "correct": counts["correct"],
            "accuracy": counts["correct"] / scheduled if complete else None,
            "budget_coverage": fitted / scheduled if complete else None,
            "counts": dict(counts),
            "by_difficulty": dict(difficulty),
            "input_tokens": _usage(rows, "input_tokens"),
            "output_tokens": _usage(rows, "output_tokens"),
        }
        cases_by_config[config] = {r["case_id"]: r for r in rows}
    pairs = []
    for a, b in combinations(configuration_ids, 2):
        left, right = cases_by_config[a], cases_by_config[b]
        ids = sorted(left.keys() & right.keys())
        pairs.append(
            {
                "left": a,
                "right": b,
                "paired": len(ids),
                "gained": [
                    i
                    for i in ids
                    if left[i]["status"] != "correct"
                    and right[i]["status"] == "correct"
                ],
                "lost": [
                    i
                    for i in ids
                    if left[i]["status"] == "correct"
                    and right[i]["status"] != "correct"
                ],
                "changed_context": sum(
                    left[i]["metadata"].get("rendered_descriptor")
                    != right[i]["metadata"].get("rendered_descriptor")
                    for i in ids
                ),
            }
        )
    return {
        "complete": all(c["complete"] for c in configs.values()),
        "configurations": configs,
        "pairs": pairs,
    }
