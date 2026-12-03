"""Build budgeted requests and generate direct SQL or typed semantic plans."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import sqlglot
import tiktoken
from openai import APIError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings
from sqlglot import exp
from sqlglot.errors import SqlglotError

from mystic.catalog import Catalog, sql_dialect
from mystic.semantic import QueryPlan, UnsupportedPath, compile_query


class Settings(BaseModel):
    """Effective model and benchmark options. Credentials stay in the environment."""

    model_config = ConfigDict(extra="forbid", validate_default=True)
    model: str = Field(
        default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini"), min_length=1
    )
    endpoint: str | None = Field(default_factory=lambda: os.getenv("OPENAI_BASE_URL"))
    key_env: str = "OPENAI_API_KEY"
    mode: Literal["direct", "extraction"] = "direct"
    dialect: Literal["datafusion", "postgres", "postgresql", "duckdb", "clickhouse"] = (
        "datafusion"
    )
    temperature: float | None = None
    input_budget: int = Field(default=32000, gt=0)
    output_limit: int = Field(default=2048, gt=0)
    timeout: float = Field(
        default_factory=lambda: float(os.getenv("OPENAI_TIMEOUT_SECONDS", "90")), gt=0
    )
    retries: int = Field(default=1, ge=0)
    selector: Literal["full", "overlap"] = "full"
    lint: bool = True
    json_mode: bool = Field(
        default_factory=lambda: (
            os.getenv("OPENAI_JSON_MODE", "").lower() in {"1", "true", "yes", "on"}
        )
    )


class GenerationResult(BaseModel):
    """Single generation attempt series and its model-visible inputs."""

    status: Literal[
        "ok",
        "unsupported",
        "budget_overflow",
        "generation_error",
        "validation_error",
        "compiler_error",
    ]
    sql: str | None = None
    diagnostic: str | None = None
    plan: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    # OpenAI cl100k_base merge ranks and pattern, bundled for offline evaluation.
    data = (Path(__file__).parent / "data/cl100k_base.tiktoken").read_bytes()
    if (
        hashlib.sha256(data).hexdigest()
        != "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
    ):
        raise ValueError("Invalid cl100k_base vocabulary")
    ranks = {
        base64.b64decode(token): int(rank)
        for token, rank in (line.split() for line in data.splitlines())
    }
    return tiktoken.Encoding(
        name="cl100k_base",
        pat_str=r"""'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s""",
        mergeable_ranks=ranks,
        special_tokens={},
    )


