"""Render the headline README rows for explicitly selected Mystic release runs."""

import argparse
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

type RowKey = tuple[str, str, str, str, str]

# Configuration names distinguish release runs from the budget sweep's controls.
SUITES = {
    "bird-minidev-formula1-2026": (
        "BIRD Mini-Dev Formula 1 (2026)",
        {"direct-ddl", "direct-ossie", "extraction-ddl", "extraction-ossie"},
    ),
    "commerce-v1": ("Commerce", {"commerce-direct-ddl"}),
}


def _scores(directory: Path) -> dict[RowKey, Fraction]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if manifest["dataset"] == "bird-minidev-formula1-v1":
        return {}
    summary = json.loads((directory / "summary.json").read_bytes())
    dataset, suite = SUITES[manifest["dataset"]]
    check = summary["check"]
    if not (
        summary["complete"]
        and check["complete"]
        and all(
            r["complete"]
            and r["references_passed"] == r["scheduled"] == check["scheduled"]
            and r["fingerprint"] == manifest["dataset_hash"]
            for r in check.get("engines", {"single": check}).values()
        )
        and check["fingerprint"] == manifest["dataset_hash"]
    ):
        raise ValueError(f"Incomplete or mismatched benchmark in {directory}")

    correct: Counter[RowKey] = Counter()
    scheduled: Counter[RowKey] = Counter()
    configs = manifest["configurations"]
    names = {cfg["name"].rsplit("/", 1)[0] for cfg in configs}
    if manifest["dataset"] == "bird-minidev-formula1-2026" and names == {"bird-fixed"}:
        return {}
    direct = (
        names == {"direct-ddl", "direct-ossie"}
        and manifest["dataset"] == "bird-minidev-formula1-2026"
    )
    control = manifest["dataset"] == "bird-minidev-formula1-2026" and names in (
        {"direct-annotated-ddl"},
        {"direct-matched-ossie"},
    )
    if names != suite and not direct and not control:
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
            {"postgres": "PostgreSQL", "datafusion": "DataFusion"}[settings["dialect"]],
            settings["mode"].capitalize(),
            {
                "ddl": "DDL",
                "ossie": "Ossie",
                "annotated_ddl": "Annotated DDL",
                "matched_ossie": "Matched Ossie",
            }[cfg["descriptor"]],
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
                raise ValueError("Overlapping release rows across selected runs")
            scores.update(selected)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    print("| Model | Dataset | Engine | Mode | Descriptor | Execution accuracy |")
    print("|---|---|---|---|---|---:|")
    for key in sorted(scores, key=lambda key: (-scores[key], key)):
        model, dataset, engine, mode, descriptor = key
        print(
            f"| `{model}` | {dataset} | {engine} | {mode} | {descriptor} | {float(scores[key]):.1%} |"
        )


if __name__ == "__main__":
    main()
