"""A person confirms or corrects an extracted value; the pack is re-checked. Live mode keeps Azure's raw answer."""
import json

import extraction.extract
from api.config import settings
from conftest import new_pack


def load_demo(client, sample_pack_id):
    r = client.post(f"/demo/load/{sample_pack_id}")
    assert r.status_code == 201, r.text
    return r.json()["pack_id"]


def review(client, pack_id, file_name, field, **body):
    return client.patch(f"/packs/{pack_id}/documents/{file_name}/fields/{field}", json=body)


def latest_result(client, pack_id, file_name):
    docs = client.get(f"/packs/{pack_id}").json()["documents"]
    return next(d for d in docs if d["file_name"] == file_name)


def test_correcting_the_misread_unit_clears_the_mismatch_and_keeps_the_original(client):
    pack_id = load_demo(client, "pack_02_unit_mismatch")
    assert [f["key"] for f in client.get(f"/packs/{pack_id}/findings", params={"status": "open"}).json()] == \
        ["mismatch:unit_number:noc.pdf"]

    r = review(client, pack_id, "noc.pdf", "unit_number", action="correct", value="Unit 204", note="Checked the paper copy")
    assert r.status_code == 200, r.text
    body = r.json()
    field = body["result"]["fields"]["unit_number"]
    assert (field["value"], field["normalized"], field["needs_review"]) == ("Unit 204", "204", False)
    assert field["reviewed"]["original_value"] == "Unit 240"
    assert field["reviewed"]["action"] == "correct"
    assert [f["key"] for f in body["changes"]["cleared"]] == ["mismatch:unit_number:noc.pdf"]
    assert body["extraction"]["mode"] == "reviewed"

    # The pack now uses the reviewed result; the version is unchanged (no new upload)
    doc = latest_result(client, pack_id, "noc.pdf")
    assert (doc["version"], doc["result"]["fields"]["unit_number"]["value"]) == (1, "Unit 204")
    actions = [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()]
    assert "field_corrected" in actions and actions[-1] == "checks_run"


def test_confirming_a_flagged_value_removes_the_review_flag_and_keeps_the_value(client):
    sample = "pack_06_scanned_contractor_mismatch"
    saved = json.loads((settings.data_dir / "extracted" / f"{sample}.json").read_text(encoding="utf-8"))
    file_name, field_name, value = next(
        (d["file_name"], name, f["value"]) for d in saved["documents"] for name, f in d["fields"].items() if f["needs_review"]
    )
    pack_id = load_demo(client, sample)
    r = review(client, pack_id, file_name, field_name, action="confirm")
    assert r.status_code == 200, r.text
    field = r.json()["result"]["fields"][field_name]
    assert (field["value"], field["needs_review"], field["reviewed"]["action"]) == (value, False, "confirm")
    assert "field_confirmed" in [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()]


def test_correcting_the_document_type(client):
    pack_id = load_demo(client, "pack_01_clean")
    r = review(client, pack_id, "noc.pdf", "document_type", action="correct", value="other")
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert (result["document_type"], result["document_type_needs_review"]) == ("other", False)
    # With its only NOC re-classed as "other", the pack is now missing a NOC
    assert "missing_document:noc" in [f["key"] for f in r.json()["changes"]["new"]]


def test_bad_reviews_are_rejected_and_change_nothing(client):
    pack_id = load_demo(client, "pack_01_clean")
    before = latest_result(client, pack_id, "noc.pdf")
    for field, body, status in [
        ("unit_number", {"action": "correct"}, 422),                          # correction without a value
        ("unit_number", {"action": "correct", "value": "   "}, 422),          # blank value
        ("colour", {"action": "confirm"}, 422),                               # unknown field
        ("document_type", {"action": "correct", "value": "invoice"}, 422),    # not a document type
        ("document_date", {"action": "correct", "value": "09/11/2026"}, 422), # must be YYYY-MM-DD
        ("unit_number", {"action": "delete"}, 422),                           # unknown action
    ]:
        assert review(client, pack_id, "noc.pdf", field, **body).status_code == status, (field, body)
    assert review(client, pack_id, "missing.pdf", "unit_number", action="confirm").status_code == 404
    assert latest_result(client, pack_id, "noc.pdf") == before


def test_replacing_a_file_starts_again_from_a_fresh_extraction(client):
    from conftest import SAMPLES, send
    pack_id = load_demo(client, "pack_02_unit_mismatch")
    assert review(client, pack_id, "noc.pdf", "tenant_name", action="confirm").status_code == 200
    r = send(client, "PUT", f"/packs/{pack_id}/documents/noc.pdf", SAMPLES / "replacements" / "pack_02_unit_mismatch" / "noc.pdf")
    assert r.status_code == 200, r.text
    doc = latest_result(client, pack_id, "noc.pdf")
    assert doc["version"] == 2 and doc["extraction"]["mode"] == "saved"
    assert "reviewed" not in doc["result"]["fields"]["tenant_name"]


def test_live_mode_keeps_azure_raw_answer_next_to_the_pdf(client, monkeypatch):
    raw_answer = {"status": "Succeeded", "result": {"analyzerId": "fitoutPermitPackV1", "contents": []}}

    def fake_extract_file(path, raw_out=None):
        if raw_out is not None:
            raw_out["raw"] = raw_answer
        return {"file_name": path.name, "document_type": "noc", "document_type_needs_review": False, "fields": {}}

    monkeypatch.setattr(settings, "extraction_mode", "live")
    monkeypatch.setattr(extraction.extract, "extract_file", fake_extract_file)
    pack_id = new_pack(client)
    r = client.post(f"/packs/{pack_id}/documents", files={"file": ("noc.pdf", b"%PDF-1.4 live test", "application/pdf")})
    assert r.status_code == 201, r.text
    assert "_azure_raw" not in r.json()["documents"][0]["result"]  # not stored in the handover result

    got = client.get(f"/packs/{pack_id}/documents/noc.pdf/azure-result")
    assert got.status_code == 200 and got.json() == raw_answer


def test_saved_mode_has_no_azure_result(client):
    pack_id = load_demo(client, "pack_01_clean")
    assert client.get(f"/packs/{pack_id}/documents/noc.pdf/azure-result").status_code == 404