def _instructions(settings: Settings) -> str:
    base = (
        f"Answer the question with a single read-only {settings.dialect} query over the descriptor. "
        "Return exactly the requested attributes, in mention order. Keep stored components separate "
        "and use native units unless the question asks for formatting or conversion. "
        "Use filtering, grouping and ranking fields internally. Include them in the output only when requested. "
        "Identify what one answer row represents and preserve that grain through joins and aggregation. "
        "Resolve relative dates against the supplied clock and timezone. "
    )
    if settings.mode == "direct":
        output = (
            'Return JSON {"sql":"..."}.'
            if settings.json_mode
            else "Return just the SQL, without markdown fences or commentary."
        )
        return base + output
    return (
        base
        + """
Return one JSON object with a plan. If the plan cannot represent the answer, return "unsupported" with a specific reason.
- from is the root relation. joins is a list of target relation names in traversal order. Example: {"from":"orders","joins":["customers"],"select":["customers.name"]}. The compiler supplies the inner join when exactly one declared edge connects a bound occurrence to the target. Use table.field.
- For a left join, repeated table or ambiguous path, use {"relationship":"shipping_customer","as":"recipient","kind":"left"} in joins and refer to recipient.name. The role must belong to a bound relation. If multiple bound occurrences have that role, add "source" equal to the already-bound occurrence you are traversing from. Optional on:[predicates] restricts matches inside a join and preserves unmatched left rows.
- where is a list of {"field":ref,"op":"eq"|"ne"|"lt"|"le"|"gt"|"ge"|"is_null"|"is_not_null"|"is_blank"|"is_not_blank"|"in","value":literal,"value_as":format}. Conditions are ANDed. Use in with a list of alternatives. Blank covers NULL, empty or whitespace text. Omit value for missing-value checks. For duration thresholds choose minutes_seconds and give value in numeric seconds; invalid or absent times are NULL. Use this same conversion for ordering durations. For a comparison between two bound fields, replace value with other_field (a qualified field ref).
- To require related records without multiplying outer rows, use matches:[{"fields":["orders.id"],"query":{"from":"items","select":["items.order_id"]}}]. The inner plan has its own from, joins, filters and grouping. Select one key per outer field in matching order. For a composite identity use all keys. Set exclude:true to keep outer rows lacking a match.
- metrics maps names to {"aggregate":"count"|"count_distinct"|"sum"|"avg"|"min"|"max","field":ref,"where":[predicates],"value_as":format}. Count without a field counts rows. When counting different entities, count_distinct their identity field. Metric-local where filters only that metric. value_as defaults to native; number converts numeric text, minutes_seconds converts M:SS.sss durations to numeric seconds. For comparisons, prefer an existing numeric quantity over parsing its display string. Invalid conversions yield NULL.
- select is a nonempty list of field refs, metric names, or objects. For one combined output (e.g. a full name), use {"concat":["person.given","person.family"],"separator":" ","as":"full_name"}. Project explicitly named components (first name, last name) as individual columns. For an authored measure use {"measure":name,"occurrence":alias,"as":label}. For a ratio use {"ratio":"fraction"|"percentage"|"percentage_change","numerator":metricName,"denominator":metricName,"decimals":places,"as":label}. percentage_change uses (numerator - denominator) / denominator * 100. Set decimals only when rounding is requested.
- group_by lists all nonaggregated output fields for grouped results, plus any identity keys needed to preserve grain. having is a list of predicates on metric names. Metrics may be used for filtering or ranking without selecting them.
- rank keeps all ties at the top, after filtering and grouping. Example: "rank":{"field":"event.duration","value_as":"minutes_seconds","direction":"asc","top":1,"per":["event.category"]}. Omit per to rank globally. Rank excludes missing values and preserves the original field for display. For the Nth place use nth instead of top. method is rank (competition ranks), dense_rank (Nth distinct value, all ties) or row_number (Nth individual). For explicit secondary criteria supply tie_break_by, a list of ordering terms. Use the group or entity grain requested.
- order_by is a list of {"field":refOrMetricOrOutputAlias,"direction":"asc"|"desc"}. A field or metric can specify value_as for numeric or duration ordering. limit caps the final row count. Set distinct:true to remove duplicate output rows after ranking.
Omit unused keys. For example, the percentage of each store's orders that were returned, rounded to one decimal:
{"plan":{"from":"orders","metrics":{"returned":{"aggregate":"count","where":[{"field":"orders.status","op":"eq","value":"returned"}]},"total":{"aggregate":"count"}},"group_by":["orders.store"],"select":["orders.store",{"ratio":"percentage","numerator":"returned","denominator":"total","decimals":1,"as":"pct"}]}}
"""
    )


def _render(
    question: str, catalog: Catalog, settings: Settings, clock: str, timezone: str
) -> tuple[str, str, str, int]:
    instructions = _instructions(settings)
    descriptor = catalog.render(direct=settings.mode == "direct")
    prompt = json.dumps(
        {
            "clock": clock,
            "timezone": timezone,
            "descriptor": descriptor,
            "question": question,
        },
        ensure_ascii=False,
    )
    encoding = _encoding()
    # Two Chat Completions messages with role labels and assistant priming.
    count = (
        11
        + len(encoding.encode_ordinary(instructions))
        + len(encoding.encode_ordinary(prompt))
    )
    return instructions, descriptor, prompt, count


def _selection(
    question: str, catalog: Catalog, settings: Settings, clock: str, timezone: str
) -> tuple[Catalog, tuple[str, str, str, int]]:
    if settings.selector == "full":
        return catalog, _render(question, catalog, settings, clock, timezone)
    words = set(re.findall(r"[^\W_]+", question.casefold()))

    def rank(name: str) -> tuple[int, str]:
        names = " ".join((name, *catalog.relations[name].fields))
        return -len(words.intersection(re.findall(r"[^\W_]+", names.casefold()))), name

    names = []
    selected = catalog.subset(names)
    rendered = _render(question, selected, settings, clock, timezone)
    for name in sorted(catalog.relations, key=rank):
        candidate = catalog.subset([*names, name])
        trial = _render(question, candidate, settings, clock, timezone)
        if trial[-1] <= settings.input_budget:
            names.append(name)
            selected, rendered = candidate, trial
    return selected, rendered


