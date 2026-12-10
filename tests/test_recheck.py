import json
import types

import pytest

from api import integrations, pipeline
from api.config import settings
from conftest import SAMPLES, new_pack, send


def load_demo(client, sample_pack_id, with_replacement=False):
    r = client.post(f"/demo/load/{sample_pack_id}", params={"with_replacement": with_replacement})
    assert r.status_code == 201, r.text
    return r.json()


def keys(findings):
    return sorted(f["key"] for f in findings)


def open_keys(client, pack_id):
    return keys(client.get(f"/packs/{pack_id}/findings", params={"status": "open"}).json())


def replace(client, pack_id, folder, sample_pack_id, file_name):
    r = send(client, "PUT", f"/packs/{pack_id}/documents/{file_name}", SAMPLES / folder / sample_pack_id / file_name)
    assert r.status_code == 200, r.text
    return {bucket: keys(found) for bucket, found in r.json()["changes"].items()}


@pytest.mark.parametrize("sample_pack_id", sorted(p.name for p in (SAMPLES / "packs").iterdir() if p.is_dir()))
def test_api_findings_equal_the_active_checks_on_saved_data(client, sample_pack_id):
    pack_id = load_demo(client, sample_pack_id)["pack_id"]
    saved = json.loads((settings.data_dir / "extracted" / f"{sample_pack_id}.json").read_text(encoding="utf-8"))
    expected = {f["finding_id"]: f for f in integrations.run_checks(saved)}
    stored = {f["key"]: f for f in client.get(f"/packs/{pack_id}/findings").json()}
    assert stored.keys() == expected.keys()
    for key, f in stored.items():
        assert f["status"] == "open"
        assert {k: f[k] for k in ("type", "field", "documents", "values", "detail", "needs_review")} == \
               {k: expected[key][k] for k in ("type", "field", "documents", "values", "detail", "needs_review")}


def test_pack_02_corrected_noc_clears_the_unit_mismatch_and_the_wrong_one_reopens_it(client):
    pack_id = load_demo(client, "pack_02_unit_mismatch")["pack_id"]
    mismatch = "mismatch:unit_number:noc.pdf"
    assert open_keys(client, pack_id) == [mismatch]
    row_id = client.get(f"/packs/{pack_id}/findings").json()[0]["id"]

    assert replace(client, pack_id, "replacements", "pack_02_unit_mismatch", "noc.pdf") == \
        {"cleared": [mismatch], "still_open": [], "new": [], "reopened": []}
    assert open_keys(client, pack_id) == []
    assert client.get(f"/packs/{pack_id}/findings").json()[0]["status"] == "cleared"

    # Put the wrong NOC back: the same finding (same row) reopens
    assert replace(client, pack_id, "packs", "pack_02_unit_mismatch", "noc.pdf") == \
        {"cleared": [], "still_open": [], "new": [], "reopened": [mismatch]}
    (finding,) = client.get(f"/packs/{pack_id}/findings").json()
    assert (finding["id"], finding["status"]) == (row_id, "open")

    actions = [(e["action"], e["target"]) for e in client.get(f"/packs/{pack_id}/audit").json()]
    assert actions[-8:] == [
        ("document_replaced", "noc.pdf"), ("extraction_completed", "noc.pdf"), ("finding_cleared", row_id), ("checks_run", None),
        ("document_replaced", "noc.pdf"), ("extraction_completed", "noc.pdf"), ("finding_reopened", row_id), ("checks_run", None),
    ]


def test_pack_04_new_drawing_clears_the_outdated_revision(client):
    pack_id = load_demo(client, "pack_04_old_revision")["pack_id"]
    assert replace(client, pack_id, "replacements", "pack_04_old_revision", "drawing_A-101.pdf") == \
        {"cleared": ["outdated_revision:drawing_A-101.pdf"], "still_open": [], "new": [], "reopened": []}
    assert open_keys(client, pack_id) == []


def test_pack_01_new_drawing_opens_tenant_and_revision_issues(client):
    pack_id = load_demo(client, "pack_01_clean")["pack_id"]
    assert open_keys(client, pack_id) == []
    assert replace(client, pack_id, "replacements", "pack_01_clean", "drawing_A-101.pdf") == {
        "cleared": [], "still_open": [], "reopened": [],
        "new": ["mismatch:tenant_name:drawing_A-101.pdf", "outdated_revision:drawing_A-101.pdf"],
    }


def test_unrelated_replacement_keeps_findings_still_open(client):
    pack_id = load_demo(client, "pack_02_unit_mismatch")["pack_id"]
    assert replace(client, pack_id, "packs", "pack_02_unit_mismatch", "drawing_A-101.pdf") == \
        {"cleared": [], "still_open": ["mismatch:unit_number:noc.pdf"], "new": [], "reopened": []}


def test_replacement_extracts_only_the_new_file_once(client, monkeypatch):
    pack_id = load_demo(client, "pack_02_unit_mismatch")["pack_id"]
    calls = []

    def counting_extract(data, file_name, *args, **kwargs):
        calls.append(file_name)
        return real_extract(data, file_name, *args, **kwargs)

    real_extract = pipeline.extract
    monkeypatch.setattr(pipeline, "extract", counting_extract)
    replace(client, pack_id, "replacements", "pack_02_unit_mismatch", "noc.pdf")
    assert calls == ["noc.pdf"]


def test_broken_checks_module_changes_nothing(client, monkeypatch):
    pack_id = new_pack(client)
    monkeypatch.setattr(integrations, "_checks", types.SimpleNamespace(run_checks=lambda pack: [{"finding_id": ""}]))
    r = send(client, "POST", f"/packs/{pack_id}/documents", SAMPLES / "packs/pack_01_clean/noc.pdf")
    assert r.status_code == 500
    assert "run_checks returned" in r.json()["detail"]
    assert client.get(f"/packs/{pack_id}").json()["documents"] == []
    assert [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()] == ["pack_created"]


def test_demo_load_with_replacement(client):
    body = load_demo(client, "pack_02_unit_mismatch", with_replacement=True)
    assert [d["file_name"] for d in body["upload"]["documents"]] == ["appointment_letter.pdf", "drawing_A-101.pdf", "ejari.pdf", "noc.pdf"]
    assert keys(body["upload"]["changes"]["new"]) == ["mismatch:unit_number:noc.pdf"]
    (step,) = body["replacements"]
    assert step["documents"] == [{"file_name": "noc.pdf", "version": 2}]
    assert keys(step["changes"]["cleared"]) == ["mismatch:unit_number:noc.pdf"]
    events = client.get(f"/packs/{body['pack_id']}/audit").json()
    assert events[0]["action"] == "demo_loaded"


def test_demo_load_rejects_unknown_packs_and_missing_replacements(client):
    before = len(client.get("/packs").json())
    assert client.post("/demo/load/pack_99").status_code == 404
    assert client.post("/demo/load/holdout").status_code == 404
    assert client.post("/demo/load/pack_03_missing_noc", params={"with_replacement": True}).status_code == 404
    assert len(client.get("/packs").json()) == before  # nothing created
