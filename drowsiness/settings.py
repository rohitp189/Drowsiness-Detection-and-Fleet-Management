"""Project paths and runtime settings.

Settings come from environment variables, optionally loaded from a ``.env``
file in the project root (see ``.env.example``). Nothing secret is stored in
the code.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"

load_dotenv(ROOT / ".env")

FACE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
FACE_MODEL_PATH = Path(os.getenv("DDS_FACE_MODEL", MODELS_DIR / "face_landmarker.task"))

ALERT_SOUND = ASSETS_DIR / "alert.mp3"
WARNING_SOUND = ASSETS_DIR / "warning.mp3"


def database_url() -> str:
    """Return the SQLAlchemy database URL.

    Defaults to a local SQLite file so the project runs with zero setup.
    Set ``DATABASE_URL`` to use MySQL instead, for example
    ``mysql+mysqlconnector://user:password@localhost/drowsiness_detection``.
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(DATA_DIR / 'drowsiness.db').as_posix()}"
