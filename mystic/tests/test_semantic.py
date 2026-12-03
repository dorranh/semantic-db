"""Execute semantic join plans against role-distinguishing data."""

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from datafusion import SessionContext
from hypothesis import given
from hypothesis import strategies as st

from mystic.catalog import Catalog, load_catalog
from mystic.semantic import QueryPlan, UnsupportedPath, compile_query

DDL = """
CREATE TABLE customers(id INT PRIMARY KEY, name TEXT, parent INT,
 CONSTRAINT parent_customer FOREIGN KEY(parent) REFERENCES customers(id));
CREATE TABLE orders(id INT PRIMARY KEY, billing INT, shipping INT, amount INT,
 CONSTRAINT payer FOREIGN KEY(billing) REFERENCES customers(id),
 CONSTRAINT recipient FOREIGN KEY(shipping) REFERENCES customers(id));
CREATE TABLE items(oid INT, line INT, amount INT, PRIMARY KEY(oid,line),
 CONSTRAINT item_order FOREIGN KEY(oid) REFERENCES orders(id));
CREATE TABLE refunds(oid INT, line INT, amount INT,
 CONSTRAINT refunded_item FOREIGN KEY(oid,line) REFERENCES items(oid,line));
"""


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    path = tmp_path / "schema.sql"
    path.write_text(DDL)
    return load_catalog(path)


@pytest.fixture
def engine() -> SessionContext:
    ctx = SessionContext()
    for name, columns in {
        "customers": {"id": [1, 2], "name": ["A", "B"], "parent": [None, 1]},
        "orders": {
            "id": [10, 11],
            "billing": [1, 2],
            "shipping": [2, None],
            "amount": [100, 20],
        },
        "items": {"oid": [10, 10, 11], "line": [1, 2, 1], "amount": [40, 60, 20]},
        "refunds": {"oid": [10], "line": [2], "amount": [-5]},
    }.items():
        ctx.register_record_batches(name, [pa.table(columns).to_batches()])
    return ctx


def rows(ctx: SessionContext, catalog: Catalog, plan: dict[str, Any]) -> list[tuple]:
    sql = compile_query(QueryPlan.model_validate(plan), catalog)
    table = ctx.sql(sql).to_arrow_table()
    return list(zip(*(col.to_pylist() for col in table.columns)))


def test_roles_left_and_inner(catalog: Catalog, engine: SessionContext) -> None:
    joins = [
        {"from": "orders", "relationship": "payer", "as": "b", "kind": "inner"},
        {"from": "orders", "relationship": "recipient", "as": "s", "kind": "left"},
    ]
    query = {
        "from": "orders",
        "joins": joins,
        "select": ["orders.id", "b.name", "s.name"],
        "order_by": [{"field": "orders.id"}],
    }
    assert rows(engine, catalog, query) == [(10, "A", "B"), (11, "B", None)]
    joins[1]["kind"] = "inner"
    assert rows(engine, catalog, query) == [(10, "A", "B")]


def test_composite_self_reverse_and_multihop(
    catalog: Catalog, engine: SessionContext
) -> None:
    plan = {
        "from": "refunds",
        "joins": [
            {
                "from": "refunds",
                "relationship": "refunded_item",
                "as": "i",
                "kind": "inner",
            },
            {"from": "i", "relationship": "item_order", "as": "o", "kind": "inner"},
            {"from": "o", "relationship": "recipient", "as": "c", "kind": "inner"},
            {
                "from": "c",
                "relationship": "parent_customer",
                "as": "p",
                "kind": "inner",
            },
            {
                "from": "p",
                "relationship": "reverse_payer",
                "as": "other",
                "kind": "inner",
            },
        ],
        "select": ["i.amount", "c.name", "p.name", "other.id"],
    }
    assert rows(engine, catalog, plan) == [(60, "B", "A", 10)]


def test_group_order_filter(catalog: Catalog, engine: SessionContext) -> None:
    assert rows(
        engine,
        catalog,
        {
            "from": "items",
            "select": [
                "items.oid",
                {"aggregate": "sum", "field": "items.amount", "as": "subtotal"},
            ],
            "group_by": ["items.oid"],
            "where": [{"field": "items.amount", "op": "ge", "value": 20}],
            "order_by": [{"field": "subtotal", "direction": "desc"}],
            "limit": 1,
        },
    ) == [(10, 100)]


