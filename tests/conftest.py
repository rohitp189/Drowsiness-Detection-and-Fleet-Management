import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drowsiness import db  # noqa: E402


@pytest.fixture
def engine(tmp_path):
    return db.get_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")


@pytest.fixture
def temp_database(tmp_path, monkeypatch):
    """Point DATABASE_URL at a fresh SQLite file for code that uses the default engine."""
    url = f"sqlite:///{(tmp_path / 'default.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    return db.get_engine(url)
