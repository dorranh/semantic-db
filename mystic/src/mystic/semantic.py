"""Typed semantic plan and deterministic DataFusion compiler."""

from __future__ import annotations

import re
from collections import deque
from typing import Annotated, Literal

import sqlglot
from pydantic import BaseModel, ConfigDict, Field
from sqlglot import exp

from mystic.catalog import Catalog, Column, Edge


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Join(_Node):
    """Traverse one named catalog relationship from a bound occurrence."""

    source: str = Field(alias="from")
    relationship: str
    alias: str = Field(alias="as")
    kind: Literal["inner", "left"]


class Aggregate(_Node):
    """Aggregate a logical field or count joined rows."""

    aggregate: Literal["sum", "avg", "min", "max", "count"]
    field: str | None = None
    alias: str = Field(alias="as")


class NamedMeasure(_Node):
    """Apply an authored measure to a bound occurrence of its home relation."""

    measure: str
    occurrence: str
    alias: str = Field(alias="as")


class Predicate(_Node):
    """Compare a bound field to a typed literal, or test it for null."""

    field: str
    op: Literal["eq", "ne", "lt", "le", "gt", "ge", "is_null", "is_not_null"]
    value: str | int | float | bool | None = None


class Ordering(_Node):
    """Sort by a bound field, grouping key or aggregate output alias."""

    field: str
    direction: Literal["asc", "desc"] = "asc"


class QueryPlan(_Node):
    """Serialized v1 semantic query over declared catalog relations."""

    version: Literal[1] = 1
    root: str = Field(alias="from")
    joins: list[Join] = Field(default_factory=list)
    select: Annotated[list[str | Aggregate | NamedMeasure], Field(min_length=1)]
    where: list[Predicate] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    order_by: list[Ordering] = Field(default_factory=list)
    limit: Annotated[int, Field(ge=0)] | None = None


class UnsupportedPath(ValueError):
    """The catalog cannot certify a requested join or measure."""


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table(name: str) -> str:
    return ".".join(_quote(part) for part in name.split("."))


def _bound_expression(expression: str, alias: str) -> str:
    node = sqlglot.parse_one(expression)
    for col in node.find_all(exp.Column):
        col.set("table", exp.to_identifier(alias, quoted=True))
        col.set("this", exp.to_identifier(col.name, quoted=True))
    return node.sql()


def _type_family(dtype: str) -> str:
    if re.search("INT|FLOAT|DOUBLE|NUMERIC|DECIMAL|REAL", dtype.upper()):
        return "number"
    if "BOOL" in dtype.upper():
        return "bool"
    return "text"


