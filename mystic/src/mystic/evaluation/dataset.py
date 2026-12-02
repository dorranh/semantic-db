"""Versioned dataset inputs for execution scoring."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Column(BaseModel):
    """Physical name, Arrow type and nullability of a fixture column."""

    name: str
    type: str
    nullable: bool = True


class Table(BaseModel):
    """A CSV fixture and its explicitly typed schema."""

    path: Path
    primary_key: list[str] = Field(default_factory=list)
    columns: list[Column] = Field(min_length=1)
    row_count: int | None = Field(default=None, ge=0)
    null_marker: str = r"\N"


class Comparison(BaseModel):
    """Case-specific rules for matching returned rows."""

    bird_ex: bool = False
    ordered: bool = False
    assert_names: bool = False
    assert_physical_types: bool = False


class Tolerance(BaseModel):
    """Absolute and relative tolerances for a measured numeric column."""

    absolute: float = Field(default=0, ge=0)
    relative: float = Field(default=0, ge=0)


class ResultColumn(Column):
    """Expected result column with optional numeric tolerance."""

    tolerance: Tolerance | None = None


class Expected(BaseModel):
    """Frozen typed rows or an explicitly unscored companion outcome."""

    outcome: Literal[
        "result", "needs_clarification", "rejected", "unsupported", "execution_error"
    ]
    columns: list[ResultColumn] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_shape(self) -> Expected:
        if self.outcome == "result" and (
            not self.columns or any(len(row) != len(self.columns) for row in self.rows)
        ):
            raise ValueError("expected rows must match the declared result columns")
        return self


class Case(BaseModel):
    """Question, scoring contract and optional native and DataFusion reference queries."""

    id: str
    question: str
    primary_group: str = "all"
    sql: str | None = None
    datafusion_sql: str | None = None
    expected: Expected | None = None
    comparison: Comparison = Field(default_factory=Comparison)

    @property
    def scored(self) -> bool:
        return self.expected is None or self.expected.outcome == "result"


@dataclass
class Dataset:
    """Resolved, fingerprinted inputs for a single benchmark run."""

    id: str
    version: str
    clock: str
    timezone: str
    tables: dict[str, Table]
    descriptors: dict[str, Path]
    views: dict[str, str]
    cases: list[Case]
    fingerprint: str
    native_engine: Literal["postgres", "datafusion"]
    reference_engine: Literal["postgres", "datafusion"] | None = None


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    format_version: Literal[1]
    engine: Literal["datafusion", "postgres"] | None = None
    reference_engine: Literal["postgres", "datafusion"] | None = None
    id: str
    version: str
    cases: str
    context: dict[str, str]
    schemas: str | None = None
    tables: dict[str, Table] | None = None
    descriptors: dict[str, str] = Field(default_factory=dict)
    views: dict[str, str] = Field(default_factory=dict)
    required_paired_cases: int | None = None
    required_companion_cases: int | None = None


def load_dataset(path: Path) -> Dataset:
    """Load a manifest or dataset directory, validate its inputs and hash their bytes."""
    manifest = (path / "manifest.json" if path.is_dir() else path).resolve()
    root = manifest.parent
    data = _Manifest.model_validate_json(manifest.read_bytes())
    inputs: dict[str, Path] = {"manifest": manifest}
    case_path = root / data.cases
    inputs["cases"] = case_path
    descriptors = {key: root / val for key, val in data.descriptors.items()}
    views = data.views.copy()
    adaptations: dict[str, Any] = {}
    if data.tables is not None:
        tables = data.tables
        for table in tables.values():
            table.path = root / table.path
    elif data.schemas:
        schemas = root / data.schemas
        inputs["schemas"] = schemas
        tables = {
            name: Table.model_validate(
                {**schema, "path": root / "data" / f"{name}.csv"}
            )
            for name, schema in json.loads(schemas.read_bytes()).items()
        }
        # The legacy layout keeps Mystic's derived artifacts alongside the snapshots.
        profile = root.parent.parent / "profiles" / root.name
        descriptors.setdefault("ddl", profile / "schema.sql")
        descriptors.setdefault("ossie", profile / "model.ossie.json")
        if (profile / "views.json").is_file():
            inputs["views"] = profile / "views.json"
            views.update(json.loads(inputs["views"].read_bytes()))
        if (profile / "references.json").is_file():
            inputs["references"] = profile / "references.json"
            adaptations = json.loads(inputs["references"].read_bytes())
        if (profile / "provenance.json").is_file():
            inputs["provenance"] = profile / "provenance.json"
    else:
        raise ValueError("manifest requires typed tables or a schemas file")

    clock = data.context["reference_time"]
    if datetime.fromisoformat(clock).tzinfo is None:
        raise ValueError("reference_time must include a UTC offset")
    timezone = data.context["timezone"]
    ZoneInfo(timezone)
    native_engine = data.engine or (
        "postgres" if data.id == "bird-minidev-formula1-v1" else "datafusion"
    )
    cases = []
    for raw in json.loads(case_path.read_bytes()):
        ident = raw["id"]
        expected = raw.get("expected")
        if isinstance(expected, str):
            inputs[f"expected/{ident}"] = root / expected
            expected = json.loads((root / expected).read_bytes())
        query = raw.get("sql")
        if raw.get("reference_dialect", native_engine) != native_engine:
            raise ValueError(
                f"{ident}: reference dialect must match the dataset engine"
            )
        case = Case.model_validate(
            {
                **raw,
                "expected": expected,
                "sql": query,
                "datafusion_sql": adaptations.get(ident, {}).get(
                    "sql", raw.get("datafusion_sql")
                ),
            }
        )
        if case.scored and not case.sql and case.expected is None:
            raise ValueError(f"{ident}: expected rows or a reference query required")
        cases.append(case)
    ids = {c.id for c in cases}
    if len(ids) != len(cases) or not cases or set(adaptations) - ids:
        raise ValueError("case IDs must be unique and match reference adaptations")
    scored_count = sum(c.scored for c in cases)
    for actual, declared in [
        (scored_count, data.required_paired_cases),
        (len(cases) - scored_count, data.required_companion_cases),
    ]:
        if declared is not None and actual != declared:
            raise ValueError(
                f"expected {declared} cases in outcome group, found {actual}"
            )
    inputs.update({f"table/{k}": v.path for k, v in tables.items()})
    inputs.update({f"descriptor/{k}": v for k, v in descriptors.items()})
    digest = hashlib.sha256()
    for label, file in sorted(inputs.items()):
        with file.open("rb") as stream:
            digest.update(
                label.encode() + b"\0" + hashlib.file_digest(stream, "sha256").digest()
            )
    return Dataset(
        data.id,
        data.version,
        clock,
        timezone,
        tables,
        descriptors,
        views,
        cases,
        digest.hexdigest(),
        native_engine,
        data.reference_engine,
    )
