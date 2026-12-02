"""MediaPipe Face Landmarker wrapper and model download."""

from __future__ import annotations

import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .settings import FACE_MODEL_PATH, FACE_MODEL_URL


def ensure_model(path: Path = FACE_MODEL_PATH, url: str = FACE_MODEL_URL) -> Path:
    """Download the face landmark model (about 4 MB) if it is not there yet."""
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    print(f"Downloading face landmark model to {path} ...")
    try:
        with urllib.request.urlopen(url, timeout=60) as response, open(tmp, "wb") as out:
            shutil.copyfileobj(response, out)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(
            f"Could not download the face model ({exc}).\n"
            f"Download it manually from:\n  {url}\nand save it as:\n  {path}"
        ) from exc
    tmp.replace(path)
    return path


@dataclass
class FaceObservation:
    landmarks: np.ndarray  # (478, 2) pixel coordinates
    transform: np.ndarray | None  # 4x4 face pose matrix


class FaceLandmarker:
    """Tracks one face across video frames with the MediaPipe Tasks API."""

    def __init__(self, model_path: Path | None = None, video_mode: bool = True) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        self._video_mode = video_mode
        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(ensure_model(model_path or FACE_MODEL_PATH))),
            running_mode=vision.RunningMode.VIDEO if video_mode else vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_facial_transformation_matrixes=True,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)
        self._last_ts = -1

    def detect(self, frame_rgb: np.ndarray, timestamp_ms: int = 0) -> FaceObservation | None:
        """Return landmarks for the most prominent face, or ``None``."""
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame_rgb))
        if self._video_mode:
            # MediaPipe requires strictly increasing timestamps.
            timestamp_ms = max(int(timestamp_ms), self._last_ts + 1)
            self._last_ts = timestamp_ms
            result = self._landmarker.detect_for_video(image, timestamp_ms)
        else:
            result = self._landmarker.detect(image)
        if not result.face_landmarks:
            return None
        h, w = frame_rgb.shape[:2]
        points = np.array([[p.x * w, p.y * h] for p in result.face_landmarks[0]], dtype=np.float32)
        transform = None
        if result.facial_transformation_matrixes:
            transform = np.asarray(result.facial_transformation_matrixes[0], dtype=float)
        return FaceObservation(points, transform)

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> FaceLandmarker:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
