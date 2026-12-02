"""Fixture type spellings and scalar decoding."""

from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import pyarrow as pa


def arrow_type(name: str) -> pa.DataType:
    """Resolve the dataset's type spelling to a concrete Arrow type."""
    if match := re.fullmatch(r"decimal128\((\d+),\s*(\d+)\)", name):
        return pa.decimal128(int(match[1]), int(match[2]))
    if match := re.fullmatch(r"timestamp\((s|ms|us|ns)(?:,([^)]*))?\)", name):
        return pa.timestamp(match[1], tz=match[2])
    if match := re.fullmatch(r"time64\((us|ns)\)", name):
        return pa.time64(match[1])
    return pa.type_for_alias(name)


def decode(value: Any, typ: str) -> Any:
    """Deserialize one JSON gold value using its declared logical type."""
    if value is None:
        return None
    if typ.startswith(("int", "uint")):
        return int(value)
    if typ.startswith("float"):
        return float(value)
    if typ.startswith("decimal"):
        return Decimal(str(value))
    if typ.startswith("timestamp"):
        return datetime.fromisoformat(value)
    if typ.startswith("date"):
        return date.fromisoformat(value)
    if typ.startswith("time"):
        return time.fromisoformat(value)
    return value
