import pytest

from api.config import REPO_ROOT, load_settings


def test_defaults_are_offline_and_paths_are_from_the_repo_root(monkeypatch):
    for name in ("EXTRACTION_MODE", "STORAGE_MODE", "LOCAL_STORAGE_DIR", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    s = load_settings()
    assert (s.extraction_mode, s.storage_mode) == ("saved", "local")
    assert s.local_storage_dir == REPO_ROOT / "storage"
    assert s.database_url == f"sqlite:///{(REPO_ROOT / 'fitout.db').as_posix()}"


def test_absolute_and_non_sqlite_database_urls_are_kept(monkeypatch, tmp_path):
    absolute = f"sqlite:///{(tmp_path / 'x.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", absolute)
    assert load_settings().database_url == absolute
    monkeypatch.setenv("DATABASE_URL", "postgresql://host/db")
    assert load_settings().database_url == "postgresql://host/db"


def test_unknown_mode_is_rejected(monkeypatch):
    monkeypatch.setenv("EXTRACTION_MODE", "magic")
    with pytest.raises(ValueError):
        load_settings()
