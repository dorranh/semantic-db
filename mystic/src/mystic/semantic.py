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

    source: str | None = Field(default=None, alias="from")
    relationship: str
    alias: str = Field(alias="as")
    kind: Literal["inner", "left"] = "inner"
    on: list[Predicate] = Field(default_factory=list)


class NamedMeasure(_Node):
    """Apply an authored measure to a bound occurrence of its home relation."""

    measure: str
    occurrence: str
    alias: str = Field(alias="as")


type _ValueFormat = Literal["native", "number", "minutes_seconds"]
type _Literal = str | int | float | bool


class Predicate(_Node):
    """Compare one field to a literal, a set of values, or a missing-value test."""

    field: str
    op: Literal[
        "eq",
        "ne",
        "lt",
        "le",
        "gt",
        "ge",
        "in",
        "is_null",
        "is_not_null",
        "is_blank",
        "is_not_blank",
    ]
    value: _Literal | list[_Literal] | None = None
    other_field: str | None = None
    value_as: _ValueFormat = "native"


class Concat(_Node):
    """Join projected text components into one output, in field order."""

    concat: Annotated[list[str], Field(min_length=1)]
    separator: str = " "
    alias: str = Field(alias="as")


class Metric(_Node):
    """Aggregate over rows matching optional local predicates."""

    aggregate: Literal["sum", "avg", "min", "max", "count", "count_distinct"]
    field: str | None = None
    value_as: _ValueFormat = "native"
    where: list[Predicate] = Field(default_factory=list)


class Aggregate(Metric):
    """Project an aggregate under an output alias."""

    alias: str = Field(alias="as")


class Ratio(_Node):
    """Compare two named metrics over the same group of rows."""

    ratio: Literal["fraction", "percentage", "percentage_change"]
    numerator: str
    denominator: str
    decimals: Annotated[int, Field(ge=0, le=12)] | None = None
    alias: str = Field(alias="as")


class Ordering(_Node):
    """Sort by a bound field, grouping key or aggregate output alias."""

    field: str
    direction: Literal["asc", "desc"] = "asc"
    value_as: _ValueFormat = "native"


class Rank(Ordering):
    """Select a rank cutoff or a single ordinal position within each partition."""

    nth: Annotated[int, Field(ge=1)] | None = None
    method: Literal["rank", "dense_rank", "row_number"] = "rank"
    tie_break_by: list[Ordering] = Field(default_factory=list)
    per: list[str] = Field(default_factory=list)
    top: Annotated[int, Field(ge=1)] = 1


class Match(_Node):
    """Keep outer rows whose keys occur in an independently scoped query."""

    fields: Annotated[list[str], Field(min_length=1)]
    query: QueryPlan
    exclude: bool = False