def test_order_by_unprojected_field(catalog: Catalog, engine: SessionContext) -> None:
    plan = {
        "from": "orders",
        "select": ["orders.id"],
        "order_by": [{"field": "orders.amount", "direction": "desc"}],
        "limit": 1,
    }
    assert rows(engine, catalog, plan) == [(10,)]


def test_order_by_unprojected_group_key(
    catalog: Catalog, engine: SessionContext
) -> None:
    plan = {
        "from": "items",
        "select": [{"aggregate": "sum", "field": "items.amount", "as": "total"}],
        "group_by": ["items.oid"],
        "order_by": [{"field": "items.oid", "direction": "desc"}],
    }
    assert rows(engine, catalog, plan) == [(20,), (100,)]
    with pytest.raises(ValueError, match="Ungrouped order field"):
        rows(engine, catalog, {**plan, "order_by": [{"field": "items.amount"}]})


def test_metric_fanout_and_unknown_path(
    catalog: Catalog, engine: SessionContext
) -> None:
    from mystic.catalog import Measure

    catalog.measures["revenue"] = Measure(
        relation="orders", grain=["id"], expression="SUM(amount)"
    )
    plan = {
        "from": "orders",
        "select": [{"measure": "revenue", "occurrence": "orders", "as": "total"}],
    }
    assert rows(engine, catalog, plan) == [(120,)]
    for role in ["reverse_item_order", "unknown"]:
        fanout = {
            **plan,
            "joins": [
                {"from": "orders", "relationship": role, "as": "i", "kind": "inner"}
            ],
        }
        with pytest.raises(UnsupportedPath):
            rows(engine, catalog, fanout)


def test_sidecar_declares_missing_relationship(tmp_path: Path) -> None:
    path = tmp_path / "schema.sql"
    path.write_text("CREATE TABLE a(id INT); CREATE TABLE b(id INT PRIMARY KEY);")
    sidecar = tmp_path / "edges.json"
    sidecar.write_text(
        json.dumps(
            {
                "relationships": [
                    {
                        "name": "matched",
                        "from": "a",
                        "to": "b",
                        "from_columns": ["id"],
                        "to_columns": ["id"],
                    }
                ]
            }
        )
    )
    catalog = load_catalog(path, relationships=sidecar)
    assert [e.name for e in catalog.edges] == ["matched", "reverse_matched"]
    assert "matched" not in catalog.subset(["a"]).render(direct=True)
    assert "matched" in catalog.subset(["a", "b"]).render(direct=True)


@given(st.text(alphabet="abc _'\n", max_size=25))
def test_filter_literal_round_trip(value: str) -> None:
    from mystic.catalog import Column, Relation

    catalog = Catalog(
        relations={
            "t": Relation(table="t", fields={"v": Column(dtype="text", expression="v")})
        }
    )
    ctx = SessionContext()
    ctx.register_record_batches(
        "t", [pa.table({"v": [value, value + "x"]}).to_batches()]
    )
    assert rows(
        ctx,
        catalog,
        {
            "from": "t",
            "select": ["t.v"],
            "where": [{"field": "t.v", "op": "eq", "value": value}],
        },
    ) == [(value,)]


def test_metric_with_authored_finalization_requires_support() -> None:
    root = Path(__file__).resolve().parents[1]
    catalog = load_catalog(root / "eval/profiles/commerce-v1/model.ossie.json")
    plan = QueryPlan.model_validate(
        {
            "from": "orders",
            "select": [
                {
                    "measure": "average_completed_order_minor",
                    "occurrence": "orders",
                    "as": "avg",
                }
            ],
        }
    )
    with pytest.raises(UnsupportedPath, match="finalization"):
        compile_query(plan, catalog)


