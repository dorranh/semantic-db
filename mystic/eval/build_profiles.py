"""Rebuild Mystic benchmark descriptors from the vendored snapshots."""

import csv
import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
BIRD = "bird-minidev-formula1-v1"
TRANSFORM_VERSION = 2
type Record = dict[str, Any]

SQL_TYPES = {
    "int16": "SMALLINT",
    "int32": "INTEGER",
    "int64": "BIGINT",
    "float32": "REAL",
    "float64": "DOUBLE PRECISION",
    "utf8": "VARCHAR",
    "boolean": "BOOLEAN",
    "date32": "DATE",
    "time64(us)": "TIME",
    "timestamp(us)": "TIMESTAMP",
    "timestamp(us,UTC)": "TIMESTAMP WITH TIME ZONE",
    "decimal128(18,2)": "DECIMAL(18,2)",
    "decimal128(18,6)": "DECIMAL(18,6)",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def identifiers(names: list[str]) -> str:
    return ", ".join(map(quoted, names))


def foreign_keys(database: Path) -> list[Record]:
    edges: list[Record] = []
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        tables = db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"
        )
        for (name,) in tables.fetchall():
            grouped: dict[int, list[tuple[int, str, str, str]]] = defaultdict(list)
            for key, seq, target, left, right, *_ in db.execute(
                f"PRAGMA foreign_key_list({quoted(name)})"
            ):
                grouped[key].append((seq, target.lower(), left.lower(), right.lower()))
            for parts in grouped.values():
                parts.sort()
                target = parts[0][1]
                left_columns = [part[2] for part in parts]
                edges.append(
                    {
                        "name": "_".join([name.lower(), *left_columns, target]),
                        "from": name.lower(),
                        "to": target,
                        "from_columns": left_columns,
                        "to_columns": [part[3] for part in parts],
                    }
                )
    return sorted(edges, key=lambda edge: edge["name"])


def ddl(schemas: Record, edges: list[Record]) -> str:
    statements: list[str] = []
    for table, schema in schemas.items():
        lines = [
            f"{quoted(c['name'])} {SQL_TYPES[c['type']]}"
            + ("" if c["nullable"] else " NOT NULL")
            for c in schema["columns"]
        ]
        if schema["primary_key"]:
            lines.append(f"PRIMARY KEY ({identifiers(schema['primary_key'])})")
        for edge in edges:
            if edge["from"] == table:
                lines.append(
                    f"CONSTRAINT {quoted(edge['name'])} FOREIGN KEY ({identifiers(edge['from_columns'])}) "
                    f"REFERENCES {quoted(edge['to'])} ({identifiers(edge['to_columns'])})"
                )
        statements.append(
            f"CREATE TABLE {quoted(table)} (\n  " + ",\n  ".join(lines) + "\n);"
        )
    return "\n\n".join(statements) + "\n"


def formula1_model(
    dataset: Path, schemas: Record, edges: list[Record]
) -> tuple[Record, Record]:
    tables: list[Record] = []
    sources: Record = {}
    desc_files = {
        p.stem.lower(): p
        for p in (dataset / "source/database_description").glob("*.csv")
    }
    for name, schema in schemas.items():
        path = desc_files[name]
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
            descriptions = {
                row["original_column_name"].strip().casefold(): row
                for row in csv.DictReader(stream)
            }
        fields: list[Record] = []
        for column in schema["columns"]:
            field = column["name"]
            row = descriptions.get(field.casefold(), {})
            entry: Record = {
                "name": field,
                "datatype": {
                    "int64": "Integer",
                    "float64": "Float",
                    "utf8": "String",
                    "date32": "Date",
                }[column["type"]],
                "expression": {
                    "dialects": [{"dialect": "ANSI_SQL", "expression": field}]
                },
                "custom_extensions": [
                    {
                        "vendor_name": "MYSTIC",
                        "data": json.dumps(
                            {
                                "sql_type": SQL_TYPES[column["type"]],
                                "nullable": column["nullable"],
                            }
                        ),
                    }
                ],
            }
            label = row.get("column_name", "").strip()
            prose = row.get("column_description", "").strip()
            if label:
                entry["ai_context"] = {"synonyms": [label]}
            if prose:
                entry["description"] = prose
            if label or prose:
                sources[f"{name}.{field}"] = {
                    "path": path.relative_to(dataset).as_posix(),
                    "key": row["original_column_name"].strip(),
                    "fields": [
                        k
                        for k, v in [
                            ("column_name", label),
                            ("column_description", prose),
                        ]
                        if v
                    ],
                }
            fields.append(entry)
        tables.append(
            {
                "name": name,
                "source": name,
                "primary_key": schema["primary_key"],
                "fields": fields,
            }
        )
    return {
        "version": "0.2.0.dev0",
        "semantic_model": [
            {"name": "formula1", "datasets": tables, "relationships": edges}
        ],
    }, sources


