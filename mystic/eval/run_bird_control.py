"""Evaluate the released BIRD PostgreSQL fixed prompts on the reviewed F1 subset."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from openai import APIError, OpenAI

from mystic.catalog import Catalog
from mystic.evaluation.runner import run_experiment
from mystic.generation import GenerationResult, Settings

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "datasets/bird-minidev-formula1-2026"


def fixed_prompts() -> dict[str, str]:
    """Recreate the upstream user messages and verify their byte-level hashes."""
    source = DATASET / "source"
    template = (source / "prompt-template.txt").read_text()
    schema = (source / "annotated-schema.sql").read_text()
    hashes = json.loads((source / "provenance.json").read_bytes())["prompt_sha256"]
    prompts = {}
    for row in json.loads((source / "postgresql.json").read_bytes()):
        question = row["question"]
        block = "\n".join(filter(None, (row["evidence"], question)))
        prompt = template.format(schema=schema, question_block=block)
        digest = hashlib.sha256(prompt.encode()).hexdigest()
        if hashes[str(row["question_id"])] != digest or question in prompts:
            raise ValueError(f"Fixed prompt mismatch for question {row['question_id']}")
        prompts[question] = prompt
    return prompts


def main() -> None:
    """Run or resume the fixed-prompt arm using the shared native fixture and scorer."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    prompts = fixed_prompts()

    def generate_fixed(
        question: str, catalog: Catalog, settings: Settings, **_: str
    ) -> GenerationResult:
        prompt = prompts[question]
        metadata = {
            "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
            "rendered_descriptor": catalog.raw_ddl,
            "relation_ids": list(catalog.relations),
        }
        try:
            with OpenAI(
                base_url=settings.endpoint,
                timeout=settings.timeout,
                max_retries=settings.retries,
            ) as client:
                completion = client.chat.completions.create(
                    model=settings.model,
                    messages=[{"role": "user", "content": prompt}],
                    max_completion_tokens=settings.output_limit,
                )
        except APIError as exc:
            return GenerationResult(
                status="generation_error",
                diagnostic=type(exc).__name__,
                metadata=metadata,
            )
        if completion.usage:
            metadata.update(
                input_tokens=completion.usage.prompt_tokens,
                output_tokens=completion.usage.completion_tokens,
                assembled_input_tokens=completion.usage.prompt_tokens,
            )
        answer = completion.choices[0].message.content or ""
        blocks = re.findall(
            r"```(?:sql|postgresql)?\s*\n(.*?)```", answer, re.IGNORECASE | re.DOTALL
        )
        query = (blocks[-1] if blocks else answer).strip()
        return GenerationResult(status="ok", sql=query, metadata=metadata)

    digest = hashlib.sha256(Path(__file__).read_bytes())
    for prompt in prompts.values():
        digest.update(hashlib.sha256(prompt.encode()).digest())
    report = run_experiment(
        DATASET,
        ROOT / "bird-fixed.toml",
        args.output,
        generator=generate_fixed,
        generator_fingerprint=digest.hexdigest(),
    )
    print(json.dumps(report, indent=2))
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