class QueryPlan(_Node):
    """Serialized v1 semantic query over declared catalog relations."""

    version: Literal[1] = 1
    root: str = Field(alias="from")
    joins: list[str | Join] = Field(default_factory=list)
    select: Annotated[
        list[str | Aggregate | NamedMeasure | Ratio | Concat], Field(min_length=1)
    ]
    where: list[Predicate] = Field(default_factory=list)
    distinct: bool = False
    matches: list[Match] = Field(default_factory=list)
    metrics: dict[str, Metric] = Field(default_factory=dict)
    having: list[Predicate] = Field(default_factory=list)
    rank: Rank | None = None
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
        self.metrics: dict[str, tuple[str, str]] = {}
        self.grouped = bool(plan.group_by or plan.metrics) or any(
            isinstance(i, (Metric, NamedMeasure, Ratio)) for i in plan.select
        )

    def field(self, ref: str) -> tuple[str, Column]:
        occurrence, _, name = ref.rpartition(".")
        if occurrence not in self.bindings:
            raise ValueError(f"Unknown relation occurrence in {ref}")
        field = self.catalog.relations[self.bindings[occurrence]].fields.get(name)
        if field is None:
            raise ValueError(f"Unknown field {ref}")
        return _bound_expression(field.expression, occurrence), field

    def join(self, join: str | Join) -> None:
        # A relation name abbreviates exactly one declared traversal. Keep all
        # bound occurrences as candidates, including repeated roles of a table.
        sources = self.bindings
        if isinstance(join, Join) and join.source is not None:
            if join.source not in sources:
                raise ValueError(f"Unbound join source {join.source}")
            sources = {join.source: sources[join.source]}
        candidates = [
            (occurrence, edge)
            for occurrence, relation in sources.items()
            for edge in self.catalog.edges
            if edge.source == relation
            and (
                edge.target == join
                if isinstance(join, str)
                else edge.name == join.relationship
            )
        ]
        if not candidates:
            raise UnsupportedPath(f"No declared relationship for join {join}")
        if len(candidates) > 1:
            raise UnsupportedPath(
                f"Ambiguous join {join}; specify source and relationship"
            )
        source, edge = candidates[0]
        alias = join if isinstance(join, str) else join.alias
        kind = "inner" if isinstance(join, str) else join.kind
        if not alias or alias in self.bindings:
            raise ValueError(f"Duplicate or empty join alias {alias}")
        self.bindings[alias] = edge.target
        self.graph[source].append((alias, edge.target_unique))
        source_unique = any(
            set(k) <= set(edge.source_fields)
            for k in self.catalog.relations[edge.source].keys
            if k
        )
        self.graph[alias] = [(source, source_unique)]
        sql = self._join_sql(source, alias, kind, edge)
        if isinstance(join, Join) and join.on:
            sql += " AND " + " AND ".join(self.predicate(p) for p in join.on)
        self.joins.append(sql)

    def _join_sql(
        self, source: str, alias: str, kind: Literal["inner", "left"], edge: Edge
    ) -> str:
        conditions = []
        for lkey, rkey in zip(edge.source_fields, edge.target_fields, strict=True):
            left, _ = self.field(f"{source}.{lkey}")
            right, _ = self.field(f"{alias}.{rkey}")
            conditions.append(f"{left} = {right}")
        target = _table(self.catalog.relations[edge.target].table)
        return f"{kind.upper()} JOIN {target} AS {_quote(alias)} ON " + " AND ".join(
            conditions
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

    @staticmethod
    def _convert(field: str, dtype: str, value_as: _ValueFormat) -> str:
        if value_as == "native":
            return field
        if value_as == "number":
            return f"TRY_CAST({field} AS DOUBLE)"
        if _type_family(dtype) != "text":
            raise ValueError("minutes_seconds requires a duration string")
        minutes = f"TRY_CAST(SPLIT_PART({field}, ':', 1) AS BIGINT)"
        seconds = f"TRY_CAST(SPLIT_PART({field}, ':', 2) AS DECIMAL(24,9))"
        return (
            f"CASE WHEN REGEXP_LIKE({field}, '^[0-9]+:[0-5][0-9]([.][0-9]+)?$') "
            f"THEN CAST({minutes} AS DECIMAL(24,0)) * 60 + {seconds} END"
        )

    def _aggregate(self, item: Metric) -> tuple[str, str]:
        dtype = "BIGINT"
        if item.field is None:
            if item.aggregate != "count" or item.value_as != "native":
                raise ValueError(f"{item.aggregate} requires a field")
            expression = "COUNT(*)"
        else:
            field, col = self.field(item.field)
            field = self._convert(field, col.dtype, item.value_as)
            dtype = col.dtype if item.value_as == "native" else "DOUBLE"
            if item.aggregate in {"sum", "avg"} and _type_family(dtype) != "number":
                raise ValueError(f"{item.aggregate} requires a numeric field")
            if item.aggregate == "count_distinct":
                expression = f"COUNT(DISTINCT {field})"
            else:
                expression = f"{item.aggregate.upper()}({field})"
            if item.aggregate in {"count", "count_distinct"}:
                dtype = "BIGINT"
        if item.where:
            filters = " AND ".join(self.predicate(p) for p in item.where)
            expression += f" FILTER (WHERE {filters})"
        return expression, dtype

    def _ratio(self, item: Ratio) -> str:
        operands = []
        for name in (item.numerator, item.denominator):
            if (
                name not in self.metrics
                or _type_family(self.metrics[name][1]) != "number"
            ):
                raise ValueError(f"Ratio requires a numeric metric: {name}")
            expression, _ = self.metrics[name]
            dtype = "DOUBLE" if item.decimals is None else "DECIMAL(38,12)"
            operands.append(f"CAST({expression} AS {dtype})")
        numerator, denominator = operands
        if item.ratio == "percentage_change":
            numerator = f"({numerator} - {denominator})"
        if item.ratio != "fraction":
            numerator = f"100 * {numerator}"
        result = f"{numerator} / NULLIF({denominator}, 0)"
        return result if item.decimals is None else f"ROUND({result}, {item.decimals})"

    def predicate(self, pred: Predicate) -> str:
        field, col = self.field(pred.field)
        other = None
        if pred.other_field is not None:
            expr, other_col = self.field(pred.other_field)
            other = expr, other_col.dtype
        return self._comparison(pred, field, col.dtype, other)

    @staticmethod
    def _comparison(
        pred: Predicate, field: str, dtype: str, other: tuple[str, str] | None = None
    ) -> str:
        if pred.value_as != "native":
            field = _Compiler._convert(field, dtype, pred.value_as)
            dtype = "DOUBLE"
        ops = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
        if pred.other_field is not None:
            if other is None or pred.value is not None or pred.op not in ops:
                raise ValueError(
                    "Field comparisons require two fields and a comparison operator"
                )
            rhs, rhs_type = other
            if pred.value_as != "native":
                rhs = _Compiler._convert(rhs, rhs_type, pred.value_as)
                rhs_type = "DOUBLE"
            if _type_family(rhs_type) != _type_family(dtype):
                raise ValueError("Comparison fields have incompatible types")
            return f"{field} {ops[pred.op]} {rhs}"
        if pred.op in {"is_null", "is_not_null", "is_blank", "is_not_blank"}:
            if pred.value is not None:
                raise ValueError("Missing-value predicates take no literal")
            if pred.op in {"is_blank", "is_not_blank"}:
                if _type_family(dtype) != "text":
                    raise ValueError("Blank predicates require a text field")
                blank = rf"COALESCE(REGEXP_LIKE({field}, '^\s*$'), TRUE)"
                return blank if pred.op == "is_blank" else f"NOT {blank}"
            return field + (" IS NULL" if pred.op == "is_null" else " IS NOT NULL")
        if pred.op == "in":
            if not isinstance(pred.value, list) or not pred.value:
                raise ValueError("IN requires a nonempty list of literals")
            values = pred.value
        else:
            if pred.value is None or isinstance(pred.value, list):
                raise ValueError(f"{pred.op} requires a single non-null literal")
            values = [pred.value]
        family = _type_family(dtype)
        for value in values:
            if isinstance(value, bool):
                actual = "bool"
            elif isinstance(value, str):
                actual = "text"
            else:
                actual = "number"
            if actual != family:
                raise ValueError(f"Literal type does not match {pred.field}")
        literals = ", ".join(exp.convert(value).sql() for value in values)
        if pred.op == "in":
            return f"{field} IN ({literals})"
        return f"{field} {ops[pred.op]} {literals}"

    def _match(self, match: Match) -> str:
        if len(match.fields) != len(match.query.select):
            raise ValueError(
                "Match keys and subquery projection must have equal length"
            )
        sub = _Compiler(match.query, self.catalog)
        query = sub.build().removesuffix(";")
        alias = "_match"
        while alias in self.bindings:
            alias += "_"
        keys = []
        conditions = []
        for index, (outer, inner) in enumerate(
            zip(match.fields, match.query.select, strict=True)
        ):
            if not isinstance(inner, str) or inner in sub.metrics:
                raise ValueError("A match subquery must select bound key fields")
            left, col = self.field(outer)
            _, other_col = sub.field(inner)
            if _type_family(col.dtype) != _type_family(other_col.dtype):
                raise ValueError(f"Incompatible match keys {outer} and {inner}")
            key = f"k{index}"
            keys.append(key)
            conditions.append(f"{left} = {_quote(alias)}.{key}")
        source = f"({query}) AS {_quote(alias)}({', '.join(keys)})"
        exists = "NOT EXISTS" if match.exclude else "EXISTS"
        return f"{exists} (SELECT 1 FROM {source} WHERE {' AND '.join(conditions)})"

    def _group_value(self, ref: str, context: str = "field") -> tuple[str, str]:
        if ref in self.metrics:
            return self.metrics[ref]
        if self.grouped and ref not in self.plan.group_by:
            raise ValueError(f"Ungrouped {context} {ref}")
        field, col = self.field(ref)
        return field, col.dtype

    def _projection(self) -> tuple[list[str], dict[str, str]]:
        expressions = []
        outputs: dict[str, str] = {}
        for item in self.plan.select:
            if isinstance(item, str):
                value, _ = self._group_value(item)
                if item in self.metrics:
                    value += f" AS {_quote(item)}"
                expressions.append(value)
                outputs[item] = _quote(item) if item in self.metrics else value
            else:
                if (
                    not item.alias
                    or item.alias in outputs
                    or item.alias in self.metrics
                ):
                    raise ValueError(f"Duplicate or empty output alias {item.alias}")
                if isinstance(item, NamedMeasure):
                    value = self._measure(item)
                elif isinstance(item, Concat):
                    fields = []
                    for ref in item.concat:
                        expr, dtype = self._group_value(ref)
                        if _type_family(dtype) != "text":
                            raise ValueError(
                                f"Concatenation requires a text field: {ref}"
                            )
                        fields.append(expr)
                    separator = exp.convert(item.separator).sql()
                    value = f"CONCAT_WS({separator}, {', '.join(fields)})"
                elif isinstance(item, Ratio):
                    value = self._ratio(item)
                else:
                    value, _ = self._aggregate(item)
                expressions.append(f"{value} AS {_quote(item.alias)}")
                outputs[item.alias] = _quote(item.alias)
        return expressions, outputs

    def _rank(self, rank: Rank) -> str:
        field, dtype = self._group_value(rank.field)
        field = self._convert(field, dtype, rank.value_as)
        partition = ""
        if rank.per:
            partition = (
                "PARTITION BY "
                + ", ".join(self._group_value(f)[0] for f in rank.per)
                + " "
            )
        ordering = [f"{field} {rank.direction.upper()} NULLS LAST"]
        for term in rank.tie_break_by:
            expr, term_dtype = self._group_value(term.field)
            expr = self._convert(expr, term_dtype, term.value_as)
            ordering.append(f"{expr} {term.direction.upper()} NULLS LAST")
        if rank.nth is not None and rank.top != 1:
            raise ValueError("Specify either nth or top for rank")
        cutoff = f"= {rank.nth}" if rank.nth is not None else f"<= {rank.top}"
        window = f"{partition}ORDER BY {', '.join(ordering)}"
        return f"QUALIFY {field} IS NOT NULL AND {rank.method.upper()}() OVER ({window}) {cutoff}"

    def build(self) -> str:
        plan = self.plan
        home = self.catalog.relations.get(plan.root)
        if home is None:
            raise ValueError(f"Unknown root {plan.root}")
        for join in plan.joins:
            self.join(join)
        for name, spec in plan.metrics.items():
            if not name or "." in name:
                raise ValueError(f"Expected an unqualified metric name: {name!r}")
            self.metrics[name] = self._aggregate(spec)
        expressions, outputs = self._projection()
        parts = [
            ("SELECT DISTINCT " if plan.distinct else "SELECT ")
            + ", ".join(expressions),
            f"FROM {_table(home.table)} AS {_quote(plan.root)}",
            *self.joins,
        ]
        conditions = [self.predicate(p) for p in plan.where]
        conditions.extend(self._match(match) for match in plan.matches)
        if conditions:
            parts.append("WHERE " + " AND ".join(conditions))
        if plan.group_by:
            parts.append(
                "GROUP BY " + ", ".join(self.field(f)[0] for f in plan.group_by)
            )
        if plan.having:
            conditions = []
            for predicate in plan.having:
                if predicate.field not in self.metrics:
                    raise ValueError(
                        f"HAVING requires a named metric: {predicate.field}"
                    )
                other_metric = (
                    self.metrics.get(predicate.other_field)
                    if predicate.other_field is not None
                    else None
                )
                conditions.append(
                    self._comparison(
                        predicate, *self.metrics[predicate.field], other_metric
                    )
                )
            parts.append("HAVING " + " AND ".join(conditions))
        if plan.rank:
            parts.append(self._rank(plan.rank))
        if plan.order_by:
            order = []
            for term in plan.order_by:
                expression = outputs.get(term.field)
                if expression is None or term.value_as != "native":
                    expression, dtype = self._group_value(term.field, "order field")
                    expression = self._convert(expression, dtype, term.value_as)
                order.append(f"{expression} {term.direction.upper()}")
            parts.append("ORDER BY " + ", ".join(order))
        if plan.limit is not None:
            parts.append(f"LIMIT {plan.limit}")
        return "\n".join(parts) + ";"


def compile_query(plan: QueryPlan, catalog: Catalog) -> str:
    """Validate a v1 plan and compile it to a single DataFusion SELECT."""
    return _Compiler(plan, catalog).build()
