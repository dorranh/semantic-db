"""Explicit live CLI smoke test over the same populated benchmark fixtures."""

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mystic.cli import app
from mystic.evaluation.dataset import load_dataset
from mystic.evaluation.engine import Engine


@pytest.mark.skipif(
    os.getenv("MYSTIC_LIVE_TEST") != "1", reason="requires live provider"
)
def test_live_ask_executes_on_formula1() -> None:
    root = Path(__file__).resolve().parents[1]
    fixture = root / "eval/datasets/bird-minidev-formula1-v1"
    response = CliRunner().invoke(
        app,
        [
            "ask",
            "How many drivers are there? Return one count.",
            "--config",
            str(root / "formula1.toml"),
        ],
    )
    assert response.exit_code == 0, response.stderr
    expected = json.loads((fixture / "schemas.json").read_text())["drivers"][
        "row_count"
    ]
    with Engine(load_dataset(fixture)) as engine:
        table = engine.execute(response.stdout, 30, limit=2)
        assert table.shape == (1, 1) and table.column(0)[0].as_py() == expected
