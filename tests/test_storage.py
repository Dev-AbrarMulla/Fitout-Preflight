import pytest
from azure.core.exceptions import ResourceExistsError

from api.storage import BlobStorage, LocalStorage, version_key


def test_local_keeps_every_version_and_never_overwrites(tmp_path):
    store = LocalStorage(tmp_path)
    v1, v2 = version_key("pk_1", "noc.pdf", 1), version_key("pk_1", "noc.pdf", 2)
    store.save(v1, b"first")
    store.save(v2, b"second")
    with pytest.raises(FileExistsError):
        store.save(v1, b"overwrite attempt")
    assert store.read(v1) == b"first"
    assert store.read(v2) == b"second"


@pytest.mark.parametrize("key", ["../x.pdf", "pk_1/../../x.pdf", "/etc/x.pdf", "C:/x.pdf", "pk_1\\..\\x.pdf", ""])
def test_local_rejects_keys_outside_the_storage_folder(tmp_path, key):
    with pytest.raises(ValueError):
        LocalStorage(tmp_path).save(key, b"x")


class FakeContainer:
    """Behaves like azure ContainerClient for upload_blob(overwrite=False)."""

    def __init__(self):
        self.blobs = {}

    def upload_blob(self, name, data, overwrite):
        assert overwrite is False
        if name in self.blobs:
            raise ResourceExistsError("exists")
        self.blobs[name] = data


def test_blob_never_overwrites():
    store = BlobStorage.__new__(BlobStorage)  # skip __init__: no Azure connection in tests
    store.container = FakeContainer()
    store.save("pk_1/noc.pdf/v1/noc.pdf", b"first")
    with pytest.raises(FileExistsError):
        store.save("pk_1/noc.pdf/v1/noc.pdf", b"again")
    assert store.container.blobs == {"pk_1/noc.pdf/v1/noc.pdf": b"first"}


def test_blob_mode_requires_connection_string():
    with pytest.raises(RuntimeError):
        BlobStorage("", "permit-packs")
