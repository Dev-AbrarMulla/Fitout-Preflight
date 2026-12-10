"""Test setup: offline modes, and a throwaway database and storage folder.

The environment is set before `api` is imported, so the app never touches fitout.db or storage/.
"""
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="fitout-tests-"))
os.environ.update(
    EXTRACTION_MODE="saved",
    STORAGE_MODE="local",
    LOCAL_STORAGE_DIR=str(_TMP / "storage"),
    DATABASE_URL=f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    APPLICATIONINSIGHTS_CONNECTION_STRING="",
)

import pytest  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from api.main import app

    with TestClient(app) as c:  # runs start-up (creates tables)
        yield c


def new_pack(client, sample_pack_id=None, name="Test pack"):
    r = client.post("/packs", json={"name": name, "sample_pack_id": sample_pack_id})
    assert r.status_code == 201, r.text
    return r.json()["pack_id"]


def send(client, method, url, pdf: Path, name=None):
    return client.request(method, url, files={"file": (name or pdf.name, pdf.read_bytes(), "application/pdf")})
