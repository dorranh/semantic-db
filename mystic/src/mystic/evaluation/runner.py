"""Experiment scheduling, verified execution and resumable per-case reports."""

from __future__ import annotations

import hashlib
import json
import os
import time
import tomllib
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import pyarrow as pa
from pydantic import BaseModel, ConfigDict, Field

from mystic.catalog import Catalog, load_catalog
from mystic.generation import GenerationResult, Settings, generate

from .backends import QueryEngine, open_engine
from .checks import validate
from .compare import compare
from .dataset import Case, Dataset, Expected, load_dataset
from .report import digest, output_lock, read_records, summarize, write_json


class _Experiment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    configurations: list[dict[str, Any]] = Field(min_length=1)
    defaults: dict[str, Any] = Field(default_factory=dict)
    workers: int = Field(default=4, ge=1, le=64)
    repetitions: int = Field(default=1, ge=1)
    query_timeout: float = Field(default=30, gt=0)


class _Configuration(BaseModel):
    name: str
    descriptor: str
    settings: Settings
    repetition: int


def _configurations(exp: _Experiment, dataset: Dataset) -> list[_Configuration]:
    configs: list[_Configuration] = []
    for raw in exp.configurations:
        values = {**exp.defaults, **raw}
        name = str(values.pop("name"))
        descriptor = str(values.pop("descriptor", "ddl"))
        values.setdefault(
            "dialect",
            "datafusion"
            if values.get("mode") == "extraction"
            else dataset.native_engine,
        )
        if values["dialect"] == "postgresql":
            values["dialect"] = "postgres"
        settings = Settings.model_validate(values)
        if settings.dialect not in {"postgres", "datafusion"} or (
            settings.mode == "extraction" and settings.dialect != "datafusion"
        ):
            raise ValueError(
                "Evaluation supports PostgreSQL direct and DataFusion direct or extraction"
            )
        for rep in range(1, exp.repetitions + 1):
            configs.append(
                _Configuration(
                    name=f"{name}/{rep}",
                    descriptor=descriptor,
                    settings=settings,
                    repetition=rep,
                )
            )
    if len(configs) != len({c.name for c in configs}):
        raise ValueError("experiment configuration names must be unique")
    return configs


def _score(
    result: GenerationResult,
    case: Case,
    engine: QueryEngine,
    references: dict[str, pa.Table],
    timeout: float,
) -> tuple[str, str | None]:
    if result.status != "ok":
        return result.status, result.diagnostic
    if not result.sql:
        return "generation_error", "generator returned an empty query"
    expected = case.expected if case.expected is not None else references[case.id]
    size = len(expected.rows) if isinstance(expected, Expected) else expected.num_rows
    try:
        actual = engine.execute(
            result.sql, timeout, limit=None if case.comparison.bird_ex else size + 1
        )
    except (ValueError, RuntimeError, TimeoutError) as exc:
        return "execution_error", str(exc)[:1024]
    difference = compare(actual, expected, case.comparison)
    return ("wrong_result", difference) if difference else ("correct", None)


def _generate_cases(
    config: _Configuration,
    catalog: Catalog,
    dataset: Dataset,
    cases: list[Case],
    workers: int,
    generator: Callable[..., GenerationResult],
) -> Iterator[tuple[Case, GenerationResult]]:
    # Bound the number of submitted calls so interruption only consumes in-flight work.
    iterator = iter(cases)
    running: dict[Future, Case] = {}
    pool = ThreadPoolExecutor(max_workers=workers)

    def submit() -> None:
        if case := next(iterator, None):
            future = pool.submit(
                generator,
                case.question,
                catalog,
                config.settings,
                clock=dataset.clock,
                timezone=dataset.timezone,
            )
            running[future] = case

    try:
        for _ in range(workers):
            submit()
        while running:
            ready = next(as_completed(running))
            case = running.pop(ready)
            yield case, ready.result()
            submit()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _dependencies(dialects: set[str]) -> dict[str, str]:
    databases = {
        "psycopg" if dialect == "postgres" else "datafusion" for dialect in dialects
    }
    try:
        return {
            lib: version(lib)
            for lib in (
                "mystic",
                "pydantic-ai-slim",
                *sorted(databases),
                "pyarrow",
                "sqlglot",
                "tiktoken",
            )
        }
    except PackageNotFoundError as exc:
        extra = "postgres" if exc.name == "psycopg" else exc.name
        raise ValueError(
            f"Install the evaluation extra with uv sync --extra {extra}"
        ) from exc


