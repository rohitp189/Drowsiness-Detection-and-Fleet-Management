"""Admin commands.

python -m drowsiness.manage create-admin            # prompts for username and password
python -m drowsiness.manage seed-demo               # demo admin, drivers and synthetic sessions
python -m drowsiness.manage reset-password USERNAME
"""

from __future__ import annotations

import argparse
import getpass
import sys
from datetime import date, datetime, timedelta

import numpy as np

from . import db
from .auth import hash_password, password_problems
from .detector import Event, SessionSummary

DEMO_ADMIN = ("admin", "Admin@123")
DEMO_PASSWORD = "Driver@123"

DEMO_DRIVERS = [
    # name, city, fatigue level (drives the synthetic event rates)
    ("Arjun Mehta", "Pune", 0.4),
    ("Priya Sharma", "Delhi", 0.2),
    ("Vikram Singh", "Jaipur", 1.6),
    ("Neha Kulkarni", "Mumbai", 0.7),
    ("Rahul Verma", "Lucknow", 2.4),
    ("Sana Khan", "Hyderabad", 0.3),
]
ROUTES = [
    ("Mumbai", "Pune", 150),
    ("Delhi", "Jaipur", 280),
    ("Pune", "Hyderabad", 560),
    ("Lucknow", "Delhi", 555),
    ("Mumbai", "Surat", 285),
    ("Hyderabad", "Bengaluru", 570),
    ("Jaipur", "Ahmedabad", 670),
]
GOODS = ["Electronics", "Groceries", "Textiles", "Pharmaceuticals", "Auto parts", "Furniture"]


def _ask_password(prompt: str = "Password: ") -> str:
    while True:
        password = getpass.getpass(prompt)
        problems = password_problems(password)
        if problems:
            print("Password needs " + ", ".join(problems) + ".")
            continue
        if getpass.getpass("Repeat password: ") != password:
            print("Passwords do not match.")
            continue
        return password


def create_admin(username: str | None = None) -> None:
    engine = db.get_engine()
    username = username or input("Admin username: ").strip()
    if db.username_taken(engine, username):
        sys.exit(f"User '{username}' already exists.")
    db.create_admin(engine, username, hash_password(_ask_password()))
    print(f"Admin '{username}' created.")


def reset_password(username: str) -> None:
    engine = db.get_engine()
    if not db.username_taken(engine, username):
        sys.exit(f"No user named '{username}'.")
    db.set_password(engine, username, hash_password(_ask_password("New password: ")))
    print("Password updated.")


def _synthetic_summary(rng: np.random.Generator, fatigue: float, minutes: float) -> SessionSummary:
    """Plausible but synthetic session numbers, used only for the demo database."""
    hours = minutes / 60
    counts = {
        Event.EYE_CLOSURE: rng.poisson(15 * 60 * hours * (1 + 0.15 * fatigue)),  # ~15 blinks/min
        Event.DROWSY: rng.poisson(0.9 * fatigue * hours),
        Event.YAWN: rng.poisson((1.0 + 1.5 * fatigue) * hours),
        Event.HEAD_NOD: rng.poisson(0.35 * fatigue * hours),
        Event.DISTRACTION: rng.poisson(1.2 * hours),
        Event.FACE_LOST: rng.poisson(0.4 * hours),
    }
    events = sorted(
        (round(float(rng.uniform(5, minutes * 60)), 1), e.value)
        for e, n in counts.items()
        if e is not Event.EYE_CLOSURE
        for _ in range(int(n))
    )
    perclos = float(np.clip(rng.normal(0.035 + 0.045 * fatigue, 0.015), 0.01, 0.4))
    return SessionSummary(
        duration_s=minutes * 60 + 20,
        monitored_s=minutes * 60,
        eye_closures=int(counts[Event.EYE_CLOSURE]),
        drowsy_episodes=int(counts[Event.DROWSY]),
        yawns=int(counts[Event.YAWN]),
        head_nods=int(counts[Event.HEAD_NOD]),
        distractions=int(counts[Event.DISTRACTION]),
        face_lost=int(counts[Event.FACE_LOST]),
        alarms=int(counts[Event.DROWSY] + counts[Event.HEAD_NOD]),
        perclos=round(perclos, 4),
        longest_closure_s=round(
            float(rng.uniform(0.4, 1.2) + (rng.uniform(1.5, 4.0) if counts[Event.DROWSY] else 0)), 2
        ),
        baseline_ear=round(float(rng.uniform(0.27, 0.33)), 4),
        ear_threshold=0.21,
        events=events,
    )


