"""Execution and outcome contracts for vendored and user-authored benchmarks."""

import json
import os
import shutil
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pytest
from hypothesis import given
from hypothesis import strategies as st

from mystic.evaluation import check_dataset
from mystic.evaluation.backends import open_engine
from mystic.evaluation.checks import validate
from mystic.evaluation.compare import compare
from mystic.evaluation.dataset import Comparison, Expected, load_dataset
from mystic.evaluation.engine import Engine
from mystic.evaluation.runner import run_experiment
from mystic.generation import GenerationResult

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "eval/datasets"
EXAMPLE = ROOT / "eval/examples/catalog"
EXPERIMENT = ROOT / "eval/commerce.toml"


@pytest.mark.parametrize(
    ("name", "count"), [("bird-minidev-formula1-v1", 66), ("commerce-v1", 100)]
)
def test_vendored_reference_gate(name: str, count: int) -> None:
    result = check_dataset(DATA / name, dialect="datafusion")
    assert result["errors"] == []
    assert result["references_passed"] == result["scheduled"] == count
    if count == 100:
        assert {key: len(ids) for key, ids in result["companions"].items()} == {
            "needs_clarification": 5,
            "rejected": 4,
            "unsupported": 3,
            "execution_error": 3,
        }


def test_duplicate_names_preserve_both_columns() -> None:
    ds = load_dataset(DATA / "bird-minidev-formula1-v1")
    case = next(c for c in ds.cases if c.id.endswith(".901"))
    assert case.sql and case.expected
    with Engine(ds) as db:
        result = db.execute(case.sql)
        assert result.column_names == ["name", "name", "location"]
        swapped = pa.Table.from_arrays(
            [result[1], result[0], result[2]], names=result.column_names
        )
        assert compare(result, case.expected, case.comparison) is None
        assert compare(swapped, case.expected, case.comparison)


def test_fixture_clock_and_read_only() -> None:
    ds = load_dataset(EXAMPLE)
    with Engine(ds) as db:
        row = db.execute("SELECT CURRENT_DATE, now(), 'now()', 'current_date'")
        vals = [row[i][0].as_py() for i in range(4)]
        assert str(vals[0]) == "2026-01-01"
        assert vals[1].isoformat() == "2026-01-01T00:00:00+00:00"
        assert vals[2:] == ["now()", "current_date"]
        for sql in (
            "DROP TABLE books",
            "SELECT * FROM unrelated",
            "SELECT * FROM read_csv('unknown')",
        ):
            with pytest.raises(ValueError):
                db.execute(sql)
        assert (
            db.execute("WITH x AS (SELECT * FROM books) SELECT count(*) FROM x")[0][
                0
            ].as_py()
            == 3
        )


def test_timeout_restarts_fixture_worker() -> None:
    with Engine(load_dataset(EXAMPLE)) as db:
        # A zero timeout expires before a running query can return its output.
        with pytest.raises(TimeoutError):
            db.execute("SELECT COUNT(*) FROM books", timeout=0)
        assert db.execute("SELECT COUNT(*) FROM books")[0][0].as_py() == 3


@given(
    st.lists(st.integers(min_value=0, max_value=8), max_size=12),
    st.lists(st.integers(min_value=0, max_value=8), max_size=12),
)
def test_multiset_comparison(left: list[int], right: list[int]) -> None:
    expected = Expected.model_validate(
        {
            "outcome": "result",
            "columns": [{"name": "v", "type": "int64"}],
            "rows": [[x] for x in right],
        }
    )
    actual = pa.table({"v": pa.array(left, type=pa.int64())})
    assert (compare(actual, expected, Comparison()) is None) == (
        Counter(left) == Counter(right)
    )
    assert (compare(actual, expected, Comparison(ordered=True)) is None) == (
        left == right
    )


def test_overlapping_tolerances_require_reassignment() -> None:
    expected = Expected.model_validate(
        {
            "outcome": "result",
            "columns": [{"name": "v", "type": "float64", "tolerance": {"absolute": 1}}],
            "rows": [[1.0], [0.0]],
        }
    )
    assert compare(pa.table({"v": [0.0, 2.0]}), expected, Comparison()) is None
    assert compare(pa.table({"v": [[0.0], [2.0]]}), expected, Comparison())


def test_native_experiment_and_resume(tmp_path: Path) -> None:
    directory = tmp_path / "standalone"
    shutil.copytree(EXAMPLE, directory)
    casefile = directory / "cases.json"
    originals = json.loads(casefile.read_bytes())
    casefile.write_text(
        json.dumps(
            [*originals, {**originals[0], "id": "only.reference", "expected": None}]
        )
    )
    seen = []

    def model(question, catalog, settings, *, clock, timezone):
        seen.append((question, list(catalog.relations), clock, timezone))
        return GenerationResult(
            status="ok",
            sql="SELECT title FROM books ORDER BY id",
            metadata={
                "assembled_input_tokens": 20,
                "input_tokens": 21,
                "output_tokens": 9,
            },
        )

    report = run_experiment(directory, EXPERIMENT, tmp_path / "out", generator=model)
    assert report["complete"] and report["check"]["references_passed"] == 2
    config = next(iter(report["configurations"].values()))
    assert config["correct"] == 2 and config["accuracy"] == 1
    assert config["input_tokens"]["total_reported"] == 42
    with (tmp_path / "out/cases.jsonl").open("ab") as stream:
        stream.write(b'{"interrupted"')
    assert (
        run_experiment(directory, EXPERIMENT, tmp_path / "out", generator=model)
        == report
    )
    assert len(seen) == 2
    (directory / "books.csv").write_text("id,title\n1,A\n2,B\n3,C\n")
    with pytest.raises(ValueError, match="fingerprint"):
        run_experiment(directory, EXPERIMENT, tmp_path / "out", generator=model)


