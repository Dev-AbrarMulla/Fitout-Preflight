"""File storage: a local folder (default) or Azure Blob Storage. Writes never overwrite."""
from functools import cache
from pathlib import Path, PurePosixPath

from api.config import settings


def version_key(pack_id: str, file_name: str, version: int) -> str:
    """Where one version of one file is stored, e.g. pk_1/noc.pdf/v2/noc.pdf."""
    return f"{pack_id}/{file_name}/v{version}/{file_name}"


def raw_result_key(pack_id: str, file_name: str, version: int) -> str:
    """Where Azure's full answer for one version is kept (live mode only), next to the PDF."""
    return f"{pack_id}/{file_name}/v{version}/azure_result.json"


def _check_key(key: str) -> str:
    path = PurePosixPath(key)
    if path.is_absolute() or not path.parts or any(p == ".." or "\\" in p or ":" in p for p in path.parts):
        raise ValueError(f"Invalid storage key: {key!r}")
    return key


class LocalStorage:
    mode = "local"

    def __init__(self, root: Path):
        self.root = root

    def save(self, key: str, data: bytes) -> None:
        """Write a new file. Raises FileExistsError instead of overwriting."""
        path = self.root / _check_key(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as f:
            f.write(data)

    def read(self, key: str) -> bytes:
        return (self.root / _check_key(key)).read_bytes()


class BlobStorage:
    """Azure Blob Storage. The container must already exist (see docs/deployment.md)."""

    mode = "blob"

    def __init__(self, connection_string: str, container: str):
        from azure.storage.blob import BlobServiceClient

        if not connection_string:
            raise RuntimeError("STORAGE_MODE=blob needs AZURE_STORAGE_CONNECTION_STRING")
        self.container = BlobServiceClient.from_connection_string(connection_string).get_container_client(container)

    def save(self, key: str, data: bytes) -> None:
        from azure.core.exceptions import ResourceExistsError

        try:
            self.container.upload_blob(_check_key(key), data, overwrite=False)
        except ResourceExistsError as e:
            raise FileExistsError(key) from e

    def read(self, key: str) -> bytes:
        return self.container.download_blob(_check_key(key)).readall()


@cache
def get_storage() -> LocalStorage | BlobStorage:
    if settings.storage_mode == "blob":
        return BlobStorage(settings.blob_connection_string, settings.blob_container)
    return LocalStorage(settings.local_storage_dir)