def _bind_commerce_views(semantic_model: Record, schemas: Record) -> dict[str, str]:
    """Materialize the authored view lineage as SQL and exposed catalog fields."""
    datasets = semantic_model["datasets"]
    by_name = {relation["name"]: relation for relation in datasets}
    views: dict[str, str] = {}
    for extension in semantic_model["custom_extensions"]:
        view = json.loads(extension["data"])
        if view["kind"] != "view_lineage":
            continue
        name, source = view["name"], view["source_dataset"]
        fields = {f["name"]: f for f in by_name[source]["fields"]}
        schema = schemas[source]
        columns = {c["name"]: c for c in schema["columns"]}
        mapping = view["columns"]
        projection = ", ".join(
            f"{quoted(original)} AS {quoted(alias)}"
            for alias, original in mapping.items()
        )
        views[name] = f"SELECT {projection} FROM {quoted(source)}"
        aliases = {original: alias for alias, original in mapping.items()}
        keys = schema["primary_key"]
        pk = [aliases[k] for k in keys] if all(k in aliases for k in keys) else []
        schemas[name] = {
            "columns": [
                {**columns[src], "name": alias} for alias, src in mapping.items()
            ],
            "primary_key": pk,
        }
        relation = {
            "name": name,
            "source": name,
            "primary_key": pk,
            "fields": [
                {
                    "name": alias,
                    "datatype": fields[src]["datatype"],
                    "expression": {
                        "dialects": [{"dialect": "ANSI_SQL", "expression": alias}]
                    },
                }
                for alias, src in mapping.items()
            ],
        }
        datasets.append(relation)
        by_name[name] = relation
    return views


def build(dataset: Path) -> None:
    """Render the standalone descriptors and write their input provenance."""
    output = ROOT / "profiles" / dataset.name
    output.mkdir(parents=True, exist_ok=True)
    schemas = read_json(dataset / "schemas.json")
    edges: list[Record] = []
    provenance: Record = {
        "transform_version": TRANSFORM_VERSION,
        "schema_source": "schemas.json",
    }
    if dataset.name == BIRD:
        edges = foreign_keys(dataset / "source/formula_1.sqlite")
        model, provenance["field_metadata"] = formula1_model(dataset, schemas, edges)
        provenance["relationship_source"] = "source/formula_1.sqlite"
    else:
        model = read_json(dataset / "model.ossie.yaml")
        for semantic_model in model["semantic_model"]:
            for relation in semantic_model["datasets"]:
                relation["source"] = relation["name"]
            views = _bind_commerce_views(semantic_model, schemas)
            write_json(output / "views.json", views)
        provenance["semantic_source"] = "model.ossie.yaml"
    (output / "schema.sql").write_text(ddl(schemas, edges))
    write_json(output / "model.ossie.json", model)
    provenance["sha256"] = {
        file: hashlib.sha256((output / file).read_bytes()).hexdigest()
        for file in ["schema.sql", "model.ossie.json"]
    }
    write_json(output / "provenance.json", provenance)


if __name__ == "__main__":
    for dataset_id in [BIRD, "commerce-v1"]:
        build(ROOT / "datasets" / dataset_id)
