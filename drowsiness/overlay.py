"""Heads-up display drawn on top of the camera frame (OpenCV, BGR colours)."""

from __future__ import annotations

import cv2
import numpy as np

from .detector import FrameResult, SessionSummary, Status
from .geometry import LEFT_EYE_OUTLINE, MOUTH_OUTLINE, RIGHT_EYE_OUTLINE

FONT = cv2.FONT_HERSHEY_SIMPLEX
WHITE = (245, 245, 245)
MUTED = (175, 175, 175)
GREEN = (90, 200, 80)
AMBER = (0, 170, 255)
RED = (70, 70, 255)
GREY = (150, 150, 150)

STATUS_COLOURS = {
    Status.CALIBRATING: GREY,
    Status.ALERT: GREEN,
    Status.FATIGUE: AMBER,
    Status.DISTRACTED: AMBER,
    Status.NO_FACE: AMBER,
    Status.DROWSY: RED,
}


def _panel(frame: np.ndarray, x: int, y: int, w: int, h: int, alpha: float = 0.6) -> None:
    roi = frame[y : y + h, x : x + w]
    if roi.size:
        frame[y : y + h, x : x + w] = (roi * (1 - alpha)).astype(np.uint8)


def _text(frame, text, org, scale=0.5, colour=WHITE, thickness=1) -> None:
    cv2.putText(frame, text, org, FONT, scale, colour, thickness, cv2.LINE_AA)


def _bar(frame, x, y, w, value, maximum, colour, marker=None) -> None:
    cv2.rectangle(frame, (x, y), (x + w, y + 6), (70, 70, 70), -1)
    fill = int(w * max(0.0, min(value / maximum, 1.0)))
    cv2.rectangle(frame, (x, y), (x + fill, y + 6), colour, -1)
    if marker is not None:
        mx = x + int(w * max(0.0, min(marker / maximum, 1.0)))
        cv2.line(frame, (mx, y - 3), (mx, y + 9), WHITE, 1)


def draw_face(frame: np.ndarray, landmarks: np.ndarray, colour) -> None:
    for outline in (LEFT_EYE_OUTLINE, RIGHT_EYE_OUTLINE, MOUTH_OUTLINE):
        pts = landmarks[list(outline)].astype(np.int32)
        cv2.polylines(frame, [pts], True, colour, 1, cv2.LINE_AA)


def draw_hud(
    frame: np.ndarray,
    result: FrameResult,
    summary: SessionSummary,
    fps: float,
    muted: bool = False,
    flash: bool = False,
) -> np.ndarray:
    h, w = frame.shape[:2]
    colour = STATUS_COLOURS[result.status]

    # Status banner.
    _panel(frame, 0, 0, w, 44, 0.55)
    label = result.status.value
    if result.status is Status.CALIBRATING:
        label = "Calibrating - look ahead with eyes open"
    _text(frame, label, (14, 29), 0.8, colour, 2)
    _text(frame, f"{fps:4.1f} FPS" + ("  MUTED" if muted else ""), (w - 150, 28), 0.5, MUTED)
    if result.status is Status.CALIBRATING:
        cv2.rectangle(frame, (0, 41), (int(w * result.calibration_progress), 44), GREY, -1)

    # Metrics panel.
    px, py, pw = 10, 56, 220
    _panel(frame, px, py, pw, 250)
    x, y = px + 12, py + 24
    m = result.metrics
    if m is not None:
        _text(frame, f"Eyes (EAR)  {m.ear:.2f}", (x, y))
        _bar(frame, x, y + 8, pw - 24, m.ear, 0.4, RED if result.eyes_closed else GREEN, result.ear_threshold)
        _text(frame, f"Mouth (MAR) {m.mar:.2f}", (x, y + 38))
        _bar(frame, x, y + 46, pw - 24, m.mar, 1.0, AMBER if m.mar > 0.6 else GREEN, 0.6)
        _text(frame, f"Head  pitch {m.pitch:+5.1f}  yaw {m.yaw:+5.1f}", (x, y + 76), 0.45, MUTED)
    else:
        _text(frame, "No face in view", (x, y), 0.5, AMBER)
    perclos = "--" if result.perclos is None else f"{result.perclos * 100:4.1f}%"
    _text(frame, f"PERCLOS (60s) {perclos}", (x, y + 102))
    if result.closed_for > 0:
        _text(frame, f"Eyes closed {result.closed_for:.1f}s", (x, y + 124), 0.5, RED)

    counts = [
        ("Blinks/closures", summary.eye_closures),
        ("Drowsy episodes", summary.drowsy_episodes),
        ("Yawns", summary.yawns),
        ("Head nods", summary.head_nods),
        ("Eyes off road", summary.distractions),
    ]
    for i, (name, value) in enumerate(counts):
        _text(frame, f"{name:<16}{value:>4}", (x, y + 150 + 18 * i), 0.45, MUTED)

    # Footer.
    _panel(frame, 0, h - 28, w, 28, 0.55)
    _text(frame, "Q/Esc: finish   R: recalibrate   M: mute", (14, h - 9), 0.48, MUTED)

    if result.status is Status.DROWSY:
        if flash:
            cv2.rectangle(frame, (0, 0), (w - 1, h - 1), RED, 12)
        msg = "WAKE UP!  Take a break"
        (tw, th), _ = cv2.getTextSize(msg, FONT, 1.2, 3)
        y0 = h - 40 - th - 28
        _panel(frame, (w - tw) // 2 - 20, y0, tw + 40, th + 28, 0.7)
        _text(frame, msg, ((w - tw) // 2, y0 + th + 14), 1.2, RED, 3)
    return frame
