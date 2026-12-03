"""Logical names, physical bindings and declared join paths."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import sqlglot
import yaml
from pydantic import BaseModel, Field
from sqlglot import exp
from sqlglot.errors import SqlglotError


class Column(BaseModel):
    """One exposed field bound to a physical scalar expression."""

    dtype: str
    expression: str
    description: str = ""
    sample_values: list[str | int | float | bool | None] = Field(default_factory=list)
    nullable: bool | None = None


class Relation(BaseModel):
    """Queryable relation with a logical schema and declared unique keys."""

    table: str
    fields: dict[str, Column]
    keys: list[list[str]] = Field(default_factory=list)
    description: str = ""


class Edge(BaseModel):
    """One directed role, with guaranteed uniqueness on the target when known."""

    name: str
    source: str
    target: str
    source_fields: list[str]
    target_fields: list[str]
    target_unique: bool
    description: str = ""


class Measure(BaseModel):
    """A catalog-authored aggregate with a declared home relation and grain."""

    relation: str
    grain: list[str]
    expression: str
    description: str = ""
    unsupported_reason: str | None = None


class Catalog(BaseModel):
    """The model-visible relations and names accepted by the compiler."""

    relations: dict[str, Relation]
    edges: list[Edge] = Field(default_factory=list)
    measures: dict[str, Measure] = Field(default_factory=dict)
    instructions: str = ""
    raw_ddl: str | None = None
    ddl_dialect: str = Field(default="datafusion", exclude=True)
    extra_edges: list[dict[str, Any]] = Field(default_factory=list, exclude=True)

    def subset(self, names: list[str]) -> Catalog:
        """Return the catalog induced by these relations, preserving rank order."""
        subset = Catalog(
            relations={name: self.relations[name] for name in names},
            edges=[e for e in self.edges if e.source in names and e.target in names],
            measures={k: m for k, m in self.measures.items() if m.relation in names},
            instructions=self.instructions,
        )
        if self.raw_ddl is not None:
            subset.ddl_dialect = self.ddl_dialect
            subset.raw_ddl = _selected_ddl(self.raw_ddl, self.ddl_dialect, tuple(names))
            subset.extra_edges = [
                e for e in self.extra_edges if e["from"] in names and e["to"] in names
            ]
        return subset

    def render(self, *, direct: bool) -> str:
        """Render raw DDL when available, or compact typed catalog JSON."""
        if direct and self.raw_ddl is not None:
            extras = "".join("\n-- " + json.dumps(e) for e in self.extra_edges)
            return self.raw_ddl + extras
        if direct:
            return self.model_dump_json(exclude={"raw_ddl"}, exclude_defaults=True)
        # Group roles under their source so the model can copy a traversal directly.
        roles: dict[str, dict[str, Any]] = {name: {} for name in self.relations}
        for edge in self.edges:
            roles[edge.source][edge.name] = edge.model_dump(
                exclude={"name", "source"}, exclude_defaults=True
            )
        relations = {}
        for name, rel in self.relations.items():
            fields = {
                key: col.model_dump(
                    exclude={"expression"} if col.expression == key else set(),
                    exclude_defaults=True,
                )
                for key, col in rel.fields.items()
            }
            relations[name] = {
                "fields": fields,
                "roles": roles[name],
                "keys": rel.keys,
                "description": rel.description,
            }
        return json.dumps(
            {
                "relations": relations,
                "measures": {
                    name: m.model_dump(exclude_defaults=True)
                    for name, m in self.measures.items()
                },
                "instructions": self.instructions,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )


def sql_dialect(dialect: str) -> str | None:
    """Map a target dialect to its SQLGlot parser."""
    return {"datafusion": None, "postgresql": "postgres"}.get(dialect, dialect)


def _add_edge(
    catalog: Catalog,
    name: str,
    source: str,
    target: str,
    source_fields: list[str],
    target_fields: list[str],
    description: str = "",
) -> None:
    if not source_fields or len(source_fields) != len(target_fields):
        raise ValueError(f"Relationship {name} has mismatched join keys")
    for role, a, b, left, right in (
        (name, source, target, source_fields, target_fields),
        (f"reverse_{name}", target, source, target_fields, source_fields),
    ):
        if a not in catalog.relations or b not in catalog.relations:
            raise ValueError(f"Unknown relation in relationship {name}")
        if (
            not set(left) <= catalog.relations[a].fields.keys()
            or not set(right) <= catalog.relations[b].fields.keys()
        ):
            raise ValueError(f"Unknown join column in relationship {name}")
        if any(e.name == role and e.source == a for e in catalog.edges):
            raise ValueError(f"Duplicate relationship {a}.{role}")
        unique = any(set(k) <= set(right) for k in catalog.relations[b].keys if k)
        catalog.edges.append(
            Edge(
                name=role,
                source=a,
                target=b,
                source_fields=left,
                target_fields=right,
                target_unique=unique,
                description=description,
            )
        )


def _table_name(table: exp.Table) -> str:
    return ".".join(part.name for part in table.parts)


@lru_cache(maxsize=128)
def _selected_ddl(text: str, dialect: str, names: tuple[str, ...]) -> str:
    """Render selected CREATEs with just the references between visible tables."""
    definitions = {}
    for stmt in sqlglot.parse(text, read=sql_dialect(dialect)):
        if not isinstance(stmt, exp.Create):
            continue
        name = _table_name(stmt.this.this)
        if name not in names:
            continue
        for ref in list(stmt.find_all(exp.Reference)):
            if _table_name(ref.this.this) in names:
                continue
            owner = ref.find_ancestor(
                exp.ColumnConstraint, exp.Constraint, exp.ForeignKey
            )
            if owner is not None:
                if isinstance(owner.parent, exp.Constraint):
                    owner = owner.parent
                owner.pop()
        definitions[name] = stmt.sql(dialect=sql_dialect(dialect)) + ";"
    return "\n".join(definitions[name] for name in names)


def _ddl(text: str, dialect: str) -> Catalog:
    catalog = Catalog(relations={}, raw_ddl=text, ddl_dialect=dialect)
    edges = []
    for statement in sqlglot.parse(text, read=sql_dialect(dialect)):
        if statement is None:
            continue
        if (
            not isinstance(statement, exp.Create)
            or not isinstance(statement.this, exp.Schema)
            or not isinstance(statement.this.this, exp.Table)
        ):
            raise TypeError(
                "DDL descriptor expects CREATE TABLE statements with column definitions"
            )
        schema = statement.this
        name = _table_name(schema.this)
        if name in catalog.relations:
            raise ValueError(f"Duplicate relation {name}")
        columns = {}
        keys = []
        for column in schema.find_all(exp.ColumnDef):
            null_constraint = column.find(exp.NotNullColumnConstraint)
            columns[column.name] = Column(
                dtype=column.args["kind"].sql(),
                expression=column.this.sql(),
                nullable=null_constraint is None
                or bool(null_constraint.args.get("allow_null")),
            )
            if column.find(exp.PrimaryKeyColumnConstraint, exp.UniqueColumnConstraint):
                keys.append([column.name])
        for pk in schema.find_all(exp.PrimaryKey):
            keys.append([x.name for x in pk.expressions])
        for unique in schema.find_all(exp.UniqueColumnConstraint):
            if isinstance(unique.this, exp.Schema):
                keys.append([x.name for x in unique.this.expressions])
        catalog.relations[name] = Relation(table=name, fields=columns, keys=keys)
        for ref in schema.find_all(exp.Reference):
            target_schema = ref.this
            if not isinstance(target_schema, exp.Schema) or not isinstance(
                target_schema.this, exp.Table
            ):
                raise TypeError(f"Specify target columns in reference from {name}")
            fk = ref.find_ancestor(exp.ForeignKey)
            col = ref.find_ancestor(exp.ColumnDef)
            left = [x.name for x in fk.expressions] if fk else [col.name] if col else []
            target = _table_name(target_schema.this)
            constraint = ref.find_ancestor(exp.Constraint)
            role = (
                constraint.name
                if constraint
                else f"{name}_{'_'.join(left)}_to_{target}"
            )
            edges.append(
                (role, name, target, left, [x.name for x in target_schema.expressions])
            )
    if not catalog.relations:
        raise ValueError("Descriptor has no relations")
    for edge in edges:
        _add_edge(catalog, *edge)
    return catalog


def _description(node: dict[str, Any]) -> str:
    context = node.get("ai_context") or {}
    return " ".join(
        filter(
            None,
            (
                node.get("description"),
                context.get("instructions"),
                ", ".join(context.get("synonyms", [])),
            ),
        )
    )


def _expression(node: dict[str, Any], dialect: str, default: str = "") -> str:
    candidates = node.get("expression", {}).get("dialects", [])
    acceptable = [dialect.upper(), "ANSI_SQL"]
    for target in acceptable:
        for entry in candidates:
            if entry["dialect"].upper() == target:
                return entry["expression"]
    if candidates:
        raise ValueError(f"No {dialect} expression for {node['name']}")
    return default


def _ossie_column(field: dict[str, Any], dialect: str) -> Column:
    dtype = field["datatype"]
    nullable = None
    for extension in field.get("custom_extensions", []):
        if extension.get("vendor_name") == "MYSTIC":
            metadata = json.loads(extension["data"])
            if "sql_type" in metadata:
                dtype = exp.DataType.build(metadata["sql_type"]).sql()
                nullable = metadata["nullable"]
    return Column(
        dtype=dtype,
        expression=_expression(field, dialect, field["name"]),
        nullable=nullable,
        description=_description(field),
        sample_values=(field.get("ai_context") or {}).get("sample_values", []),
    )


def _ossie(data: dict[str, Any], dialect: str) -> Catalog:
    models = data["semantic_model"]
    if len(models) != 1:
        raise ValueError("An Ossie descriptor must select one semantic model")
    spec = models[0]
    catalog = Catalog(relations={}, instructions=_description(spec))
    for dataset in spec["datasets"]:
        name = dataset["name"]
        fields = {f["name"]: _ossie_column(f, dialect) for f in dataset["fields"]}
        if name in catalog.relations or len(fields) != len(dataset["fields"]):
            raise ValueError(f"Duplicate relation or field in {name}")
        # Ossie source names can identify a connector. The exposed relation name
        # is its session binding unless the descriptor explicitly maps it.
        catalog.relations[name] = Relation(
            table=dataset.get("physical_table", name),
            fields=fields,
            keys=[dataset["primary_key"]] if dataset.get("primary_key") else [],
            description=_description(dataset),
        )
    for edge in spec.get("relationships", []):
        _add_edge(
            catalog,
            edge["name"],
            edge["from"],
            edge["to"],
            edge["from_columns"],
            edge["to_columns"],
            _description(edge),
        )
    for metric in spec.get("metrics", []):
        home = metric.get("dataset")
        grain = metric.get("grain", [])
        unsupported_reason = None
        for extension in metric.get("custom_extensions", []):
            if extension["vendor_name"] == "SEMANTIC_DB":
                info = json.loads(extension["data"])
                if info.get("kind") == "metric":
                    home = info["dataset"]
                    grain = [x["field"] for x in info["source_grain"]["keys"]]
                    if info.get("row_filters") or info.get("state"):
                        unsupported_reason = "This measure requires authored row filters or aggregate finalization"
        if home not in catalog.relations:
            raise ValueError(f"Metric {metric['name']} requires a home dataset")
        relation = catalog.relations[home]
        grain = grain or next(iter(relation.keys), [])
        if not grain or not set(grain) <= relation.fields.keys():
            raise ValueError(f"Invalid grain for {metric['name']}")
        catalog.measures[metric["name"]] = Measure(
            relation=home,
            grain=grain,
            expression=_expression(metric, dialect),
            description=_description(metric),
            unsupported_reason=unsupported_reason,
        )
    return catalog


def load_catalog(
    path: Path, *, relationships: Path | None = None, dialect: str = "datafusion"
) -> Catalog:
    """Load a CREATE TABLE or Ossie descriptor with optional relationship declarations."""
    text = path.read_text()
    try:
        catalog = (
            _ddl(text, dialect)
            if path.suffix.lower() == ".sql"
            else _ossie(yaml.safe_load(text), dialect)
        )
        if relationships:
            extra = yaml.safe_load(relationships.read_text())["relationships"]
            for edge in extra:
                _add_edge(
                    catalog,
                    edge["name"],
                    edge["from"],
                    edge["to"],
                    edge["from_columns"],
                    edge["to_columns"],
                    _description(edge),
                )
            catalog.extra_edges = extra
        return catalog
    except (
        KeyError,
        TypeError,
        IndexError,
        yaml.YAMLError,
        SqlglotError,
    ) as exc:
        raise ValueError(f"Invalid descriptor {path.name}: {exc}") from exc
