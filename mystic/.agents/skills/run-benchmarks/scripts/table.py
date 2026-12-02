"""Render the headline README rows for explicitly selected Mystic release runs."""

import argparse
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

type RowKey = tuple[str, str, str, str]

# Configuration names distinguish release runs from the budget sweep's controls.
SUITES = {
    "bird-minidev-formula1-v1": (
        "BIRD Mini-Dev Formula 1",
        {"direct-ddl", "direct-ossie", "extraction-ddl", "extraction-ossie"},
    ),
    "commerce-v1": ("Commerce", {"commerce-direct-ddl"}),
}


def _scores(directory: Path) -> dict[RowKey, Fraction]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    summary = json.loads((directory / "summary.json").read_bytes())
    dataset, suite = SUITES[manifest["dataset"]]
    check = summary["check"]
    if not (
        summary["complete"]
        and check["complete"]
        and check["references_passed"] == check["scheduled"]
        and check["fingerprint"] == manifest["dataset_hash"]
    ):
        raise ValueError(f"Incomplete or mismatched benchmark in {directory}")

    correct: Counter[RowKey] = Counter()
    scheduled: Counter[RowKey] = Counter()
    configs = manifest["configurations"]
    if {cfg["name"].rsplit("/", 1)[0] for cfg in configs} != suite:
        raise ValueError(f"Expected the {dataset} release experiment in {directory}")
    for cfg in configs:
        settings = cfg["settings"]
        score = summary["configurations"][cfg["name"]]
        total = score["scheduled"]
        if not (
            settings["selector"] == "full"
            and score["complete"]
            and total == score["finished"] == check["scheduled"]
            and 0 <= score["correct"] <= total
            and total > 0
        ):
            raise ValueError(f"Invalid release score for {cfg['name']} in {directory}")
        key = (
            settings["model"],
            dataset,
            settings["mode"].capitalize(),
            {"ddl": "DDL", "ossie": "Ossie"}[cfg["descriptor"]],
        )
        correct[key] += score["correct"]
        scheduled[key] += total
    return {key: Fraction(correct[key], total) for key, total in scheduled.items()}


def main() -> None:
    """Print sorted rows, pooling repetitions within each release run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "runs", type=Path, nargs="+", help="Completed release run directories"
    )
    args = parser.parse_args()
    scores: dict[RowKey, Fraction] = {}
    try:
        for directory in args.runs:
            selected = _scores(directory)
            if scores.keys() & selected.keys():
                raise ValueError("Select one release run per model and dataset")
            scores.update(selected)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    print("| Model | Dataset | Mode | Descriptor | Execution accuracy |")
    print("|---|---|---|---|---:|")
    for key in sorted(scores, key=lambda key: (-scores[key], key)):
        model, dataset, mode, descriptor = key
        print(
            f"| `{model}` | {dataset} | {mode} | {descriptor} | {float(scores[key]):.1%} |"
        )


if __name__ == "__main__":
    main()