def test_filtered_metrics_and_ratio(catalog: Catalog, engine: SessionContext) -> None:
    from decimal import Decimal

    plan = {
        "from": "items",
        "metrics": {
            "large": {
                "aggregate": "count",
                "where": [{"field": "items.amount", "op": "gt", "value": 20}],
            },
            "total": {"aggregate": "count"},
        },
        "select": [
            {
                "ratio": "percentage",
                "numerator": "large",
                "denominator": "total",
                "decimals": 2,
                "as": "share",
            },
            {
                "ratio": "percentage_change",
                "numerator": "large",
                "denominator": "total",
                "decimals": 2,
                "as": "change",
            },
        ],
    }
    assert rows(engine, catalog, plan) == [(Decimal("66.67"), Decimal("-33.33"))]
    assert rows(
        engine,
        catalog,
        {**plan, "where": [{"field": "items.amount", "op": "lt", "value": 0}]},
    ) == [(None, None)]


def test_group_filter_and_order_by_hidden_metric(
    catalog: Catalog, engine: SessionContext
) -> None:
    plan = {
        "from": "items",
        "select": ["items.oid"],
        "group_by": ["items.oid"],
        "metrics": {"lines": {"aggregate": "count_distinct", "field": "items.line"}},
        "order_by": [{"field": "lines"}],
    }
    assert rows(engine, catalog, plan) == [(11,), (10,)]
    assert rows(
        engine,
        catalog,
        {**plan, "having": [{"field": "lines", "op": "ge", "value": 2}]},
    ) == [(10,)]
    with pytest.raises(ValueError, match="numeric metric"):
        rows(
            engine,
            catalog,
            {
                **plan,
                "select": [
                    {
                        "ratio": "fraction",
                        "numerator": "items.oid",
                        "denominator": "lines",
                        "as": "share",
                    }
                ],
            },
        )


def test_duration_rank_keeps_ties_per_partition(tmp_path: Path) -> None:
    path = tmp_path / "times.sql"
    path.write_text("CREATE TABLE times(id INT, category INT, duration TEXT)")
    catalog = load_catalog(path)
    engine = SessionContext()
    engine.register_record_batches(
        "times",
        [
            pa.table(
                {
                    "id": list(range(9)),
                    "category": [1, 1, 1, 1, 1, 1, 2, 3, 3],
                    "duration": [
                        "10:00.0",
                        "2:00.0",
                        None,
                        "",
                        "02:00.000",
                        "bad",
                        "0:15",
                        "9:99",
                        None,
                    ],
                }
            ).to_batches()
        ],
    )
    assert rows(
        engine,
        catalog,
        {
            "from": "times",
            "select": ["times.id", "times.duration"],
            "rank": {
                "field": "times.duration",
                "value_as": "minutes_seconds",
                "per": ["times.category"],
            },
            "order_by": [{"field": "times.id"}],
        },
    ) == [(1, "2:00.0"), (4, "02:00.000"), (6, "0:15")]


def test_join_shorthand_requires_one_bound_path(
    catalog: Catalog, engine: SessionContext
) -> None:
    assert rows(
        engine,
        catalog,
        {"from": "refunds", "joins": ["items", "orders"], "select": ["orders.id"]},
    ) == [(10,)]
    query = {"from": "orders", "select": ["orders.id"]}
    with pytest.raises(UnsupportedPath, match="Ambiguous"):
        rows(engine, catalog, {**query, "joins": ["customers"]})
    with pytest.raises(UnsupportedPath, match="No declared relationship"):
        rows(engine, catalog, {**query, "joins": ["refunds"]})
    roles = [
        {"relationship": "payer", "as": "payer"},
        {"relationship": "recipient", "as": "recipient", "kind": "left"},
    ]
    with pytest.raises(UnsupportedPath, match="Ambiguous"):
        rows(
            engine,
            catalog,
            {
                **query,
                "joins": [*roles, {"relationship": "parent_customer", "as": "parent"}],
            },
        )
    assert rows(
        engine,
        catalog,
        {
            **query,
            "joins": [
                *roles,
                {
                    "source": "recipient",
                    "relationship": "parent_customer",
                    "as": "parent",
                },
            ],
            "select": ["parent.name"],
        },
    ) == [("A",)]


