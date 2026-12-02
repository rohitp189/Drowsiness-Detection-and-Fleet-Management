import math

import numpy as np
import pytest

from drowsiness.geometry import (
    LEFT_EYE,
    MOUTH_CORNERS,
    MOUTH_VERTICAL_PAIRS,
    RIGHT_EYE,
    compute_metrics,
    eye_aspect_ratio,
    head_angles,
    mouth_aspect_ratio,
)


def eye_points(width=30.0, height=9.0):
    """Six eye points p1..p6 with the given opening."""
    h = height / 2
    return np.array([[0, 0], [10, -h], [20, -h], [width, 0], [20, h], [10, h]], dtype=float)


def test_ear_open_eye():
    assert eye_aspect_ratio(eye_points(30, 9)) == pytest.approx(0.3)


def test_ear_closed_eye_is_small():
    assert eye_aspect_ratio(eye_points(30, 1)) == pytest.approx(1 / 30)


def test_ear_degenerate_width():
    assert eye_aspect_ratio(np.zeros((6, 2))) == 0.0


def make_face(eye_height=9.0, mouth_open=0.0):
    pts = np.zeros((478, 2))
    for offset, idx in ((0, RIGHT_EYE), (60, LEFT_EYE)):
        pts[list(idx)] = eye_points(30, eye_height) + [offset, 0]
    left, right = MOUTH_CORNERS
    pts[left], pts[right] = [0, 100], [50, 100]
    for top, bottom in MOUTH_VERTICAL_PAIRS:
        pts[top], pts[bottom] = [25, 100 - mouth_open / 2], [25, 100 + mouth_open / 2]
    return pts


def test_mar():
    assert mouth_aspect_ratio(make_face(mouth_open=0)) == pytest.approx(0)
    assert mouth_aspect_ratio(make_face(mouth_open=40)) == pytest.approx(0.8)


def rotation_x(deg):
    a = math.radians(deg)
    return np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])


def rotation_y(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])


def test_head_angles_identity():
    assert head_angles(np.eye(4)) == pytest.approx((0, 0, 0))


@pytest.mark.parametrize("deg", [-30, -10, 15, 40])
def test_head_angles_pitch_and_yaw(deg):
    pitch, yaw, _ = head_angles(rotation_x(deg))
    assert pitch == pytest.approx(deg)
    assert yaw == pytest.approx(0, abs=1e-9)
    pitch, yaw, _ = head_angles(rotation_y(deg))
    assert yaw == pytest.approx(deg)
    assert pitch == pytest.approx(0, abs=1e-9)


def test_compute_metrics_combines_everything():
    m = compute_metrics(make_face(eye_height=9, mouth_open=20), rotation_x(12))
    assert m.ear == pytest.approx(0.3)
    assert m.mar == pytest.approx(0.4)
    assert m.pitch == pytest.approx(12)
