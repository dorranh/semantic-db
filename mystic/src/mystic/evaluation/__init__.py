"""Independent execution scoring for Mystic generators."""

from pathlib import Path
from typing import Any


def check_dataset(
    path: Path, timeout: float = 30, dialect: str | None = None
) -> dict[str, Any]:
    """Check fixture data and references using the selected evaluation extra."""
    from .checks import check_dataset as check

    return check(path, timeout, dialect)


def run_experiment(
    dataset: Path, experiment: Path, output: Path | None = None
) -> dict[str, Any]:
    """Run or resume a verified live experiment from a TOML file."""
    from .runner import run_experiment as run

    return run(dataset, experiment, output)


__all__ = ["check_dataset", "run_experiment"]
