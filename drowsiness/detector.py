"""Drowsiness state machine.

This module has no camera, UI or model dependencies: it turns a stream of
per-frame :class:`~drowsiness.geometry.FaceMetrics` (or ``None`` when no face
is visible) plus timestamps into alerts and session statistics. That keeps
the logic fast to unit test with synthetic data.

Signals used:

* **Eye closure** - eye aspect ratio (EAR) under a per-driver threshold that
  is calibrated from the first few seconds of open-eye footage.
* **Drowsiness** - eyes closed continuously for ``drowsy_seconds``.
* **PERCLOS** - share of time the eyes were closed over a rolling window,
  a standard fatigue measure in driver-monitoring research.
* **Yawn** - mouth aspect ratio (MAR) held open for ``yawn_seconds`` so that
  talking does not count.
* **Head nod** - pitch moved away from the calibrated neutral pose.
* **Distraction** - yaw (looking sideways) away from the neutral pose.
* **Face lost** - no face in view for ``no_face_seconds``.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from statistics import median

from .geometry import FaceMetrics


class Event(str, Enum):
    EYE_CLOSURE = "eye_closure"
    DROWSY = "drowsy"
    YAWN = "yawn"
    HEAD_NOD = "head_nod"
    DISTRACTION = "distraction"
    FACE_LOST = "face_lost"


class Status(str, Enum):
    CALIBRATING = "Calibrating"
    ALERT = "Alert"
    FATIGUE = "Fatigue warning"
    DISTRACTED = "Eyes off road"
    DROWSY = "DROWSY"
    NO_FACE = "No face"


class AlarmLevel(int, Enum):
    NONE = 0
    WARNING = 1
    ALARM = 2


@dataclass
class DetectorConfig:
    """Thresholds. Times are in seconds, angles in degrees."""

    calibration_seconds: float = 3.0
    ear_ratio: float = 0.72  # closed when EAR < baseline * ear_ratio
    default_ear_threshold: float = 0.21  # used when calibration looks wrong
    min_ear_threshold: float = 0.12
    max_ear_threshold: float = 0.30
    reopen_margin: float = 0.02  # hysteresis so a noisy EAR does not flicker
    drowsy_seconds: float = 1.5
    mar_threshold: float = 0.6
    yawn_seconds: float = 1.0
    nod_degrees: float = 20.0
    nod_seconds: float = 1.5
    distraction_degrees: float = 35.0
    distraction_seconds: float = 2.0
    no_face_seconds: float = 3.0
    perclos_window_seconds: float = 60.0
    perclos_min_seconds: float = 10.0
    perclos_threshold: float = 0.15
    max_frame_gap: float = 0.5  # cap dt so a stalled camera does not inflate timings


@dataclass
class FrameResult:
    status: Status
    alarm: AlarmLevel
    events: list[Event]
    metrics: FaceMetrics | None
    ear_threshold: float
    eyes_closed: bool
    closed_for: float
    perclos: float | None
    calibration_progress: float


@dataclass
class SessionSummary:
    duration_s: float
    monitored_s: float
    eye_closures: int
    drowsy_episodes: int
    yawns: int
    head_nods: int
    distractions: int
    face_lost: int
    alarms: int
    perclos: float
    longest_closure_s: float
    baseline_ear: float | None
    ear_threshold: float
    events: list[tuple[float, str]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "eye_closures": self.eye_closures,
            "drowsy_episodes": self.drowsy_episodes,
            "yawns": self.yawns,
            "head_nods": self.head_nods,
            "distractions": self.distractions,
            "face_lost": self.face_lost,
        }


class _Hold:
    """Tracks how long a condition has been true and fires once per episode."""

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self.elapsed = 0.0
        self.fired = False

    def update(self, active: bool, dt: float) -> bool:
        if not active:
            self.elapsed = 0.0
            self.fired = False
            return False
        self.elapsed += dt
        if not self.fired and self.elapsed >= self.seconds:
            self.fired = True
            return True
        return False

    @property
    def triggered(self) -> bool:
        return self.fired

    def reset(self) -> None:
        self.elapsed = 0.0
        self.fired = False


class DrowsinessDetector:
    def __init__(self, config: DetectorConfig | None = None) -> None:
        self.config = config or DetectorConfig()
        self._start_t: float | None = None
        self._last_t: float | None = None
        self._event_counts = {e: 0 for e in Event}
        self._event_log: list[tuple[float, str]] = []
        self._alarms = 0
        self._last_alarm = AlarmLevel.NONE
        self._monitored = 0.0
        self._closed_time = 0.0
        self._longest_closure = 0.0
        self._window: deque[tuple[float, float, bool]] = deque()
        self._window_total = 0.0
        self._window_closed = 0.0
        self.recalibrate()

    # ----------------------------------------------------------------- setup
    def recalibrate(self) -> None:
        """Start a new calibration (driver should look ahead with eyes open)."""
        self._calib_ear: list[float] = []
        self._calib_pitch: list[float] = []
        self._calib_yaw: list[float] = []
        self._calib_time = 0.0
        self.calibrated = False
        self.baseline_ear: float | None = None
        self.ear_threshold = self.config.default_ear_threshold
        self.base_pitch = 0.0
        self.base_yaw = 0.0
        self._reset_holds()

    def _reset_holds(self) -> None:
        c = self.config
        self._eyes_closed = False
        self._closed_for = 0.0
        self._drowsy = _Hold(c.drowsy_seconds)
        self._yawn = _Hold(c.yawn_seconds)
        self._nod = _Hold(c.nod_seconds)
        self._distract = _Hold(c.distraction_seconds)
        self._no_face = _Hold(c.no_face_seconds)
        self._yawning = False

    def _finish_calibration(self) -> None:
        c = self.config
        baseline = median(self._calib_ear)
        self.baseline_ear = baseline
        threshold = baseline * c.ear_ratio
        if baseline < c.min_ear_threshold / c.ear_ratio:
            # Eyes were probably closed or squinting while calibrating.
            threshold = c.default_ear_threshold
        self.ear_threshold = min(max(threshold, c.min_ear_threshold), c.max_ear_threshold)
        self.base_pitch = median(self._calib_pitch)
        self.base_yaw = median(self._calib_yaw)
        self.calibrated = True

    # ---------------------------------------------------------------- update
    def update(self, metrics: FaceMetrics | None, t: float) -> FrameResult:
        c = self.config
        if self._start_t is None:
            self._start_t = t
        dt = 0.0 if self._last_t is None else min(max(t - self._last_t, 0.0), c.max_frame_gap)
        self._last_t = t
        events: list[Event] = []

        if metrics is None:
            self._eyes_closed = False
            self._closed_for = 0.0
            for hold in (self._drowsy, self._yawn, self._nod, self._distract):
                hold.reset()
            if self._no_face.update(True, dt):
                events.append(Event.FACE_LOST)
            return self._finish(t, events, None, AlarmLevel.WARNING if self._no_face.triggered else AlarmLevel.NONE)

        self._no_face.reset()

        if not self.calibrated:
            self._calib_ear.append(metrics.ear)
            self._calib_pitch.append(metrics.pitch)
            self._calib_yaw.append(metrics.yaw)
            self._calib_time += dt
            if self._calib_time >= c.calibration_seconds and len(self._calib_ear) >= 3:
                self._finish_calibration()
            return self._finish(t, events, metrics, AlarmLevel.NONE)

        self._monitored += dt

        # Eyes, with hysteresis.
        if self._eyes_closed:
            closed = metrics.ear < self.ear_threshold + c.reopen_margin
        else:
            closed = metrics.ear < self.ear_threshold
        if closed and not self._eyes_closed:
            events.append(Event.EYE_CLOSURE)
            self._closed_for = 0.0
        if closed:
            self._closed_for += dt
            self._closed_time += dt
            self._longest_closure = max(self._longest_closure, self._closed_for)
        else:
            self._closed_for = 0.0
        self._eyes_closed = closed
        self._push_window(t, dt, closed)

        if self._drowsy.update(closed, dt):
            events.append(Event.DROWSY)

        # Mouth, with hysteresis on release.
        if self._yawning:
            self._yawning = metrics.mar > c.mar_threshold * 0.8
        else:
            self._yawning = metrics.mar > c.mar_threshold
        if self._yawn.update(self._yawning, dt):
            events.append(Event.YAWN)

        if self._nod.update(abs(metrics.pitch - self.base_pitch) > c.nod_degrees, dt):
            events.append(Event.HEAD_NOD)
        if self._distract.update(abs(metrics.yaw - self.base_yaw) > c.distraction_degrees, dt):
            events.append(Event.DISTRACTION)

        if self._drowsy.triggered or self._nod.triggered:
            alarm = AlarmLevel.ALARM
        elif self._distract.triggered or self._yawn.triggered or self._perclos_high():
            alarm = AlarmLevel.WARNING
        else:
            alarm = AlarmLevel.NONE
        return self._finish(t, events, metrics, alarm)

    def _finish(self, t: float, events: list[Event], metrics: FaceMetrics | None, alarm: AlarmLevel) -> FrameResult:
        offset = round(t - (t if self._start_t is None else self._start_t), 2)
        for e in events:
            self._event_counts[e] += 1
            self._event_log.append((offset, e.value))
        if alarm is AlarmLevel.ALARM and self._last_alarm is not AlarmLevel.ALARM:
            self._alarms += 1
        self._last_alarm = alarm
        return FrameResult(
            status=self._status(metrics),
            alarm=alarm,
            events=events,
            metrics=metrics,
            ear_threshold=self.ear_threshold,
            eyes_closed=self._eyes_closed,
            closed_for=self._closed_for,
            perclos=self.perclos(),
            calibration_progress=1.0
            if self.calibrated
            else min(self._calib_time / self.config.calibration_seconds, 1.0),
        )

    def _status(self, metrics: FaceMetrics | None) -> Status:
        if metrics is None:
            return (
                Status.NO_FACE if self._no_face.triggered else (Status.ALERT if self.calibrated else Status.CALIBRATING)
            )
        if not self.calibrated:
            return Status.CALIBRATING
        if self._drowsy.triggered or self._nod.triggered:
            return Status.DROWSY
        if self._distract.triggered:
            return Status.DISTRACTED
        if self._yawn.triggered or self._perclos_high():
            return Status.FATIGUE
        return Status.ALERT

    # --------------------------------------------------------------- PERCLOS
    def _push_window(self, t: float, dt: float, closed: bool) -> None:
        self._window.append((t, dt, closed))
        self._window_total += dt
        self._window_closed += dt if closed else 0.0
        horizon = t - self.config.perclos_window_seconds
        while self._window and self._window[0][0] < horizon:
            _, old_dt, old_closed = self._window.popleft()
            self._window_total -= old_dt
            self._window_closed -= old_dt if old_closed else 0.0

    def perclos(self) -> float | None:
        """Share of the last ``perclos_window_seconds`` with eyes closed, or ``None`` if too little data."""
        if self._window_total < self.config.perclos_min_seconds:
            return None
        return max(0.0, min(1.0, self._window_closed / self._window_total))

    def _perclos_high(self) -> bool:
        p = self.perclos()
        return p is not None and p >= self.config.perclos_threshold

    # --------------------------------------------------------------- summary
    def summary(self) -> SessionSummary:
        n = self._event_counts
        duration = 0.0 if self._start_t is None or self._last_t is None else self._last_t - self._start_t
        return SessionSummary(
            duration_s=round(duration, 2),
            monitored_s=round(self._monitored, 2),
            eye_closures=n[Event.EYE_CLOSURE],
            drowsy_episodes=n[Event.DROWSY],
            yawns=n[Event.YAWN],
            head_nods=n[Event.HEAD_NOD],
            distractions=n[Event.DISTRACTION],
            face_lost=n[Event.FACE_LOST],
            alarms=self._alarms,
            perclos=round(self._closed_time / self._monitored, 4) if self._monitored else 0.0,
            longest_closure_s=round(self._longest_closure, 2),
            baseline_ear=round(self.baseline_ear, 4) if self.baseline_ear is not None else None,
            ear_threshold=round(self.ear_threshold, 4),
            events=list(self._event_log),
        )
