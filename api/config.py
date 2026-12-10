"""Backend settings, read from environment variables (and `.env` in the repo root).

Every setting has a safe offline default, so the API runs with no Azure access at all.
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")

EXTRACTION_MODES = ("saved", "live")
STORAGE_MODES = ("local", "blob")


@dataclass
class Settings:
    extraction_mode: str
    storage_mode: str
    local_storage_dir: Path
    blob_connection_string: str
    blob_container: str
    database_url: str
    appinsights_connection_string: str
    # Read-only inputs used by saved mode and the demo loader
    samples_dir: Path = REPO_ROOT / "samples"
    data_dir: Path = REPO_ROOT / "data"


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def _sqlite_from_repo_root(url: str) -> str:
    """A relative SQLite path is relative to the repo root (like LOCAL_STORAGE_DIR), not the current folder."""
    prefix = "sqlite:///"
    if url.startswith(prefix) and url != prefix + ":memory:":
        return prefix + _resolve(url[len(prefix):]).as_posix()
    return url


def load_settings() -> Settings:
    extraction_mode = os.getenv("EXTRACTION_MODE", "saved").strip().lower() or "saved"
    storage_mode = os.getenv("STORAGE_MODE", "local").strip().lower() or "local"
    if extraction_mode not in EXTRACTION_MODES:
        raise ValueError(f"EXTRACTION_MODE must be one of {EXTRACTION_MODES}, got {extraction_mode!r}")
    if storage_mode not in STORAGE_MODES:
        raise ValueError(f"STORAGE_MODE must be one of {STORAGE_MODES}, got {storage_mode!r}")
    return Settings(
        extraction_mode=extraction_mode,
        storage_mode=storage_mode,
        local_storage_dir=_resolve(os.getenv("LOCAL_STORAGE_DIR", "storage")),
        blob_connection_string=os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip(),
        blob_container=os.getenv("AZURE_STORAGE_CONTAINER", "permit-packs").strip() or "permit-packs",
        database_url=_sqlite_from_repo_root(os.getenv("DATABASE_URL", "").strip() or "sqlite:///fitout.db"),
        appinsights_connection_string=os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip(),
    )


settings = load_settings()