def seed_demo(seed: int = 7) -> None:
    engine = db.get_engine()
    if db.count_rows(engine)["drivers"]:
        sys.exit("The database already has drivers. Delete data/drowsiness.db first to reseed.")
    rng = np.random.default_rng(seed)
    if not db.username_taken(engine, DEMO_ADMIN[0]):
        db.create_admin(engine, DEMO_ADMIN[0], hash_password(DEMO_ADMIN[1]))
    password_hash = hash_password(DEMO_PASSWORD)
    today = date.today()
    for i, (name, city, fatigue) in enumerate(DEMO_DRIVERS, start=1):
        first = name.split()[0].lower()
        driver_id = db.create_driver(
            engine,
            username=first,
            password_hash=password_hash,
            name=name,
            email=f"{first}@example.com",
            phone=f"98{rng.integers(10_000_000, 99_999_999)}",
            address=f"{rng.integers(1, 200)} Transport Nagar",
            gender="Female" if name in ("Priya Sharma", "Neha Kulkarni", "Sana Khan") else "Male",
            dob=date(int(rng.integers(1975, 2000)), int(rng.integers(1, 13)), int(rng.integers(1, 28))),
            city=city,
            country="India",
            license_no=f"MH{i:02d}{rng.integers(10**9, 10**10)}",
        )
        vehicle_id = db.add_vehicle(engine, driver_id, f"Tata Signa {i}", "Truck", f"MH12AB{1000 + i}", name)
        for _ in range(int(rng.integers(5, 9))):
            src, dst, km = ROUTES[int(rng.integers(len(ROUTES)))]
            start = today - timedelta(days=int(rng.integers(1, 56)))
            journey_id = db.create_journey(
                engine,
                driver_id,
                vehicle_id,
                src,
                dst,
                start,
                start + timedelta(days=1),
                goods_type=str(rng.choice(GOODS)),
                distance_km=float(km),
            )
            db.complete_journey(engine, journey_id)
            for _ in range(int(rng.integers(1, 4))):
                minutes = float(rng.uniform(25, 150))
                started = datetime.combine(start, datetime.min.time()) + timedelta(hours=float(rng.uniform(5, 22)))
                summary = _synthetic_summary(rng, fatigue, minutes)
                db.save_session(engine, summary, started, started + timedelta(minutes=minutes), journey_id, driver_id)
    counts = db.count_rows(engine)
    print(
        f"Demo data created: {counts['drivers']} drivers, {counts['journeys']} journeys, "
        f"{counts['monitoring_sessions']} synthetic sessions.\n"
        f"Log in as admin / {DEMO_ADMIN[1]} or as a driver (e.g. arjun / {DEMO_PASSWORD})."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m drowsiness.manage")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="create an admin account")
    p.add_argument("--username")
    sub.add_parser("seed-demo", help="fill an empty database with demo drivers and synthetic sessions")
    p = sub.add_parser("reset-password", help="set a new password for any user")
    p.add_argument("username")
    args = parser.parse_args(argv)
    if args.command == "create-admin":
        create_admin(args.username)
    elif args.command == "seed-demo":
        seed_demo()
    else:
        reset_password(args.username)


if __name__ == "__main__":
    main()
