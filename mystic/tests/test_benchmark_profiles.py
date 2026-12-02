"""The Formula 1 descriptors share physical metadata and exclude benchmark evidence."""

import csv
import hashlib
import json
from pathlib import Path

from mystic.catalog import load_catalog
from mystic.evaluation.dataset import load_dataset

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
    source_notes = provenance["description_source"]
    notes_path = PROFILE / source_notes["profile_file"]
    assert hashlib.sha256(notes_path.read_bytes()).hexdigest() == source_notes["sha256"]
    notes = json.loads(notes_path.read_bytes())
    assert notes.keys() == catalog.relations.keys()
    for rel, relation in catalog.relations.items():
        assert relation.description == notes[rel]["description"]
        field_notes = notes[rel]["fields"]
        assert field_notes.keys() <= relation.fields.keys()
        for name, field in relation.fields.items():
            source = metadata.get(f"{rel}.{name}")
            if source is None:
                assert field.description == field_notes.get(name, "")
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
            prose = field_notes.get(name, "")
            if "column_description" in source["fields"]:
                assert name not in field_notes
                prose = row["column_description"].strip()
            label = (
                row["column_name"].strip() if "column_name" in source["fields"] else ""
            )
            assert field.description == " ".join(filter(None, (prose, label)))
    for artifact, digest in provenance["sha256"].items():
        assert hashlib.sha256((PROFILE / artifact).read_bytes()).hexdigest() == digest


def test_reviewed_formula1_matches_release_and_exposes_sample_values() -> None:
    reviewed = EVAL / "datasets/bird-minidev-formula1-2026"
    dataset = load_dataset(reviewed)
    rows = json.loads((reviewed / "source/postgresql.json").read_bytes())
    assert len(dataset.cases) == len(rows) == 55
    assert {row["db_id"] for row in rows} == {"formula_1"}
    assert {
        case.id.rsplit(".", 1)[1]: (case.question, case.sql) for case in dataset.cases
    } == {str(row["question_id"]): (row["question"], row["SQL"]) for row in rows}
    assert dataset.reference_engine == dataset.native_engine == "postgres"
    assert all(case.comparison.bird_ex for case in dataset.cases)
    profile = EVAL / "profiles" / reviewed.name
    curated = load_catalog(profile / "model.ossie.json")
    matched = load_catalog(profile / "bird.ossie.json")
    for name, relation in curated.relations.items():
        for key, field in relation.fields.items():
            assert (
                field.sample_values == matched.relations[name].fields[key].sample_values
            )
    assert json.loads(curated.render(direct=True))["relations"]["qualifying"]["fields"][
        "q3"
    ]["sample_values"] == ["1:35.748", "1:36.230"]
    assert (
        matched.relations["qualifying"].fields["q3"].description
        == "time in qualifying 3"
    )