class _Compiler:
    def __init__(self, plan: QueryPlan, catalog: Catalog) -> None:
        self.plan = plan
        self.catalog = catalog
        self.bindings = {plan.root: plan.root}
        self.graph: dict[str, list[tuple[str, bool]]] = {plan.root: []}
        self.joins: list[str] = []

    def field(self, ref: str) -> tuple[str, Column]:
        occurrence, _, name = ref.rpartition(".")
        if occurrence not in self.bindings:
            raise ValueError(f"Unknown relation occurrence in {ref}")
        field = self.catalog.relations[self.bindings[occurrence]].fields.get(name)
        if field is None:
            raise ValueError(f"Unknown field {ref}")
        return _bound_expression(field.expression, occurrence), field

    def join(self, join: Join) -> None:
        source = self.bindings.get(join.source)
        if source is None or join.alias in self.bindings or not join.alias:
            raise ValueError(f"Invalid source or alias in join {join.alias}")
        edge = next(
            (
                e
                for e in self.catalog.edges
                if (e.source, e.name) == (source, join.relationship)
            ),
            None,
        )
        if edge is None:
            raise UnsupportedPath(
                f"Undeclared relationship {source}.{join.relationship}"
            )
        self.bindings[join.alias] = edge.target
        self.graph[join.source].append((join.alias, edge.target_unique))
        source_unique = any(
            set(k) <= set(edge.source_fields)
            for k in self.catalog.relations[edge.source].keys
            if k
        )
        self.graph[join.alias] = [(join.source, source_unique)]
        self.joins.append(self._join_sql(join, edge))

    def _join_sql(self, join: Join, edge: Edge) -> str:
        conditions = []
        for lkey, rkey in zip(edge.source_fields, edge.target_fields, strict=True):
            left, _ = self.field(f"{join.source}.{lkey}")
            right, _ = self.field(f"{join.alias}.{rkey}")
            conditions.append(f"{left} = {right}")
        target = _table(self.catalog.relations[edge.target].table)
        return (
            f"{join.kind.upper()} JOIN {target} AS {_quote(join.alias)} ON "
            + " AND ".join(conditions)
        )

    def _measure(self, item: NamedMeasure) -> str:
        metric = self.catalog.measures.get(item.measure)
        if metric is None or self.bindings.get(item.occurrence) != metric.relation:
            raise ValueError(f"Unknown measure {item.measure} on {item.occurrence}")
        if metric.unsupported_reason:
            raise UnsupportedPath(f"{item.measure}: {metric.unsupported_reason}")
        home = self.catalog.relations[metric.relation]
        if not any(set(k) <= set(metric.grain) for k in home.keys if k):
            raise UnsupportedPath(f"Cannot establish grain of {item.measure}")
        todo = deque([(item.occurrence, "")])
        while todo:
            node, parent = todo.popleft()
            for other, unique in self.graph[node]:
                if other == parent:
                    continue
                if not unique:
                    raise UnsupportedPath(
                        f"Join to {other} can multiply {item.measure}"
                    )
                todo.append((other, node))
        expr = sqlglot.parse_one(metric.expression)
        if isinstance(expr, exp.Count) and isinstance(expr.this, exp.Star):
            # Count matching entities even when a LEFT JOIN introduces null rows.
            return f"COUNT({self.field(f'{item.occurrence}.{metric.grain[0]}')[0]})"
        return _bound_expression(metric.expression, item.occurrence)

    def _aggregate(self, item: Aggregate) -> str:
        if item.field is None:
            if item.aggregate != "count":
                raise ValueError(f"{item.aggregate} requires a field")
            return "COUNT(*)"
        field, col = self.field(item.field)
        if item.aggregate in {"sum", "avg"} and _type_family(col.dtype) != "number":
            raise ValueError(f"{item.aggregate} requires a numeric field")
        return f"{item.aggregate.upper()}({field})"

    def predicate(self, pred: Predicate) -> str:
        field, col = self.field(pred.field)
        if pred.op in {"is_null", "is_not_null"}:
            if pred.value is not None:
                raise ValueError("Null predicates take no literal")
            return f"{field} IS " + ("NOT NULL" if pred.op == "is_not_null" else "NULL")
        value = pred.value
        if value is None:
            raise ValueError("Use a null predicate for null comparisons")
        family = (
            "bool"
            if isinstance(value, bool)
            else "number"
            if isinstance(value, (int, float))
            else "text"
        )
        if family != _type_family(col.dtype):
            raise ValueError(f"Literal type does not match {pred.field}")
        op = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[
            pred.op
        ]
        return f"{field} {op} {exp.convert(value).sql()}"

    def build(self) -> str:
        plan = self.plan
        home = self.catalog.relations.get(plan.root)
        if home is None:
            raise ValueError(f"Unknown root {plan.root}")
        for join in plan.joins:
            self.join(join)
        expressions = []
        outputs: dict[str, str] = {}
        grouped = bool(plan.group_by) or any(
            not isinstance(i, str) for i in plan.select
        )
        for item in plan.select:
            if isinstance(item, str):
                if grouped and item not in plan.group_by:
                    raise ValueError(f"Ungrouped field {item}")
                value, _ = self.field(item)
                expressions.append(value)
                outputs[item] = value
            else:
                if not item.alias or item.alias in outputs:
                    raise ValueError(f"Duplicate or empty output alias {item.alias}")
                value = (
                    self._measure(item)
                    if isinstance(item, NamedMeasure)
                    else self._aggregate(item)
                )
                expressions.append(f"{value} AS {_quote(item.alias)}")
                outputs[item.alias] = _quote(item.alias)
        parts = [
            "SELECT " + ", ".join(expressions),
            f"FROM {_table(home.table)} AS {_quote(plan.root)}",
            *self.joins,
        ]
        if plan.where:
            parts.append("WHERE " + " AND ".join(self.predicate(p) for p in plan.where))
        if plan.group_by:
            parts.append(
                "GROUP BY " + ", ".join(self.field(f)[0] for f in plan.group_by)
            )
        if plan.order_by:
            order = []
            for term in plan.order_by:
                expression = outputs.get(term.field)
                if expression is None:
                    if grouped and term.field not in plan.group_by:
                        raise ValueError(f"Ungrouped order field {term.field}")
                    expression, _ = self.field(term.field)
                order.append(f"{expression} {term.direction.upper()}")
            parts.append("ORDER BY " + ", ".join(order))
        if plan.limit is not None:
            parts.append(f"LIMIT {plan.limit}")
        return "\n".join(parts) + ";"


def compile_query(plan: QueryPlan, catalog: Catalog) -> str:
    """Validate a v1 plan and compile it to a single DataFusion SELECT."""
    return _Compiler(plan, catalog).build()
