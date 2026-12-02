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
