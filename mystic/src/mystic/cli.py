"""Typer entry points for SQL generation and execution evaluation."""

import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel, ConfigDict, Field

from mystic.catalog import load_catalog
from mystic.generation import Settings, generate

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
    help="Generate SQL from a database descriptor.",
)
evaluation = typer.Typer(
    no_args_is_help=True, help="Check fixtures and score SQL on the selected engine."
)
app.add_typer(evaluation, name="eval")


class _AskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    descriptor: Path | None = None
    relationships: Path | None = None
    clock: str | None = None
    timezone: str = "UTC"
    generation: dict[str, object] = Field(default_factory=dict)


def _fail(error: object) -> None:
    typer.echo(str(error), err=True)
    raise typer.Exit(1)


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="Question to translate into SQL.")],
    config: Annotated[Path | None, typer.Option(help="TOML configuration.")] = None,
    descriptor: Annotated[
        Path | None, typer.Option(help="DDL (.sql) or Ossie descriptor.")
    ] = None,
    relationships: Annotated[
        Path | None,
        typer.Option(help="Additional catalog relationships (YAML or JSON)."),
    ] = None,
    mode: Annotated[str | None, typer.Option(help="direct or extraction.")] = None,
    dialect: Annotated[str | None, typer.Option(help="Target SQL dialect.")] = None,
    model: Annotated[
        str | None, typer.Option(help="OpenAI-compatible model ID.")
    ] = None,
    input_budget: Annotated[
        int | None, typer.Option(help="Maximum estimated prompt tokens.")
    ] = None,
    output_limit: Annotated[
        int | None, typer.Option(help="Maximum completion tokens.")
    ] = None,
    selector: Annotated[str | None, typer.Option(help="full or overlap.")] = None,
    lint: Annotated[
        bool | None,
        typer.Option("--lint/--no-lint", help="Parse direct SQL with SQLGlot."),
    ] = None,
    clock: Annotated[str | None, typer.Option(help="ISO request timestamp.")] = None,
    timezone: Annotated[str | None, typer.Option(help="Request timezone.")] = None,
) -> None:
    """Print a single SQL query on stdout."""
    try:
        parsed = _AskConfig.model_validate(
            tomllib.loads(config.read_text()) if config else {}
        )
        base = config.parent if config else Path.cwd()
        if descriptor is None and parsed.descriptor:
            descriptor = base / parsed.descriptor
        if relationships is None and parsed.relationships:
            relationships = base / parsed.relationships
        if descriptor is None:
            raise ValueError("Supply --descriptor or a config containing descriptor")
        overrides = {
            "mode": mode,
            "dialect": dialect,
            "model": model,
            "input_budget": input_budget,
            "output_limit": output_limit,
            "selector": selector,
            "lint": lint,
        }
        settings = Settings.model_validate(
            {
                **parsed.generation,
                **{k: v for k, v in overrides.items() if v is not None},
            }
        )
        catalog = load_catalog(
            descriptor, relationships=relationships, dialect=settings.dialect
        )
        response = generate(
            question,
            catalog,
            settings,
            clock=clock or parsed.clock or datetime.now(UTC).isoformat(),
            timezone=timezone or parsed.timezone,
        )
        if response.status != "ok":
            _fail(f"{response.status}: {response.diagnostic}")
        typer.echo(response.sql)
    except (OSError, ValueError) as exc:
        _fail(exc)


@evaluation.command()
def check(
    dataset: Path,
    timeout: Annotated[float, typer.Option(min=0.01)] = 30.0,
    engine: Annotated[
        str | None,
        typer.Option(
            help="Override the native fixture engine (postgres or datafusion)."
        ),
    ] = None,
) -> None:
    """Run offline fixture and reference checks."""
    from mystic.evaluation import check_dataset

    try:
        report = check_dataset(dataset, timeout, engine)
    except ModuleNotFoundError as exc:
        _fail(
            f"Missing {exc.name}. Install the evaluation dependencies with uv sync --extra all"
        )
        return
    typer.echo(json.dumps(report, indent=2))
    if not report["complete"]:
        raise typer.Exit(1)


@evaluation.command()
def run(
    dataset: Path,
    experiment: Annotated[Path, typer.Option()],
    output: Annotated[
        Path | None, typer.Option(help="Run directory; matching runs resume.")
    ] = None,
) -> None:
    """Generate, execute and score every scheduled case."""
    from mystic.evaluation import run_experiment

    try:
        report = run_experiment(dataset, experiment, output)
        typer.echo(json.dumps(report, indent=2))
        if not report["complete"]:
            raise typer.Exit(1)
    except ModuleNotFoundError as exc:
        _fail(
            f"Missing {exc.name}. Install the evaluation dependencies with uv sync --extra all"
        )
    except (OSError, KeyError, RuntimeError, ValueError) as exc:
        _fail(exc)