def test_rank_positions_and_converted_filters(tmp_path: Path) -> None:
    path = tmp_path / "timings.sql"
    path.write_text("CREATE TABLE timing(id INT, duration TEXT, stage TEXT)")
    catalog = load_catalog(path)
    engine = SessionContext()
    engine.register_record_batches(
        "timing",
        [
            pa.table(
                {
                    "id": [1, 2, 3, 4, 5, 6, 7],
                    "duration": [
                        "2:00",
                        "1:59",
                        "1:59",
                        "10:01",
                        "\t ",
                        None,
                        "invalid",
                    ],
                    "stage": ["A", "A", "B", "C", "A", "B", "A"],
                }
            ).to_batches()
        ],
    )
    query = {"from": "timing", "select": ["timing.id"]}
    rank = {"field": "timing.duration", "value_as": "minutes_seconds", "nth": 2}
    assert rows(
        engine, catalog, {**query, "rank": {**rank, "method": "dense_rank"}}
    ) == [(1,)]
    assert rows(
        engine,
        catalog,
        {
            **query,
            "rank": {
                **rank,
                "method": "row_number",
                "tie_break_by": [{"field": "timing.id", "direction": "desc"}],
            },
        },
    ) == [(2,)]
    assert rows(
        engine,
        catalog,
        {
            **query,
            "where": [
                {
                    "field": "timing.duration",
                    "op": "ge",
                    "value_as": "minutes_seconds",
                    "value": 120,
                },
                {"field": "timing.stage", "op": "in", "value": ["A", "C"]},
            ],
            "order_by": [
                {
                    "field": "timing.duration",
                    "direction": "desc",
                    "value_as": "minutes_seconds",
                }
            ],
        },
    ) == [(4,), (1,)]
    assert rows(
        engine,
        catalog,
        {
            **query,
            "where": [{"field": "timing.duration", "op": "is_blank"}],
            "order_by": [{"field": "timing.id"}],
        },
    ) == [(5,), (6,)]
    with pytest.raises(ValueError, match="Literal type"):
        rows(
            engine,
            catalog,
            {**query, "where": [{"field": "timing.id", "op": "in", "value": [1, "2"]}]},
        )


def test_concat_projection_preserves_rows_and_group_grain(
    catalog: Catalog, engine: SessionContext
) -> None:
    joined = {
        "concat": ["customers.name", "customers.name"],
        "separator": "' ",
        "as": "label",
    }
    plan = {"from": "customers", "select": [joined], "order_by": [{"field": "label"}]}
    assert rows(engine, catalog, plan) == [("A' A",), ("B' B",)]
    with pytest.raises(ValueError, match="Ungrouped"):
        rows(engine, catalog, {**plan, "metrics": {"n": {"aggregate": "count"}}})


def test_match_filters_composite_keys_without_multiplying_rows(
    catalog: Catalog, engine: SessionContext
) -> None:
    plan = {
        "from": "orders",
        "select": [{"aggregate": "sum", "field": "orders.amount", "as": "total"}],
        "matches": [
            {
                "fields": ["orders.id"],
                "query": {"from": "items", "select": ["items.oid"]},
            }
        ],
    }
    assert rows(engine, catalog, plan) == [(120,)]
    match = {
        "fields": ["items.oid", "items.line"],
        "query": {
            "from": "refunds",
            "select": ["refunds.oid", "refunds.line"],
            "where": [{"field": "refunds.amount", "op": "lt", "value": 0}],
        },
    }
    item_plan = {"from": "items", "select": ["items.amount"]}
    assert rows(engine, catalog, {**item_plan, "matches": [match]}) == [(60,)]
    assert sorted(
        rows(engine, catalog, {**item_plan, "matches": [{**match, "exclude": True}]})
    ) == [(20,), (40,)]


def test_outer_join_predicate_and_comparison_between_occurrences(
    catalog: Catalog, engine: SessionContext
) -> None:
    plan = {
        "from": "orders",
        "joins": [
            {
                "relationship": "payer",
                "as": "p",
                "kind": "left",
                "on": [{"field": "p.name", "op": "eq", "value": "A"}],
            }
        ],
        "select": ["orders.id", "p.name"],
        "order_by": [{"field": "orders.id"}],
    }
    assert rows(engine, catalog, plan) == [(10, "A"), (11, None)]
    comparison = {
        "field": "orders.billing",
        "op": "lt",
        "other_field": "orders.shipping",
    }
    assert rows(engine, catalog, {**plan, "where": [comparison]}) == [(10, "A")]
    with pytest.raises(ValueError, match="incompatible"):
        rows(
            engine,
            catalog,
            {**plan, "where": [{**comparison, "other_field": "p.name"}]},
        )
