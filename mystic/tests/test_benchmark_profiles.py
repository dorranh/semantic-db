"""The Formula 1 descriptors share physical metadata and exclude benchmark evidence."""

import csv
import hashlib
import json
from pathlib import Path

from mystic.catalog import load_catalog

EVAL = Path(__file__).resolve().parents[1] / "eval"
SNAPSHOT = EVAL / "datasets/bird-minidev-formula1-v1"
PROFILE = EVAL / "profiles" / SNAPSHOT.name


def test_formula1_descriptors_bind_the_same_tables_fields_and_joins() -> None:
    ddl = load_catalog(PROFILE / "schema.sql")
    ossie = load_catalog(PROFILE / "model.ossie.json")
    schemas = json.loads((SNAPSHOT / "schemas.json").read_text())
    assert ddl.relations.keys() == ossie.relations.keys() == schemas.keys()
    for name, schema in schemas.items():
        for catalog in (ddl, ossie):
            assert catalog.relations[name].table == name
            assert list(catalog.relations[name].fields) == [
                col["name"] for col in schema["columns"]
            ]
        for col in schema["columns"]:
            raw = ddl.relations[name].fields[col["name"]]
            enriched = ossie.relations[name].fields[col["name"]]
            assert raw.dtype == enriched.dtype
            assert raw.nullable == enriched.nullable == col["nullable"]
    assert ddl.edges and ddl.edges == ossie.edges


def test_field_provenance_reconstructs_all_model_visible_descriptions() -> None:
    catalog = load_catalog(PROFILE / "model.ossie.json")
    provenance = json.loads((PROFILE / "provenance.json").read_text())
    metadata = provenance["field_metadata"]
    for rel, relation in catalog.relations.items():
        for name, field in relation.fields.items():
            source = metadata.get(f"{rel}.{name}")
            if source is None:
                assert field.description == ""
                continue
            assert set(source["fields"]) <= {"column_name", "column_description"}
            with (SNAPSHOT / source["path"]).open(
                encoding="utf-8-sig", errors="replace", newline=""
            ) as stream:
                row = next(
                    r
                    for r in csv.DictReader(stream)
                    if r["original_column_name"].strip() == source["key"]
                )
            expected = " ".join(
                row[key].strip()
                for key in ("column_description", "column_name")
                if key in source["fields"]
            )
            assert field.description == expected
    for artifact, digest in provenance["sha256"].items():
        assert hashlib.sha256((PROFILE / artifact).read_bytes()).hexdigest() == digest
