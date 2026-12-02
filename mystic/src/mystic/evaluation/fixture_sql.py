"""Shared validation and request-clock handling for fixture SQL."""

from datetime import datetime

from sqlglot import Tokenizer, exp, parse


def freeze_clock(sql: str, clock: datetime) -> str:
    """Replace SQL clock expressions at token boundaries, preserving literal text."""
    tokens = Tokenizer().tokenize(sql)
    expressions = {
        "current_date": f"DATE '{clock.date().isoformat()}'",
        "current_timestamp": f"TIMESTAMPTZ '{clock.isoformat()}'",
        "now": f"TIMESTAMPTZ '{clock.isoformat()}'",
        "localtimestamp": f"TIMESTAMP '{clock.replace(tzinfo=None).isoformat()}'",
        "current_time": f"TIME '{clock.time().isoformat()}'",
        "localtime": f"TIME '{clock.time().isoformat()}'",
    }
    for i in reversed(range(len(tokens))):
        token = tokens[i]
        word = sql[token.start : token.end + 1].lower()
        if word not in expressions:
            continue
        has_call = i + 2 < len(tokens) and [t.text for t in tokens[i + 1 : i + 3]] == [
            "(",
            ")",
        ]
        if word == "now" and not has_call:
            continue
        end = tokens[i + 2].end if has_call else token.end
        sql = sql[: token.start] + expressions[word] + sql[end + 1 :]
    return sql


def validate_fixture_query(sql: str, relations: set[str]) -> None:
    """Allow SELECT queries over registered tables, views and query-local CTEs."""
    statements = parse(sql, read="postgres")
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise ValueError("fixture execution requires a single read-only query")
    query = statements[0]
    local = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise ValueError("fixture execution requires named fixture relations")  # noqa: TRY004
        name = table.name.lower()
        if not table.db and not table.catalog and name in local:
            continue
        if (
            name not in relations
            or table.db.lower() not in {"", "public"}
            or table.catalog.lower() not in {"", "datafusion"}
        ):
            raise ValueError(f"unknown fixture relation {table.sql()}")
