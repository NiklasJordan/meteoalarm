import pytest


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Keep tests from reading or writing the user's saved feed list."""
    monkeypatch.setenv("METEOALARM_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path / "cache"
