import json

from conftest import SAMPLES, new_pack, send

PACK = SAMPLES / "packs" / "pack_01_clean"


def test_create_pack_upload_four_documents_one_by_one_and_read_details(client):
    pack_id = new_pack(client)
    pdfs = sorted(PACK.glob("*.pdf"))
    assert len(pdfs) == 4
    for pdf in pdfs:
        r = send(client, "POST", f"/packs/{pack_id}/documents", pdf)
        assert r.status_code == 201, r.text
        (doc,) = r.json()["documents"]
        assert (doc["file_name"], doc["version"], doc["extraction"]["mode"]) == (pdf.name, 1, "saved")

    pack = client.get(f"/packs/{pack_id}").json()
    saved = {d["file_name"]: d for d in json.loads((SAMPLES.parent / "data/extracted/pack_01_clean.json").read_text(encoding="utf-8"))["documents"]}
    assert {d["file_name"]: d["result"] for d in pack["documents"]} == saved
    assert pack_id in [p["id"] for p in client.get("/packs").json()]
    assert client.get(f"/packs/{pack_id}/findings").status_code == 200

    # One file at a time: the checks run after each upload, so the not-yet-uploaded types open and then clear.
    events = [(e["action"], e["target"] if e["action"].startswith("document") else e["details"].get("key"))
              for e in client.get(f"/packs/{pack_id}/audit").json()]
    assert events == [
        ("pack_created", None),
        ("document_uploaded", "appointment_letter.pdf"), ("extraction_completed", None),
        ("finding_opened", "missing_document:ejari"), ("finding_opened", "missing_document:noc"),
        ("finding_opened", "missing_document:drawing"), ("checks_run", None),
        ("document_uploaded", "drawing_A-101.pdf"), ("extraction_completed", None),
        ("finding_cleared", "missing_document:drawing"), ("checks_run", None),
        ("document_uploaded", "ejari.pdf"), ("extraction_completed", None),
        ("finding_cleared", "missing_document:ejari"), ("checks_run", None),
        ("document_uploaded", "noc.pdf"), ("extraction_completed", None),
        ("finding_cleared", "missing_document:noc"), ("checks_run", None),
    ]
    assert client.get(f"/packs/{pack_id}/findings", params={"status": "open"}).json() == []


def test_multi_file_upload_runs_the_checks_once(client):
    pack_id = new_pack(client)
    pdfs = sorted(PACK.glob("*.pdf"))
    r = client.post(f"/packs/{pack_id}/documents", files=[("file", (p.name, p.read_bytes(), "application/pdf")) for p in pdfs])
    assert r.status_code == 201, r.text
    assert [(d["file_name"], d["version"]) for d in r.json()["documents"]] == [(p.name, 1) for p in pdfs]
    assert r.json()["changes"] == {"cleared": [], "still_open": [], "new": [], "reopened": []}
    assert client.get(f"/packs/{pack_id}/findings").json() == []  # no "missing document" findings in between
    actions = [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()]
    assert actions == ["pack_created"] + ["document_uploaded", "extraction_completed"] * 4 + ["checks_run"]


def test_multi_file_upload_stores_nothing_if_any_file_is_rejected(client):
    pack_id = new_pack(client)
    url = f"/packs/{pack_id}/documents"
    good = ("file", ("noc.pdf", (PACK / "noc.pdf").read_bytes(), "application/pdf"))
    for bad, status in [
        (("file", ("../x.pdf", b"%PDF-1.4", "application/pdf")), 422),           # bad name
        (("file", ("ejari.pdf", b"%PDF-1.4 unknown", "application/pdf")), 422),  # no saved extraction
        (good, 422),                                                             # same name twice
    ]:
        assert client.post(url, files=[good, bad]).status_code == status
    assert client.get(f"/packs/{pack_id}").json()["documents"] == []
    send(client, "POST", url, PACK / "noc.pdf")
    ejari = ("file", ("ejari.pdf", (PACK / "ejari.pdf").read_bytes(), "application/pdf"))
    assert client.post(url, files=[ejari, good]).status_code == 409  # noc.pdf is already in the pack
    assert [d["file_name"] for d in client.get(f"/packs/{pack_id}").json()["documents"]] == ["noc.pdf"]


def test_user_header_is_written_to_the_audit_log(client):
    r = client.post("/packs", json={"name": "x"}, headers={"X-User": "abrar"})
    events = client.get(f"/packs/{r.json()['pack_id']}/audit").json()
    assert [(e["action"], e["user"]) for e in events] == [("pack_created", "abrar")]


def test_unknown_pack_is_404(client):
    assert client.get("/packs/pk_missing").status_code == 404
    assert send(client, "POST", "/packs/pk_missing/documents", PACK / "noc.pdf").status_code == 404


def test_unknown_sample_pack_id_is_rejected(client):
    for bad in ("pack_99", "../data", "holdout"):
        assert client.post("/packs", json={"name": "x", "sample_pack_id": bad}).status_code == 422


def test_bad_file_names_and_non_pdfs_are_rejected_and_nothing_is_stored(client):
    pack_id = new_pack(client)
    url = f"/packs/{pack_id}/documents"
    for name in ("../noc.pdf", "a/noc.pdf", "a\\noc.pdf", "noc.txt", "..pdf", " noc.pdf", "C:noc.pdf"):
        assert send(client, "POST", url, PACK / "noc.pdf", name=name).status_code == 422, name
    r = client.post(url, files={"file": ("noc.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 422
    assert client.get(f"/packs/{pack_id}").json()["documents"] == []


def test_uploading_the_same_name_twice_is_409(client):
    pack_id = new_pack(client)
    assert send(client, "POST", f"/packs/{pack_id}/documents", PACK / "noc.pdf").status_code == 201
    assert send(client, "POST", f"/packs/{pack_id}/documents", PACK / "noc.pdf").status_code == 409


def test_pdf_without_saved_result_is_422_and_nothing_is_stored(client):
    pack_id = new_pack(client)
    r = client.post(f"/packs/{pack_id}/documents", files={"file": ("noc.pdf", b"%PDF-1.4 unknown", "application/pdf")})
    assert r.status_code == 422
    assert "No saved extraction" in r.json()["detail"]
    assert client.get(f"/packs/{pack_id}").json()["documents"] == []
    assert [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()] == ["pack_created"]


def test_sample_pack_id_lets_a_renamed_unknown_pdf_be_found_by_name(client):
    pack_id = new_pack(client, sample_pack_id="pack_02_unit_mismatch")
    r = client.post(f"/packs/{pack_id}/documents", files={"file": ("noc.pdf", b"%PDF-1.4 rescanned", "application/pdf")})
    assert r.status_code == 201, r.text
    assert r.json()["documents"][0]["extraction"]["source"] == "extracted/pack_02_unit_mismatch.json"
