from conftest import SAMPLES, new_pack, send

ORIGINAL = SAMPLES / "packs/pack_02_unit_mismatch/noc.pdf"
REPLACEMENT = SAMPLES / "replacements/pack_02_unit_mismatch/noc.pdf"


def test_replace_keeps_every_version_and_reads_the_new_file(client):
    pack_id = new_pack(client)
    send(client, "POST", f"/packs/{pack_id}/documents", ORIGINAL)
    r = send(client, "PUT", f"/packs/{pack_id}/documents/noc.pdf", REPLACEMENT, name="noc_corrected.pdf")
    assert r.status_code == 200, r.text
    assert (r.json()["file_name"], r.json()["version"]) == ("noc.pdf", 2)  # keeps its name in the pack
    assert r.json()["extraction"]["source"] == "extracted_replacements/pack_02_unit_mismatch.json"
    assert r.json()["result"]["fields"]["unit_number"]["normalized"] == "204"

    versions = client.get(f"/packs/{pack_id}/documents/noc.pdf/versions").json()
    assert [v["version"] for v in versions] == [1, 2]

    url = f"/packs/{pack_id}/documents/noc.pdf/file"
    assert client.get(url, params={"version": 1}).content == ORIGINAL.read_bytes()
    assert client.get(url, params={"version": 2}).content == REPLACEMENT.read_bytes()
    latest = client.get(url)
    assert latest.content == REPLACEMENT.read_bytes()
    assert latest.headers["content-type"] == "application/pdf"
    assert client.get(url, params={"version": 99}).status_code == 404
    assert client.get(url, params={"version": 0}).status_code == 404

    pack = client.get(f"/packs/{pack_id}").json()
    assert [(d["file_name"], d["version"]) for d in pack["documents"]] == [("noc.pdf", 2)]
    # The pack only has a NOC, so 3 documents are missing; replacing the NOC leaves them open (no events).
    actions = [e["action"] for e in client.get(f"/packs/{pack_id}/audit").json()]
    assert actions == ["pack_created", "document_uploaded", "extraction_completed", *["finding_opened"] * 3, "checks_run",
                       "document_replaced", "extraction_completed", "checks_run"]
    changes = {bucket: len(found) for bucket, found in r.json()["changes"].items()}
    assert changes == {"cleared": 0, "still_open": 3, "new": 0, "reopened": 0}


def test_replacing_a_missing_document_is_404(client):
    pack_id = new_pack(client)
    assert send(client, "PUT", f"/packs/{pack_id}/documents/noc.pdf", REPLACEMENT).status_code == 404
    assert client.get(f"/packs/{pack_id}/documents/noc.pdf/versions").status_code == 404


def test_failed_replacement_keeps_the_previous_version(client):
    pack_id = new_pack(client)
    send(client, "POST", f"/packs/{pack_id}/documents", ORIGINAL)
    r = client.put(f"/packs/{pack_id}/documents/noc.pdf", files={"file": ("noc.pdf", b"%PDF-1.4 unknown", "application/pdf")})
    assert r.status_code == 422
    assert [v["version"] for v in client.get(f"/packs/{pack_id}/documents/noc.pdf/versions").json()] == [1]
