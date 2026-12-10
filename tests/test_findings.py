import smtplib
import socket
from pathlib import Path

import pytest

from conftest import SAMPLES, send

MISMATCH = "mismatch:unit_number:noc.pdf"


@pytest.fixture
def pack_02(client):
    """pack_02 loaded; returns (pack_id, id of its open unit mismatch)."""
    pack_id = client.post("/demo/load/pack_02_unit_mismatch").json()["pack_id"]
    (finding,) = client.get(f"/packs/{pack_id}/findings").json()
    assert (finding["key"], finding["status"]) == (MISMATCH, "open")
    return pack_id, finding["id"]


def audit(client, pack_id, since=0):
    return [(e["action"], e["target"], e["user"]) for e in client.get(f"/packs/{pack_id}/audit").json()][since:]


@pytest.fixture
def no_network(monkeypatch):
    """Any attempt to open a connection or an SMTP session fails the test."""
    def forbidden(*args, **kwargs):
        raise AssertionError("tried to send something over the network")

    for target, name in [(socket.socket, "connect"), (socket.socket, "connect_ex"), (socket, "create_connection"),
                         (smtplib, "SMTP"), (smtplib, "SMTP_SSL")]:
        monkeypatch.setattr(target, name, forbidden)


def test_the_no_network_guard_really_blocks_sending(no_network):
    with pytest.raises(AssertionError, match="tried to send"):
        smtplib.SMTP("localhost", 25)
    with pytest.raises(AssertionError, match="tried to send"):
        socket.create_connection(("example.invalid", 25))
    with pytest.raises(AssertionError, match="tried to send"):
        socket.socket().connect(("127.0.0.1", 25))


def test_explain_returns_the_explanation_and_is_audited(client, pack_02):
    pack_id, finding_id = pack_02
    before = len(audit(client, pack_id))
    r = client.post(f"/findings/{finding_id}/explain", headers={"X-User": "abrar"})
    assert r.status_code == 200, r.text
    assert r.json()["finding_id"] == finding_id
    assert r.json()["text"].startswith("[PLACEHOLDER]") and r.json()["citations"]
    assert audit(client, pack_id, before) == [("explanation_requested", finding_id, "abrar")]


def test_draft_then_approve_records_the_decision_and_sends_nothing(client, pack_02, no_network):
    pack_id, finding_id = pack_02
    r = client.post(f"/findings/{finding_id}/draft")
    assert r.status_code == 201, r.text
    draft = r.json()
    assert (draft["status"], draft["finding_id"]) == ("pending", finding_id)
    assert draft["subject"] and draft["body"] and draft["to"]
    assert [d["id"] for d in client.get(f"/findings/{finding_id}").json()["drafts"]] == [draft["id"]]

    before = len(audit(client, pack_id))
    r = client.post(f"/drafts/{draft['id']}/approve", json={"note": "Looks right"}, headers={"X-User": "akshay"})
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False
    assert (r.json()["status"], r.json()["decided_by"], r.json()["decision_note"]) == ("approved", "akshay", "Looks right")
    assert r.json()["decided_at"]
    assert audit(client, pack_id, before) == [("draft_approved", draft["id"], "akshay")]
    event = client.get(f"/packs/{pack_id}/audit").json()[-1]
    assert event["details"] == {"finding_id": finding_id, "note": "Looks right", "sent": False}

    # A decision cannot be changed or repeated
    assert client.post(f"/drafts/{draft['id']}/approve").status_code == 409
    assert client.post(f"/drafts/{draft['id']}/reject").status_code == 409
    assert client.get(f"/findings/{finding_id}").json()["drafts"][0]["status"] == "approved"


def test_reject_without_a_body_is_recorded(client, pack_02, no_network):
    pack_id, finding_id = pack_02
    draft_id = client.post(f"/findings/{finding_id}/draft").json()["id"]
    r = client.post(f"/drafts/{draft_id}/reject")
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["sent"], r.json()["decision_note"]) == ("rejected", False, None)
    assert audit(client, pack_id)[-1] == ("draft_rejected", draft_id, "coordinator")


def test_no_email_sending_code_in_the_backend():
    forbidden = ("smtplib", "sendmail", "send_message", "sendgrid", "azure.communication", "EmailClient", "mailto:")
    sources = list((Path(__file__).resolve().parent.parent / "api").rglob("*.py"))
    assert sources
    for path in sources:
        text = path.read_text(encoding="utf-8")
        assert not [word for word in forbidden if word.lower() in text.lower()], path


def test_resolve_needs_a_note_and_only_applies_to_open_findings(client, pack_02):
    pack_id, finding_id = pack_02
    assert client.post(f"/findings/{finding_id}/resolve", json={}).status_code == 422
    assert client.post(f"/findings/{finding_id}/resolve", json={"note": ""}).status_code == 422
    r = client.post(f"/findings/{finding_id}/resolve", json={"note": "Landlord confirmed unit 204 by phone"})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["resolution_note"]) == ("resolved", "Landlord confirmed unit 204 by phone")
    assert audit(client, pack_id)[-1] == ("finding_resolved", finding_id, "coordinator")
    assert client.post(f"/findings/{finding_id}/resolve", json={"note": "again"}).status_code == 409
    assert client.post(f"/findings/{finding_id}/draft").status_code == 409  # no drafts for resolved findings


def test_no_draft_for_a_cleared_finding(client, pack_02):
    pack_id, finding_id = pack_02
    send(client, "PUT", f"/packs/{pack_id}/documents/noc.pdf", SAMPLES / "replacements/pack_02_unit_mismatch/noc.pdf")
    assert client.get(f"/findings/{finding_id}").json()["status"] == "cleared"
    assert client.post(f"/findings/{finding_id}/draft").status_code == 409


def test_resolved_finding_stays_resolved_while_detected_then_clears_and_reopens(client, pack_02):
    pack_id, finding_id = pack_02
    client.post(f"/findings/{finding_id}/resolve", json={"note": "accepted by landlord"})

    def replace(folder, file_name):
        r = send(client, "PUT", f"/packs/{pack_id}/documents/{file_name}", SAMPLES / folder / "pack_02_unit_mismatch" / file_name)
        assert r.status_code == 200, r.text
        return {bucket: [f["key"] for f in found] for bucket, found in r.json()["changes"].items()}

    nothing = {"cleared": [], "still_open": [], "new": [], "reopened": []}
    assert replace("packs", "drawing_A-101.pdf") == nothing  # still detected: stays resolved, not reported as open
    assert client.get(f"/findings/{finding_id}").json()["status"] == "resolved"
    assert replace("replacements", "noc.pdf") == {**nothing, "cleared": [MISMATCH]}
    assert replace("packs", "noc.pdf") == {**nothing, "reopened": [MISMATCH]}
    finding = client.get(f"/findings/{finding_id}").json()
    assert (finding["status"], finding["resolution_note"]) == ("open", "accepted by landlord")


def test_unknown_finding_and_draft_are_404(client):
    assert client.get("/findings/fnd_missing").status_code == 404
    assert client.post("/findings/fnd_missing/explain").status_code == 404
    assert client.post("/findings/fnd_missing/draft").status_code == 404
    assert client.post("/findings/fnd_missing/resolve", json={"note": "x"}).status_code == 404
    assert client.post("/drafts/drf_missing/approve").status_code == 404
    assert client.post("/drafts/drf_missing/reject").status_code == 404
