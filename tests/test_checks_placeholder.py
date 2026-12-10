"""Strict tests of the TEMPORARY placeholder checks (not Person 2's module) against ground_truth.json."""
import copy
import json

import pytest

from api.config import settings
from api.placeholders.checks_placeholder import run_checks

PACK_IDS = sorted(p.name for p in (settings.samples_dir / "packs").iterdir() if p.is_dir())


def load(folder: str, pack_id: str) -> dict:
    return json.loads((settings.data_dir / folder / f"{pack_id}.json").read_text(encoding="utf-8"))


def with_replacement(pack_id: str) -> dict:
    pack = load("extracted", pack_id)
    new = load("extracted_replacements", pack_id)["documents"][0]
    pack["documents"] = [new if d["file_name"] == new["file_name"] else d for d in pack["documents"]]
    return pack


def summary(findings) -> set:
    return {(f["type"], f["field"], tuple(sorted(f["documents"]))) for f in findings}


def test_there_are_8_sample_packs():
    assert len(PACK_IDS) == 8


@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_placeholder_matches_ground_truth_exactly(pack_id):
    truth = json.loads((settings.samples_dir / "packs" / pack_id / "ground_truth.json").read_text(encoding="utf-8"))
    assert summary(run_checks(load("extracted", pack_id))) == summary(truth["expected_issues"])


def test_replacement_noc_clears_the_unit_mismatch():
    assert summary(run_checks(load("extracted", "pack_02_unit_mismatch"))) == {("mismatch", "unit_number", ("noc.pdf",))}
    assert run_checks(with_replacement("pack_02_unit_mismatch")) == []


def test_replacement_drawing_clears_the_outdated_revision():
    assert run_checks(with_replacement("pack_04_old_revision")) == []


def test_replacement_drawing_on_clean_pack_raises_tenant_and_revision_issues():
    assert run_checks(load("extracted", "pack_01_clean")) == []
    findings = run_checks(with_replacement("pack_01_clean"))
    assert summary(findings) == {
        ("mismatch", "tenant_name", ("drawing_A-101.pdf",)),
        ("outdated_revision", "drawing_revision", ("drawing_A-101.pdf",)),
    }
    revision = next(f for f in findings if f["type"] == "outdated_revision")
    # values are as written on each document (shown in the UI); the comparison itself uses `normalized`
    assert revision["values"] == {"drawing_A-101.pdf": "D", "appointment_letter.pdf": "Revision C", "noc.pdf": "Revision C"}
    assert "is revision D" in revision["detail"]
    assert all(f["needs_review"] for f in findings)  # every field of the replacement drawing is low confidence


def test_needs_review_follows_the_fields_involved():
    (unit,) = run_checks(load("extracted", "pack_02_unit_mismatch"))
    assert unit["needs_review"]  # the letter's unit number is low confidence
    (tenant,) = run_checks(load("extracted", "pack_05_tenant_mismatch"))
    assert not tenant["needs_review"]
    assert tenant["values"]["drawing_A-101.pdf"] == "Olive & Oak Cafe LLC"


def test_other_documents_are_ignored():
    pack = load("extracted", "pack_01_clean")
    other = copy.deepcopy(pack["documents"][0])
    other.update(file_name="invoice.pdf", document_type="other")
    other["fields"]["unit_number"]["normalized"] = "999"
    pack["documents"].append(other)
    assert run_checks(pack) == []


def test_a_tie_reports_every_document():
    pack = load("extracted", "pack_01_clean")
    for doc in pack["documents"]:
        if doc["file_name"] in ("noc.pdf", "drawing_A-101.pdf"):
            doc["fields"]["unit_number"]["normalized"] = "118"
    (tie,) = run_checks(pack)
    assert tie["documents"] == ["appointment_letter.pdf", "drawing_A-101.pdf", "ejari.pdf", "noc.pdf"]


def test_two_missing_documents_get_different_ids():
    pack = load("extracted", "pack_03_missing_noc")
    pack["documents"] = [d for d in pack["documents"] if d["document_type"] != "ejari"]
    ids = [f["finding_id"] for f in run_checks(pack)]
    assert ids == ["missing_document:ejari", "missing_document:noc"]
