"""Rule tests.

1. Every sample pack gives exactly the issues in its ground_truth.json (no misses, no extras).
2. Replacement files clear or reopen issues as their README says.
3. Hand-made edge cases for the rules the sample packs do not exercise.

Run from the repo root:  python -m pytest
"""

import copy
import json
from pathlib import Path

import pytest

from rules import check_pack, diff_results, replace_document
from rules.normalize import compare_key

ROOT = Path(__file__).resolve().parent.parent
PACKS = sorted((ROOT / "data" / "extracted").glob("*.json"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def issue_set(findings):
    return {(f.type, f.field, tuple(sorted(f.documents))) for f in findings}


def doc(pack: dict, file_name: str) -> dict:
    return next(d for d in pack["documents"] if d["file_name"] == file_name)


def set_field(pack: dict, file_name: str, field: str, value):
    f = doc(pack, file_name)["fields"][field]
    f["value"] = value
    f["normalized"] = value


@pytest.fixture
def clean():
    return copy.deepcopy(load(ROOT / "data" / "extracted" / "pack_01_clean.json"))


# --------------------------------------------------------------------------
# 1. Ground truth
# --------------------------------------------------------------------------

def ground_truth(pack_id: str) -> dict:
    """Sample packs live in samples/packs/, practice packs in samples/practice/."""
    for folder in ("packs", "practice"):
        path = ROOT / "samples" / folder / pack_id / "ground_truth.json"
        if path.exists():
            return load(path)
    pytest.skip(f"no ground_truth.json for {pack_id}")


@pytest.mark.parametrize("path", PACKS, ids=[p.stem for p in PACKS])
def test_matches_ground_truth(path):
    pack = load(path)
    truth = ground_truth(pack["pack_id"])
    expected = {(i["type"], i["field"], tuple(sorted(i["documents"]))) for i in truth["expected_issues"]}
    assert issue_set(check_pack(pack).findings) == expected


def test_clean_pack_is_ready():
    result = check_pack(load(ROOT / "data" / "extracted" / "pack_01_clean.json"))
    assert result.status == "ready"
    assert result.findings == []


def test_deterministic():
    pack = load(ROOT / "data" / "extracted" / "pack_07_demo_three_issues.json")
    assert check_pack(pack).model_dump() == check_pack(pack).model_dump()


# --------------------------------------------------------------------------
# 2. Replacements
# --------------------------------------------------------------------------

def with_replacement(pack_id: str):
    pack = load(ROOT / "data" / "extracted" / f"{pack_id}.json")
    before = check_pack(pack)
    for d in load(ROOT / "data" / "extracted_replacements" / f"{pack_id}.json")["documents"]:
        pack = replace_document(pack, d)
    after = check_pack(pack)
    return before, after, diff_results(before, after)


def test_corrected_noc_clears_unit_mismatch():
    _, after, diff = with_replacement("pack_02_unit_mismatch")
    assert after.status == "ready"
    assert diff.cleared == ["mismatch:unit_number:noc.pdf"]
    assert diff.opened == []


def test_reissued_drawing_clears_old_revision():
    _, after, diff = with_replacement("pack_04_old_revision")
    assert after.status == "ready"
    assert diff.cleared == ["outdated_revision:drawing_revision:drawing_A-101.pdf"]


def test_rev_d_drawing_reopens_two_issues():
    _, after, diff = with_replacement("pack_01_clean")
    assert issue_set(after.findings) == {
        ("mismatch", "tenant_name", ("drawing_A-101.pdf",)),
        ("unapproved_revision", "drawing_revision", ("drawing_A-101.pdf",)),
    }
    assert len(diff.opened) == 2


# --------------------------------------------------------------------------
# 3. Edge cases
# --------------------------------------------------------------------------

def test_tie_flags_every_document(clean):
    clean["documents"] = [d for d in clean["documents"] if d["document_type"] in ("appointment_letter", "drawing")]
    set_field(clean, "drawing_A-101.pdf", "contractor_name", "OTHER FITOUT LLC")
    tie = [f for f in check_pack(clean).findings if f.type == "mismatch"]
    assert len(tie) == 1
    assert tie[0].documents == ["appointment_letter.pdf", "drawing_A-101.pdf"]
    assert tie[0].expected is None


def test_duplicate_noc(clean):
    extra = copy.deepcopy(doc(clean, "noc.pdf"))
    extra["file_name"] = "noc_v2.pdf"
    clean["documents"].append(extra)
    assert issue_set(check_pack(clean).findings) == {
        ("duplicate_document", "document_type", ("noc.pdf", "noc_v2.pdf"))}


def test_missing_field(clean):
    set_field(clean, "noc.pdf", "unit_number", None)
    assert issue_set(check_pack(clean).findings) == {("missing_field", "unit_number", ("noc.pdf",))}


def test_unrecognised_document(clean):
    extra = copy.deepcopy(doc(clean, "ejari.pdf"))
    extra.update(file_name="invoice.pdf", document_type="other")
    clean["documents"].append(extra)
    result = check_pack(clean)
    assert issue_set(result.findings) == {("unrecognised_document", "document_type", ("invoice.pdf",))}
    assert result.status == "check_first"


def test_unrecognised_document_does_not_vote(clean):
    # Two unrecognised files with another unit must not outvote the real documents.
    for i in range(3):
        extra = copy.deepcopy(doc(clean, "ejari.pdf"))
        extra.update(file_name=f"other_{i}.pdf", document_type="other")
        extra["fields"]["unit_number"]["normalized"] = "999"
        clean["documents"].append(extra)
    assert not [f for f in check_pack(clean).findings if f.type == "mismatch"]


def test_formatting_only_differences_are_not_flagged(clean):
    set_field(clean, "noc.pdf", "tenant_name", "Saffron Lane Trading L.L.C.")
    set_field(clean, "ejari.pdf", "unit_number", "Unit 117")
    set_field(clean, "drawing_A-101.pdf", "drawing_revision", "Rev. C")
    assert check_pack(clean).findings == []


def test_real_name_differences_are_flagged(clean):
    set_field(clean, "noc.pdf", "tenant_name", "SAFFRON LANE GENERAL TRADING LLC")
    assert issue_set(check_pack(clean).findings) == {("mismatch", "tenant_name", ("noc.pdf",))}


def test_conflicting_approvals(clean):
    set_field(clean, "appointment_letter.pdf", "drawing_revision", "B")
    assert issue_set(check_pack(clean).findings) == {
        ("conflicting_approvals", "drawing_revision", ("appointment_letter.pdf", "noc.pdf"))}


def test_wrong_drawing_number(clean):
    set_field(clean, "drawing_A-101.pdf", "drawing_number", "A-102")
    assert issue_set(check_pack(clean).findings) == {
        ("missing_drawing", "drawing_number", ()),
        ("unreferenced_drawing", "drawing_number", ("drawing_A-101.pdf",)),
    }


@pytest.mark.parametrize("drawing,approved,expected", [
    ("02", "03", "outdated_revision"),
    ("P2", "P1", "unapproved_revision"),
    ("P1", "C1", "revision_mismatch"),
])
def test_revision_formats(clean, drawing, approved, expected):
    set_field(clean, "drawing_A-101.pdf", "drawing_revision", drawing)
    set_field(clean, "noc.pdf", "drawing_revision", approved)
    set_field(clean, "appointment_letter.pdf", "drawing_revision", approved)
    assert [f.type for f in check_pack(clean).findings] == [expected]


def test_low_confidence_value_marks_finding_for_review(clean):
    set_field(clean, "noc.pdf", "unit_number", "171")
    doc(clean, "noc.pdf")["fields"]["unit_number"]["needs_review"] = True
    (finding,) = check_pack(clean).findings
    assert finding.needs_review is True


def test_uploading_missing_noc_clears_issue():
    pack = load(ROOT / "data" / "extracted" / "pack_03_missing_noc.json")
    before = check_pack(pack)
    noc = copy.deepcopy(doc(pack, "appointment_letter.pdf"))
    noc.update(file_name="noc.pdf", document_type="noc")
    after = check_pack(replace_document(pack, noc))
    assert "missing_document:noc" in diff_results(before, after).cleared
    assert after.status == "ready"


@pytest.mark.parametrize("bad_type", [None, "invoice", " NOC "])
def test_unexpected_document_type_does_not_crash(bad_type):
    pack = {"pack_id": "x", "documents": [{"file_name": "a.pdf", "document_type": bad_type}]}
    result = check_pack(pack)
    expected = "noc" if bad_type == " NOC " else "other"
    assert result.findings is not None
    assert (("unrecognised_document", "document_type", ("a.pdf",)) in issue_set(result.findings)) == (expected == "other")


def test_null_field_does_not_crash(clean):
    doc(clean, "noc.pdf")["fields"]["unit_number"] = None
    assert issue_set(check_pack(clean).findings) == {("missing_field", "unit_number", ("noc.pdf",))}


def test_empty_pack_reports_all_missing():
    result = check_pack({"pack_id": "x", "documents": []})
    assert {f.expected for f in result.findings} == {"appointment_letter", "ejari", "noc", "drawing"}
    assert result.status == "not_ready"


def test_input_is_not_modified(clean):
    before = copy.deepcopy(clean)
    check_pack(clean)
    replace_document(clean, doc(clean, "noc.pdf"))
    assert clean == before


@pytest.mark.parametrize("field,a,b", [
    ("unit_number", "G-12", "G12"),
    ("unit_number", "Shop No. G-118", "G-118"),
    ("tenant_name", "CEDAR & THREAD FASHION LLC", "Cedar and Thread Fashion L.L.C."),
    ("drawing_revision", "Revision C", "C"),
])
def test_compare_key_equal(field, a, b):
    assert compare_key(field, a) == compare_key(field, b)
