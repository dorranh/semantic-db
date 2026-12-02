"""Independent execution scoring for Mystic generators."""

from pathlib import Path
from typing import Any

from .checks import check_dataset


def run_experiment(
    dataset: Path, experiment: Path, output: Path | None = None
) -> dict[str, Any]:
    """Run or resume a verified live experiment from a TOML file."""
    from .runner import run_experiment as run

    return run(dataset, experiment, output)


__all__ = ["check_dataset", "run_experiment"]
