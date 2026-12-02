"""Generation contracts through Pydantic AI and the public Typer command."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from typer.testing import CliRunner

from mystic import generation
from mystic.catalog import load_catalog
from mystic.cli import app
from mystic.generation import Settings, generate

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "eval/profiles/bird-minidev-formula1-v1"
NOW = "2026-10-04T00:00:00Z"


@pytest.mark.parametrize("mode", ["direct", "extraction"])
@pytest.mark.parametrize("filename", ["schema.sql", "model.ossie.json"])
def test_request_contains_only_authorized_question_and_descriptor(
    mode: str, filename: str
) -> None:
    calls = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(str(messages) + str(info.instructions))
        output = (
            "SELECT surname FROM drivers"
            if mode == "direct"
            else '{"plan":{"from":"drivers","select":["drivers.surname"]}}'
        )
        return ModelResponse(parts=[TextPart(output)])

    case = json.loads(
        (ROOT / "eval/datasets/bird-minidev-formula1-v1/cases.json").read_text()
    )[0]
    settings = Settings.model_validate({"mode": mode, "json_mode": False})
    result = generate(
        case["question"],
        load_catalog(PROFILE / filename),
        settings,
        clock=NOW,
        model=FunctionModel(respond),
    )
    assert result.status == "ok", result.diagnostic
    assert len(calls) == 1 and case["question"] in calls[0]
    for forbidden in [
        case["sql"],
        "five slowest drivers",
        "it means the driver finished the race",
        "commonsense evidence",
        "oracle_reasoning",
    ]:
        assert forbidden.casefold() not in calls[0].casefold()
    assert (
        result.metadata["assembled_input_tokens"] > 0
        and result.metadata["input_tokens"] > 0
    )
    assert result.metadata["latency_ms"] >= 0


@pytest.mark.parametrize("dialect", ["datafusion", "duckdb", "postgres", "clickhouse"])
def test_direct_cli_dialects_and_clean_stdout(
    dialect: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        captured.append(info.instructions)
        return ModelResponse(
            parts=[TextPart("WITH t AS (SELECT 1 AS id) SELECT id FROM t;")]
        )

    monkeypatch.setattr(
        generation, "_provider", lambda settings: FunctionModel(respond)
    )
    monkeypatch.delenv("OPENAI_JSON_MODE", raising=False)
    result = CliRunner().invoke(
        app,
        ["ask", "one", "--config", str(ROOT / "formula1.toml"), "--dialect", dialect],
    )
    assert result.exit_code == 0, result.output
    assert result.stdout == "WITH t AS (SELECT 1 AS id) SELECT id FROM t;\n"
    assert dialect in captured[0]


def test_invalid_output_retry_and_cli_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    outputs = iter(["SELECT 1; SELECT 2", "SELECT 3"])
    model = FunctionModel(lambda m, i: ModelResponse(parts=[TextPart(next(outputs))]))
    result = generate(
        "one",
        load_catalog(PROFILE / "schema.sql"),
        Settings(retries=1, json_mode=False),
        clock=NOW,
        model=model,
    )
    assert (
        result.status == "ok"
        and result.sql == "SELECT 3"
        and result.metadata["attempts"] == 2
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    bad = CliRunner().invoke(
        app, ["ask", "one", "--config", str(ROOT / "formula1.toml")]
    )
    assert bad.exit_code == 1 and not bad.stdout and "OPENAI_API_KEY" in bad.stderr


def test_overlap_selector_changes_context_and_repeats_exactly() -> None:
    catalog = load_catalog(PROFILE / "schema.sql")
    outputs = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        outputs.append(messages)
        return ModelResponse(parts=[TextPart("SELECT 1")])

    model = FunctionModel(respond)

    def run(budget: int):
        return generate(
            "drivers surname",
            catalog,
            Settings(selector="overlap", input_budget=budget, json_mode=False),
            clock=NOW,
            model=model,
        )

    wide = run(20000)
    compact = run(450)
    again = run(450)
    assert wide.status == compact.status == "ok"
    assert (
        0 < len(compact.metadata["relation_ids"]) < len(wide.metadata["relation_ids"])
    )
    assert compact.metadata["relation_ids"][0] == "drivers"
    assert compact.metadata["prompt_hash"] == again.metadata["prompt_hash"]
    assert compact.metadata["assembled_input_tokens"] <= 450
    assert compact.metadata["rendered_descriptor"].startswith("CREATE TABLE")
    assert (
        "REFERENCES races" not in compact.metadata["rendered_descriptor"]
        or "races" in compact.metadata["relation_ids"]
    )
    overflow = run(1)
    assert overflow.status == "budget_overflow" and overflow.metadata["attempts"] == 0
    assert len(outputs) == 3


def test_extraction_compiles_against_selected_catalog(tmp_path: Path) -> None:
    path = tmp_path / "big.sql"
    path.write_text(
        "CREATE TABLE drivers(id INT);"
        + "CREATE TABLE ballast("
        + ",".join(f"c{i} INT" for i in range(250))
        + ");"
    )
    catalog = load_catalog(path)
    model = FunctionModel(
        lambda m, i: ModelResponse(
            parts=[TextPart('{"plan":{"from":"ballast","select":["ballast.c1"]}}')]
        )
    )
    wide = generate(
        "drivers",
        catalog,
        Settings(mode="extraction", selector="overlap", retries=0),
        clock=NOW,
        model=model,
    )
    assert wide.status == "ok"
    budget = wide.metadata["assembled_input_tokens"] - 100
    narrow = generate(
        "drivers",
        catalog,
        Settings(mode="extraction", selector="overlap", retries=0, input_budget=budget),
        clock=NOW,
        model=model,
    )
    assert narrow.status == "compiler_error" and narrow.metadata["relation_ids"] == [
        "drivers"
    ]


def test_json_mode_direct_compatible_endpoint() -> None:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        assert info.model_settings and info.model_settings.get("extra_body") == {
            "response_format": {"type": "json_object"}
        }
        return ModelResponse(parts=[TextPart('{"sql":"SELECT 1;"}')])

    result = generate(
        "one",
        load_catalog(PROFILE / "schema.sql"),
        Settings(json_mode=True),
        clock=NOW,
        model=FunctionModel(respond),
    )
    assert result.status == "ok" and result.sql == "SELECT 1;"
