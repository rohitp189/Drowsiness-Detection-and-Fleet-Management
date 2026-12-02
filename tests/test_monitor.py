"""End-to-end checks of the video pipeline (need the MediaPipe model file)."""

import cv2
import numpy as np
import pytest

from drowsiness.settings import FACE_MODEL_PATH

pytestmark = pytest.mark.skipif(not FACE_MODEL_PATH.exists(), reason="face model not downloaded")


def write_video(path, frames, fps=15):
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in frames:
        writer.write(f)
    writer.release()


def test_video_without_a_face(tmp_path):
    from drowsiness.monitor import run

    video = tmp_path / "empty.mp4"
    write_video(video, [np.full((240, 320, 3), 60, np.uint8)] * 75)  # 5 s
    summary, started, ended = run(video=str(video), headless=True, sound=False)
    assert summary.monitored_s == 0
    assert summary.face_lost == 1
    assert ended >= started


def test_hud_draws_on_frame():
    from drowsiness.detector import DrowsinessDetector
    from drowsiness.geometry import FaceMetrics
    from drowsiness.overlay import draw_hud

    det = DrowsinessDetector()
    frame = np.zeros((540, 960, 3), np.uint8)
    result = det.update(FaceMetrics(ear=0.3, mar=0.1), 0.0)
    out = draw_hud(frame, result, det.summary(), fps=30.0)
    assert out.shape == (540, 960, 3)
    assert out.any()


def test_missing_video_reports_error(tmp_path):
    from drowsiness.monitor import main

    assert main(["--video", str(tmp_path / "nope.mp4"), "--headless", "--no-sound"]) == 1
