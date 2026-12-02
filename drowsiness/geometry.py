"""Face geometry: eye/mouth aspect ratios and head angles.

Landmark indices refer to the 478-point MediaPipe Face Mesh topology.
All functions take pixel coordinates (an ``(N, 2)`` array), because ratios
computed on normalised coordinates are distorted by the frame's aspect ratio.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Six points per eye in the order used by Soukupova & Cech (2016):
# p1 outer corner, p2/p3 upper lid, p4 inner corner, p5/p6 lower lid.
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)

# Inner-lip points: left/right corners plus three vertical pairs.
MOUTH_CORNERS = (78, 308)
MOUTH_VERTICAL_PAIRS = ((81, 178), (13, 14), (311, 402))

# Outlines used only for drawing the overlay.
RIGHT_EYE_OUTLINE = (33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7)
LEFT_EYE_OUTLINE = (362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382)
MOUTH_OUTLINE = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)


def _dist(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(np.asarray(a, dtype=float) - np.asarray(b, dtype=float)))


def eye_aspect_ratio(points: np.ndarray) -> float:
    """EAR for six eye points ``p1..p6``. Roughly 0.25-0.35 open, under 0.15 closed."""
    p1, p2, p3, p4, p5, p6 = points
    width = _dist(p1, p4)
    if width == 0:
        return 0.0
    return (_dist(p2, p6) + _dist(p3, p5)) / (2.0 * width)


def mouth_aspect_ratio(landmarks: np.ndarray) -> float:
    """Inner-lip opening divided by mouth width. Near 0 closed, above ~0.6 for a yawn."""
    width = _dist(landmarks[MOUTH_CORNERS[0]], landmarks[MOUTH_CORNERS[1]])
    if width == 0:
        return 0.0
    opening = np.mean([_dist(landmarks[a], landmarks[b]) for a, b in MOUTH_VERTICAL_PAIRS])
    return float(opening / width)


def head_angles(transform: np.ndarray) -> tuple[float, float, float]:
    """Return ``(pitch, yaw, roll)`` in degrees from a 4x4 (or 3x3) face transform.

    Uses the X-Y-Z Euler decomposition of the rotation part. The detector only
    looks at changes from the driver's calibrated neutral pose, so the sign
    convention does not matter for alerts.
    """
    r = np.asarray(transform, dtype=float)[:3, :3]
    pitch = np.degrees(np.arctan2(r[2, 1], r[2, 2]))
    yaw = np.degrees(np.arcsin(np.clip(-r[2, 0], -1.0, 1.0)))
    roll = np.degrees(np.arctan2(r[1, 0], r[0, 0]))
    return float(pitch), float(yaw), float(roll)


@dataclass(frozen=True)
class FaceMetrics:
    """Per-frame measurements for one face."""

    ear: float
    mar: float
    pitch: float = 0.0
    yaw: float = 0.0
    roll: float = 0.0


def compute_metrics(landmarks: np.ndarray, transform: np.ndarray | None = None) -> FaceMetrics:
    """Compute all per-frame metrics from pixel landmarks and an optional head transform."""
    left = eye_aspect_ratio(landmarks[list(LEFT_EYE)])
    right = eye_aspect_ratio(landmarks[list(RIGHT_EYE)])
    pitch = yaw = roll = 0.0
    if transform is not None:
        pitch, yaw, roll = head_angles(transform)
    return FaceMetrics(
        ear=(left + right) / 2.0,
        mar=mouth_aspect_ratio(landmarks),
        pitch=pitch,
        yaw=yaw,
        roll=roll,
    )