def test_wrong_reference_blocks_generation(tmp_path: Path) -> None:
    directory = tmp_path / "new"
    shutil.copytree(EXAMPLE, directory)
    file = directory / "cases.json"
    case = json.loads(file.read_bytes())[0]
    case["sql"] = "SELECT 'wrong' AS title FROM books"
    file.write_text(json.dumps([case]))

    def never_generate(*args, **kwargs):
        pytest.fail("provider called before reference check")

    report = run_experiment(
        directory, EXPERIMENT, tmp_path / "out", generator=never_generate
    )
    assert not report["complete"]
    assert report["check"]["errors"][0]["case_id"] == "titles.ordered"


@pytest.mark.skipif(
    os.environ.get("MYSTIC_POSTGRES_TEST") != "1",
    reason="set MYSTIC_POSTGRES_TEST=1 to run the Docker fixture",
)
@pytest.mark.parametrize("pinned", [False, True])
def test_native_postgres_and_mixed_run(tmp_path: Path, pinned: bool) -> None:
    fixture = tmp_path / "fixture"
    shutil.copytree(EXAMPLE, fixture)
    path = fixture / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["engine"] = "postgres"
    if pinned:
        manifest["reference_engine"] = "postgres"
    path.write_text(json.dumps(manifest))
    path = fixture / "cases.json"
    cases = json.loads(path.read_bytes())
    cases[0].update(
        reference_dialect="postgres",
        sql="SELECT title::text FROM books ORDER BY id",
        datafusion_sql="SELECT 'unused' AS title"
        if pinned
        else "SELECT title FROM books ORDER BY id",
    )
    path.write_text(json.dumps(cases))
    experiment = tmp_path / "mixed.toml"
    experiment.write_text(
        '[[configurations]]\nname="native"\nmode="direct"\n'
        '[[configurations]]\nname="ir"\nmode="extraction"\n'
    )

    def model(question, catalog, settings, *, clock, timezone):
        return GenerationResult(status="ok", sql="SELECT title FROM books ORDER BY id")

    report = run_experiment(fixture, experiment, tmp_path / "mixed", generator=model)
    assert report["complete"] and all(
        score["correct"] == 1 for score in report["configurations"].values()
    )
    engines = report["check"]["engines"]
    assert set(engines) == {"postgres", "datafusion"}
    assert engines["datafusion"]["reference_engine"] == (
        "postgres" if pinned else "datafusion"
    )
    assert all(check["references_passed"] == 1 for check in engines.values())
    records = [
        json.loads(line)
        for line in (tmp_path / "mixed/cases.jsonl").read_text().splitlines()
    ]
    assert [(r["configuration"], r["engine"]) for r in records] == [
        ("native/1", "postgres"),
        ("ir/1", "datafusion"),
    ]


@pytest.mark.skipif(
    os.environ.get("MYSTIC_POSTGRES_TEST") != "1",
    reason="set MYSTIC_POSTGRES_TEST=1 to run the Docker fixture",
)
def test_native_postgres_reference_and_session() -> None:
    dataset = load_dataset(DATA / "bird-minidev-formula1-v1")
    assert dataset.native_engine == "postgres"
    with open_engine(dataset, dataset.native_engine) as engine:
        report, _ = validate(dataset, engine, 30, dataset.native_engine)
        assert report["errors"] == []
        assert report["references_passed"] == 66
        table = engine.execute("SELECT CURRENT_DATE AS same, current_user AS same")
        assert table.column_names == ["same", "same"]
        assert str(table[0][0].as_py()) == "2026-10-04"
        assert table[1][0].as_py() == "mystic_reader"
        with pytest.raises(TimeoutError):
            engine.execute("SELECT pg_sleep(1)", timeout=0.01)
        assert engine.execute("SELECT 1")[0][0].as_py() == 1


def test_bird_execution_accuracy_uses_complete_sets_of_positional_rows() -> None:
    gold = pa.table({"id": [1, 2], "label": ["a", "b"]})
    duplicate = pa.table({"x": [2, 2, 2, 1], "y": ["b", "b", "b", "a"]})
    rules = Comparison(bird_ex=True)
    assert compare(duplicate, gold, rules) is None
    assert compare(duplicate, gold, Comparison())
    assert compare(duplicate.select(["y", "x"]), gold, rules)
    assert compare(duplicate.slice(0, 3), gold, rules)
