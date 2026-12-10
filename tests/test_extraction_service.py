import json

import pytest

import extraction.extract
from api import extraction_service as ext
from api.config import settings


def saved_docs(folder, pack_id):
    data = json.loads((settings.data_dir / folder / f"{pack_id}.json").read_text(encoding="utf-8"))
    return {d["file_name"]: d for d in data["documents"]}


@pytest.mark.parametrize("samples, extracted", [("packs", "extracted"), ("replacements", "extracted_replacements")])
def test_every_sample_pdf_maps_to_its_own_saved_result(samples, extracted):
    pdfs = sorted((settings.samples_dir / samples).glob("*/*.pdf"))
    assert pdfs
    for pdf in pdfs:
        doc, source, _ = ext.extract(pdf.read_bytes(), pdf.name)
        assert doc == saved_docs(extracted, pdf.parent.name)[pdf.name], pdf
        assert source == f"{extracted}/{pdf.parent.name}.json"


def test_renamed_upload_is_found_by_content_and_keeps_the_uploaded_name():
    pdf = settings.samples_dir / "packs/pack_02_unit_mismatch/noc.pdf"
    doc, _, _ = ext.extract(pdf.read_bytes(), "landlord_noc.pdf")
    assert doc["file_name"] == "landlord_noc.pdf"
    assert doc["fields"] == saved_docs("extracted", "pack_02_unit_mismatch")["noc.pdf"]["fields"]


def test_fallback_by_sample_pack_and_file_name():
    pack = "pack_02_unit_mismatch"
    original, _, _ = ext.extract(b"unknown bytes", "noc.pdf", sample_pack_id=pack)
    replacement, _, _ = ext.extract(b"unknown bytes", "noc.pdf", sample_pack_id=pack, replacement=True)
    assert original == saved_docs("extracted", pack)["noc.pdf"]
    assert replacement == saved_docs("extracted_replacements", pack)["noc.pdf"]


@pytest.mark.parametrize("sample_pack_id", [None, "pack_99_unknown", "../data", "holdout"])
def test_no_saved_result_is_a_clear_422(sample_pack_id):
    with pytest.raises(ext.ExtractionError) as err:
        ext.extract(b"unknown bytes", "noc.pdf", sample_pack_id=sample_pack_id)
    assert err.value.status_code == 422
    assert "No saved extraction" in str(err.value)


def test_sample_pack_ids_are_the_8_building_packs():
    assert len(ext.sample_pack_ids()) == 8
    assert all(p.startswith("pack_0") for p in ext.sample_pack_ids())


def test_live_mode_calls_extract_file_once_with_the_uploaded_bytes(monkeypatch):
    calls = []

    def fake_extract_file(path, raw_out=None):
        calls.append((path.name, path.read_bytes()))
        return {"file_name": path.name, "document_type": "noc", "fields": {}}

    monkeypatch.setattr(settings, "extraction_mode", "live")
    monkeypatch.setattr(extraction.extract, "extract_file", fake_extract_file)
    doc, source, duration_ms = ext.extract(b"%PDF-1.4 new", "noc.pdf")
    assert calls == [("noc.pdf", b"%PDF-1.4 new")]
    assert (doc["file_name"], source) == ("noc.pdf", "live")
    assert duration_ms >= 0


def test_live_mode_failure_is_a_502(monkeypatch):
    def broken(path, raw_out=None):
        raise KeyError("AZURE_CU_ENDPOINT")

    monkeypatch.setattr(settings, "extraction_mode", "live")
    monkeypatch.setattr(extraction.extract, "extract_file", broken)
    with pytest.raises(ext.LiveExtractionError) as err:
        ext.extract(b"x", "noc.pdf")
    assert err.value.status_code == 502
