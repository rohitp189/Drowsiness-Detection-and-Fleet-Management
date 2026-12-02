"""Live driver monitor in a native OpenCV window.

Usage examples::

    python -m drowsiness.monitor                      # webcam 0, results printed
    python -m drowsiness.monitor --camera 1           # another camera
    python -m drowsiness.monitor --video clip.mp4     # analyse a recorded video
    python -m drowsiness.monitor --driver-id 1 --journey-id 3   # save to the database

Keys: Q or Esc to finish, R to recalibrate, M to mute.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import cv2

from .alarm import Alarm
from .detector import DetectorConfig, DrowsinessDetector, SessionSummary
from .geometry import compute_metrics
from .landmarks import FaceLandmarker
from .overlay import STATUS_COLOURS, draw_face, draw_hud

WINDOW = "Drowsiness Detection and Fleet Management - Live Monitor"


def open_capture(camera: int, video: str | None) -> cv2.VideoCapture:
    if video:
        return cv2.VideoCapture(video)
    if sys.platform == "win32":
        # DirectShow opens most webcams much faster than the default backend on Windows.
        cap = cv2.VideoCapture(camera, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
    return cv2.VideoCapture(camera)


def run(
    camera: int = 0,
    video: str | None = None,
    sound: bool = True,
    mirror: bool = True,
    headless: bool = False,
    max_seconds: float | None = None,
    record: str | None = None,
    config: DetectorConfig | None = None,
) -> tuple[SessionSummary, datetime, datetime]:
    cap = open_capture(camera, video)
    if not cap.isOpened():
        source = video or f"camera {camera}"
        raise RuntimeError(f"Could not open {source}. Check that no other app is using the camera.")
    if not video:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
    video_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    detector = DrowsinessDetector(config)
    alarm = Alarm(enabled=sound and not headless)
    writer = None
    started_at = datetime.now()
    t0 = time.monotonic()
    frame_index = 0
    fps = 0.0
    last_tick = t0

    if not headless:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)

    try:
        with FaceLandmarker() as landmarker:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if mirror and not video:
                    frame = cv2.flip(frame, 1)
                # Video files are timed by their own clock so results match real time.
                t = frame_index / video_fps if video else time.monotonic() - t0
                frame_index += 1

                obs = landmarker.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), int(t * 1000))
                metrics = compute_metrics(obs.landmarks, obs.transform) if obs else None
                result = detector.update(metrics, t)
                alarm.update(result.alarm)

                now = time.monotonic()
                fps = 0.9 * fps + 0.1 * (1.0 / max(now - last_tick, 1e-6)) if fps else 1.0 / max(now - last_tick, 1e-6)
                last_tick = now

                if obs is not None:
                    draw_face(frame, obs.landmarks, STATUS_COLOURS[result.status])
                draw_hud(frame, result, detector.summary(), fps, alarm.muted, flash=int(t * 4) % 2 == 0)

                if record:
                    if writer is None:
                        h, w = frame.shape[:2]
                        writer = cv2.VideoWriter(record, cv2.VideoWriter_fourcc(*"mp4v"), min(video_fps, 30), (w, h))
                    writer.write(frame)

                if max_seconds is not None and t >= max_seconds:
                    break
                if headless:
                    continue
                cv2.imshow(WINDOW, frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                if key in (ord("r"), ord("R")):
                    detector.recalibrate()
                if key in (ord("m"), ord("M")):
                    alarm.toggle_mute()
                if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
    finally:
        cap.release()
        alarm.close()
        if writer is not None:
            writer.release()
        if not headless:
            cv2.destroyAllWindows()
    return detector.summary(), started_at, datetime.now()


def format_summary(summary: SessionSummary) -> str:
    minutes = summary.monitored_s / 60
    lines = [
        "Session summary",
        f"  Monitored time      {minutes:.1f} min",
        f"  Eye closures        {summary.eye_closures}",
        f"  Drowsy episodes     {summary.drowsy_episodes}",
        f"  Yawns               {summary.yawns}",
        f"  Head nods           {summary.head_nods}",
        f"  Eyes off road       {summary.distractions}",
        f"  Face lost           {summary.face_lost}",
        f"  PERCLOS             {summary.perclos * 100:.1f}%",
        f"  Longest closure     {summary.longest_closure_s:.1f} s",
        f"  EAR threshold       {summary.ear_threshold:.3f} (baseline {summary.baseline_ear})",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Real-time driver drowsiness monitor")
    parser.add_argument("--camera", type=int, default=0, help="webcam index (default 0)")
    parser.add_argument("--video", help="analyse a video file instead of the webcam")
    parser.add_argument("--driver-id", type=int, help="save the session for this driver")
    parser.add_argument("--journey-id", type=int, help="link the saved session to this journey")
    parser.add_argument("--no-sound", action="store_true", help="disable the audio alarm")
    parser.add_argument("--no-mirror", action="store_true", help="do not mirror the webcam image")
    parser.add_argument("--headless", action="store_true", help="no window (for videos and testing)")
    parser.add_argument("--max-seconds", type=float, help="stop after this many seconds")
    parser.add_argument("--record", help="save the annotated video to this .mp4 file")
    parser.add_argument("--output", help="write the session summary to this JSON file")
    args = parser.parse_args(argv)

    try:
        summary, started_at, ended_at = run(
            camera=args.camera,
            video=args.video,
            sound=not args.no_sound,
            mirror=not args.no_mirror,
            headless=args.headless,
            max_seconds=args.max_seconds,
            record=args.record,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(format_summary(summary))
    if args.output:
        Path(args.output).write_text(json.dumps(asdict(summary), indent=2))
    if args.driver_id is not None:
        if summary.monitored_s <= 0:
            print("Nothing monitored (no face after calibration), so the session was not saved.")
        else:
            from .db import get_engine, save_session

            session_id = save_session(
                get_engine(), summary, started_at, ended_at, journey_id=args.journey_id, driver_id=args.driver_id
            )
            print(f"Saved as session {session_id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