def run_experiment(
    dataset: Path,
    experiment: Path,
    output: Path | None = None,
    *,
    generator: Callable[..., GenerationResult] = generate,
    generator_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Run or resume a TOML experiment and return its execution-accuracy report."""
    inputs = load_dataset(dataset)
    exp = _Experiment.model_validate(tomllib.loads(experiment.read_text()))
    configs = _configurations(exp, inputs)
    targets = {c.settings.dialect for c in configs}
    references_on = {inputs.reference_engine} if inputs.reference_engine else targets
    dialects = targets | references_on
    catalogs = {
        (fmt, dialect): load_catalog(inputs.descriptors[fmt], dialect=dialect)
        for fmt, dialect in {(c.descriptor, c.settings.dialect) for c in configs}
    }
    code_root = Path(__file__).resolve().parents[1]
    code_hash = digest(
        {
            str(p.relative_to(code_root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(code_root.rglob("*.py"))
        }
    )
    manifest = {
        "format_version": 1,
        "dataset": inputs.id,
        "dataset_version": inputs.version,
        "dataset_hash": inputs.fingerprint,
        "descriptor_hashes": {
            fmt: hashlib.sha256(inputs.descriptors[fmt].read_bytes()).hexdigest()
            for fmt in sorted({c.descriptor for c in configs})
        },
        "code_hash": code_hash,
        "dependencies": _dependencies(dialects),
        "configurations": [c.model_dump(mode="json") for c in configs],
        "clock": inputs.clock,
        "timezone": inputs.timezone,
        "query_timeout": exp.query_timeout,
    }
    if generator_fingerprint:
        manifest["generator_fingerprint"] = generator_fingerprint
    fingerprint = digest(manifest)
    destination = output or Path("runs") / inputs.id / fingerprint[:16]
    cases = [c for c in inputs.cases if c.scored]
    config_names = [c.name for c in configs]
    manifest_path = destination / "manifest.json"
    records_path = destination / "cases.jsonl"
    summary_path = destination / "summary.json"
    with output_lock(destination):
        if (
            manifest_path.exists()
            and json.loads(manifest_path.read_bytes()) != manifest
        ):
            raise ValueError(
                f"run fingerprint differs from {manifest_path}; choose another output directory"
            )
        if not manifest_path.exists() and (
            records_path.exists() or summary_path.exists()
        ):
            raise ValueError("incomplete run directory has no manifest")
        write_json(manifest_path, manifest)
        records = read_records(records_path)
        completed = {(r["configuration"], r["case_id"]) for r in records}
        allowed = {(c, i.id) for c in config_names for i in cases}
        if len(records) != len(completed) or not completed <= allowed:
            raise ValueError("run contains duplicate or unrecognized case records")
        with ExitStack() as stack:
            engines = {
                dialect: stack.enter_context(open_engine(inputs, dialect))
                for dialect in sorted(dialects)
            }
            verified = {
                dialect: validate(inputs, engine, exp.query_timeout, dialect)
                for dialect, engine in engines.items()
                if dialect in references_on
            }
            reports = {}
            for dialect in sorted(targets):
                reference = inputs.reference_engine or dialect
                reports[dialect] = dict(
                    verified[reference][0],
                    reference_engine=reference,
                    reference_engine_version=engines[reference].version,
                    engine=dialect,
                    engine_version=engines[dialect].version,
                )
            checks = (
                next(iter(reports.values()))
                if len(reports) == 1
                else {
                    "dataset": inputs.id,
                    "fingerprint": inputs.fingerprint,
                    "scheduled": len(cases),
                    "complete": all(r["complete"] for r in reports.values()),
                    "engines": reports,
                }
            )
            if records and summary_path.exists():
                prior = json.loads(summary_path.read_bytes())["check"]
                for dialect, current in reports.items():
                    previous = prior.get("engines", {}).get(dialect, prior)
                    if (
                        previous.get("engine_version") != current["engine_version"]
                        or previous.get("reference_engine_version")
                        != current["reference_engine_version"]
                    ):
                        raise ValueError(
                            f"{dialect} version changed; choose a new output directory"
                        )
            summary = {
                "output": str(destination),
                "check": checks,
                "fingerprint": fingerprint,
                "complete": False,
            }
            write_json(summary_path, summary)
            if not checks["complete"]:
                return summary
            try:
                with records_path.open("a", encoding="utf-8") as stream:
                    for config in configs:
                        engine = engines[config.settings.dialect]
                        references = verified[
                            inputs.reference_engine or config.settings.dialect
                        ][1]
                        pending = [
                            c for c in cases if (config.name, c.id) not in completed
                        ]
                        for case, result in _generate_cases(
                            config,
                            catalogs[config.descriptor, config.settings.dialect],
                            inputs,
                            pending,
                            exp.workers,
                            generator,
                        ):
                            started = time.monotonic()
                            status, detail = _score(
                                result, case, engine, references, exp.query_timeout
                            )
                            record = {
                                "configuration": config.name,
                                "case_id": case.id,
                                "group": case.primary_group,
                                "engine": config.settings.dialect,
                                "status": status,
                                "diagnostic": detail,
                                "sql": result.sql,
                                "plan": result.plan,
                                "metadata": result.model_dump(mode="json")["metadata"],
                                "scoring_ms": round(
                                    (time.monotonic() - started) * 1000, 3
                                ),
                            }
                            stream.write(
                                json.dumps(record, ensure_ascii=False, allow_nan=False)
                                + "\n"
                            )
                            stream.flush()
                            os.fsync(stream.fileno())
                            records.append(record)
            finally:
                summary.update(summarize(records, len(cases), config_names))
                write_json(summary_path, summary)
    return summary