def _extract_sql(text: str, settings: Settings) -> str:
    if settings.json_mode:
        text = json.loads(text)["sql"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Missing SQL output")
    text = text.strip()
    fence = re.fullmatch(
        r"```(?:sql)?\s*\n(.*?)\n```", text, flags=re.DOTALL | re.IGNORECASE
    )
    if fence:
        text = fence[1].strip()
    dialect = sql_dialect(settings.dialect)
    if settings.lint:
        parsed = sqlglot.parse(text, read=dialect)
        if (
            len(parsed) != 1
            or not isinstance(parsed[0], exp.Query)
            or parsed[0].find(
                exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.DDL, exp.Into
            )
        ):
            raise ValueError(
                f"SQLGlot ({dialect or 'generic/DataFusion'}): expected one read-only query"
            )
    else:
        # Tokenize to distinguish a statement separator from a quoted semicolon.
        tokens = sqlglot.tokenize(text, read=dialect)
        if not tokens or any(t.token_type.name == "SEMICOLON" for t in tokens[:-1]):
            raise ValueError("Expected one query")
        if tokens[0].text.upper() not in {"SELECT", "WITH", "VALUES", "("}:
            raise ValueError("Expected a read-only query")
    return text


def _provider(settings: Settings) -> OpenAIChatModel:
    key = os.getenv(settings.key_env)
    if not key:
        raise ValueError(f"Missing credential environment variable {settings.key_env}")
    return OpenAIChatModel(
        settings.model, provider=OpenAIProvider(base_url=settings.endpoint, api_key=key)
    )


def generate(
    question: str,
    catalog: Catalog,
    settings: Settings,
    *,
    clock: str,
    timezone: str = "UTC",
    model: Model | None = None,
) -> GenerationResult:
    """Generate with the exact catalog, request clock and options used by both CLIs."""
    start = time.monotonic()
    selected, (instructions, descriptor, prompt, count) = _selection(
        question, catalog, settings, clock, timezone
    )
    metadata: dict[str, Any] = {
        "input_tokens": None,
        "output_tokens": None,
        "attempts": 0,
        "assembled_input_tokens": count,
        "counting_method": "cl100k_base/chat-framing-estimate-v1",
        "rendered_descriptor": descriptor,
        "relation_ids": list(selected.relations),
        "selector_version": settings.selector + "-v1",
        "prompt_hash": hashlib.sha256(
            json.dumps([instructions, prompt]).encode()
        ).hexdigest(),
    }

    def finish(
        status: Any,
        *,
        sql: str | None = None,
        diagnostic: str | None = None,
        plan: dict[str, Any] | None = None,
    ) -> GenerationResult:
        metadata["latency_ms"] = round((time.monotonic() - start) * 1000, 2)
        return GenerationResult(
            status=status, sql=sql, diagnostic=diagnostic, plan=plan, metadata=metadata
        )

    if count > settings.input_budget or not selected.relations:
        return finish(
            "budget_overflow",
            diagnostic="Input and a usable descriptor exceed the prompt budget",
        )
    if settings.mode == "extraction" and settings.dialect != "datafusion":
        return finish(
            "unsupported", diagnostic="Extraction currently targets DataFusion"
        )
    options: ModelSettings = {
        "max_tokens": settings.output_limit,
        "timeout": settings.timeout,
        "max_retries": 0,
    }
    if settings.temperature is not None:
        options["temperature"] = settings.temperature
    if settings.json_mode:
        options["extra_body"] = {"response_format": {"type": "json_object"}}
    try:
        agent = Agent(
            model or _provider(settings),
            instructions=instructions,
            retries=0,
            name="mystic",
        )
    except (ValueError, RuntimeError) as exc:
        return finish("generation_error", diagnostic=str(exc))
    for attempt in range(settings.retries + 1):
        metadata["attempts"] = attempt + 1
        try:
            result = agent.run_sync(
                prompt, model_settings=options, timeout=settings.timeout
            )
        except (APIError, RuntimeError, TimeoutError, ConnectionError) as exc:
            # Provider errors can include a request body or credentials. Record a
            # portable diagnostic containing only the exception class and status.
            code = getattr(exc, "status_code", None)
            if attempt < settings.retries and (
                code is None or code == 429 or code >= 500
            ):
                continue
            return finish(
                "generation_error",
                diagnostic=f"{type(exc).__name__}"
                + (f" (HTTP {code})" if code else ""),
            )
        for prop in ("input_tokens", "output_tokens"):
            usage = getattr(result.usage, prop)
            if usage:
                metadata[prop] = (metadata[prop] or 0) + usage
        payload = None
        try:
            if settings.mode == "direct":
                return finish("ok", sql=_extract_sql(result.output, settings))
            data = json.loads(result.output)
            if not isinstance(data, dict):
                raise TypeError("Expected JSON object with plan or unsupported")
            if isinstance(data.get("unsupported"), str) and "plan" not in data:
                return finish("unsupported", diagnostic=data["unsupported"])
            query = QueryPlan.model_validate(data["plan"])
            payload = query.model_dump(by_alias=True, mode="json")
            return finish("ok", sql=compile_query(query, selected), plan=payload)
        except UnsupportedPath as exc:
            return finish("unsupported", diagnostic=str(exc), plan=payload)
        except (ValueError, KeyError, TypeError, SqlglotError, ValidationError) as exc:
            if attempt == settings.retries:
                return finish(
                    "compiler_error" if payload else "validation_error",
                    diagnostic=str(exc)[:1000],
                    plan=payload,
                )
    raise AssertionError("Unreachable retry state")
