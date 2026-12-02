import pytest

from drowsiness.detector import AlarmLevel, DetectorConfig, DrowsinessDetector, Event, Status
from drowsiness.geometry import FaceMetrics

FPS = 30
DT = 1 / FPS
OPEN = FaceMetrics(ear=0.30, mar=0.05)
CLOSED = FaceMetrics(ear=0.10, mar=0.05)


class Clip:
    """Feeds the detector a scripted sequence of frames at 30 FPS."""

    def __init__(self, config=None):
        self.detector = DrowsinessDetector(config)
        self.t = 0.0
        self.events = []
        self.results = []

    def play(self, metrics, seconds):
        for _ in range(round(seconds * FPS)):
            r = self.detector.update(metrics, self.t)
            self.events += r.events
            self.results.append(r)
            self.t += DT
        return self.results[-1]

    def calibrate(self, metrics=OPEN):
        return self.play(metrics, 3.2)


def test_calibration_sets_personal_threshold():
    clip = Clip()
    r = clip.play(OPEN, 1.0)
    assert r.status is Status.CALIBRATING
    assert 0 < r.calibration_progress < 1
    clip.play(OPEN, 2.2)
    assert clip.detector.calibrated
    assert clip.detector.baseline_ear == pytest.approx(0.30)
    assert clip.detector.ear_threshold == pytest.approx(0.30 * 0.72)


def test_narrow_eyes_get_lower_threshold():
    clip = Clip()
    clip.calibrate(FaceMetrics(ear=0.22, mar=0.05))
    assert clip.detector.ear_threshold == pytest.approx(0.22 * 0.72)
    # 0.17 would count as "closed" with a fixed 0.21 threshold, but not for this driver.
    r = clip.play(FaceMetrics(ear=0.17, mar=0.05), 3)
    assert not r.eyes_closed
    assert Event.EYE_CLOSURE not in clip.events


def test_closed_eyes_during_calibration_fall_back_to_default():
    clip = Clip()
    clip.calibrate(FaceMetrics(ear=0.08, mar=0.05))
    assert clip.detector.ear_threshold == DetectorConfig().default_ear_threshold


def test_blink_is_not_drowsiness():
    clip = Clip()
    clip.calibrate()
    for _ in range(5):
        clip.play(CLOSED, 0.2)
        clip.play(OPEN, 1.0)
    assert clip.events.count(Event.EYE_CLOSURE) == 5
    assert Event.DROWSY not in clip.events
    assert all(r.alarm is AlarmLevel.NONE for r in clip.results)


def test_long_closure_raises_alarm_once():
    clip = Clip()
    clip.calibrate()
    r = clip.play(CLOSED, 1.4)
    assert r.alarm is AlarmLevel.NONE
    r = clip.play(CLOSED, 2.0)
    assert r.status is Status.DROWSY
    assert r.alarm is AlarmLevel.ALARM
    assert clip.events.count(Event.DROWSY) == 1  # one episode, not one per frame
    r = clip.play(OPEN, 0.5)
    assert r.alarm is AlarmLevel.NONE
    s = clip.detector.summary()
    assert s.drowsy_episodes == 1
    assert s.alarms == 1
    assert s.longest_closure_s == pytest.approx(3.4, abs=0.05)


def test_hysteresis_ignores_flicker_near_threshold():
    clip = Clip()
    clip.calibrate()
    threshold = clip.detector.ear_threshold
    clip.play(CLOSED, 0.3)
    # Hovering just above the threshold (inside the reopen margin) keeps the eyes "closed".
    clip.play(FaceMetrics(ear=threshold + 0.01, mar=0.05), 1.5)
    assert clip.events.count(Event.EYE_CLOSURE) == 1
    assert Event.DROWSY in clip.events


def test_talking_is_not_yawning():
    clip = Clip()
    clip.calibrate()
    for _ in range(10):
        clip.play(FaceMetrics(ear=0.3, mar=0.7), 0.3)
        clip.play(OPEN, 0.3)
    assert Event.YAWN not in clip.events


def test_yawn_counted_once_and_warns():
    clip = Clip()
    clip.calibrate()
    r = clip.play(FaceMetrics(ear=0.3, mar=0.8), 2.5)
    assert clip.events.count(Event.YAWN) == 1
    assert r.status is Status.FATIGUE
    assert r.alarm is AlarmLevel.WARNING


def test_head_nod_relative_to_calibrated_pose():
    clip = Clip()
    clip.calibrate(FaceMetrics(ear=0.3, mar=0.05, pitch=12.0))  # camera mounted below eye level
    r = clip.play(FaceMetrics(ear=0.3, mar=0.05, pitch=25.0), 3)  # only 13 degrees from neutral
    assert Event.HEAD_NOD not in clip.events
    r = clip.play(FaceMetrics(ear=0.3, mar=0.05, pitch=40.0), 2)
    assert Event.HEAD_NOD in clip.events
    assert r.alarm is AlarmLevel.ALARM


def test_looking_away_is_a_distraction_warning():
    clip = Clip()
    clip.calibrate()
    r = clip.play(FaceMetrics(ear=0.3, mar=0.05, yaw=50.0), 2.5)
    assert clip.events.count(Event.DISTRACTION) == 1
    assert r.status is Status.DISTRACTED
    assert r.alarm is AlarmLevel.WARNING


def test_face_lost_after_grace_period():
    clip = Clip()
    clip.calibrate()
    r = clip.play(None, 2.0)
    assert r.status is not Status.NO_FACE
    r = clip.play(None, 2.0)
    assert r.status is Status.NO_FACE
    assert clip.events.count(Event.FACE_LOST) == 1
    clip.play(OPEN, 1.0)
    assert clip.play(None, 4.0).status is Status.NO_FACE
    assert clip.events.count(Event.FACE_LOST) == 2


def test_perclos_rolling_window():
    clip = Clip()
    clip.calibrate()
    assert clip.play(OPEN, 5).perclos is None  # not enough data yet
    # 20% of each second closed (short closures, so no drowsy alarm).
    for _ in range(20):
        clip.play(CLOSED, 0.2)
        r = clip.play(OPEN, 0.8)
    assert r.perclos == pytest.approx(0.2 * 20 / 25, abs=0.02)
    assert r.status is Status.FATIGUE  # above the 15% level
    assert Event.DROWSY not in clip.events


def test_summary_and_event_offsets():
    clip = Clip()
    clip.calibrate()
    clip.play(OPEN, 1)
    clip.play(CLOSED, 2)
    s = clip.detector.summary()
    # Calibration finishes at 3.0 s, so 0.2 s of the calibrate() clip is also monitored.
    assert s.monitored_s == pytest.approx(3.2, abs=0.1)
    assert s.perclos == pytest.approx(2 / 3.2, abs=0.03)
    kinds = [k for _, k in s.events]
    assert kinds == ["eye_closure", "drowsy"]
    closure_t, drowsy_t = (t for t, _ in s.events)
    assert closure_t == pytest.approx(4.2, abs=0.05)
    assert drowsy_t - closure_t == pytest.approx(1.5, abs=0.05)


def test_recalibrate_resets_baseline():
    clip = Clip()
    clip.calibrate()
    clip.detector.recalibrate()
    assert not clip.detector.calibrated
    clip.calibrate(FaceMetrics(ear=0.25, mar=0.05))
    assert clip.detector.baseline_ear == pytest.approx(0.25)


def test_frame_gap_is_capped():
    det = DrowsinessDetector()
    det.update(OPEN, 0.0)
    det.update(OPEN, 100.0)  # e.g. the camera froze
    assert det._calib_time <= DetectorConfig().max_frame_gap
