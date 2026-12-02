from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from drowsiness import analytics, db, manage
from drowsiness.auth import (
    check_password,
    hash_password,
    password_problems,
    valid_email,
    valid_phone,
    valid_username,
)
from drowsiness.detector import SessionSummary

# ------------------------------------------------------------------ auth


def test_password_hashing_roundtrip():
    h = hash_password("Secret@123")
    assert h != "Secret@123"
    assert check_password("Secret@123", h)
    assert not check_password("secret@123", h)
    assert not check_password("x", "not-a-bcrypt-hash")


@pytest.mark.parametrize(
    ("password", "missing"),
    [
        ("Ab1!", "at least 8 characters"),
        ("abcdefg1!", "an uppercase letter"),
        ("ABCDEFG1!", "a lowercase letter"),
        ("Abcdefgh!", "a number"),
        ("Abcdefgh1", "a special character"),
    ],
)
def test_password_problems(password, missing):
    assert missing in password_problems(password)


def test_strong_password_has_no_problems():
    assert password_problems("Driver@123") == []


def test_validators():
    assert valid_email("a.b@example.co.in") and not valid_email("ab@x")
    assert valid_phone("+91 98765 43210") and not valid_phone("12ab")
    assert valid_username("rohit_p") and not valid_username("a b")


# -------------------------------------------------------------------- db


def summary(**overrides) -> SessionSummary:
    values = dict(
        duration_s=1810,
        monitored_s=1800,
        eye_closures=400,
        drowsy_episodes=2,
        yawns=3,
        head_nods=1,
        distractions=0,
        face_lost=1,
        alarms=3,
        perclos=0.06,
        longest_closure_s=2.4,
        baseline_ear=0.3,
        ear_threshold=0.216,
        events=[(60.0, "yawn"), (300.5, "drowsy"), (900.0, "drowsy")],
    )
    values.update(overrides)
    return SessionSummary(**values)


def add_driver(engine, username="ravi", email="ravi@example.com"):
    return db.create_driver(
        engine,
        username=username,
        password_hash=hash_password("Driver@123"),
        name=username.title(),
        email=email,
        phone="9876543210",
        license_no="MH0120200001",
        dob=date(1990, 5, 1),
    )


def test_driver_journey_session_roundtrip(engine):
    driver_id = add_driver(engine)
    user = db.get_user(engine, "ravi")
    assert user["role"] == "driver" and user["driver_id"] == driver_id

    vehicle_id = db.add_vehicle(engine, driver_id, "Truck A", "Truck", "MH12AB0001", "Ravi")
    journey_id = db.create_journey(engine, driver_id, vehicle_id, "Pune", "Mumbai", date.today())
    started = datetime(2026, 11, 2, 9, 0)
    session_id = db.save_session(engine, summary(), started, started + timedelta(minutes=30), journey_id, driver_id)

    sessions = db.list_sessions(engine, driver_id=driver_id)
    assert len(sessions) == 1
    row = sessions.iloc[0]
    assert row["drowsy_episodes"] == 2 and row["driver_name"] == "Ravi"
    assert list(db.list_events(engine, session_id)["kind"]) == ["yawn", "drowsy", "drowsy"]

    journeys = db.list_journeys(engine, driver_id)
    assert journeys.iloc[0]["vehicle_number"] == "MH12AB0001"
    db.complete_journey(engine, journey_id)
    assert db.list_journeys(engine, driver_id).iloc[0]["status"] == "completed"


def test_uniqueness_checks(engine):
    driver_id = add_driver(engine)
    db.add_vehicle(engine, driver_id, "Truck A", "Truck", "MH12AB0001", "Ravi")
    assert db.username_taken(engine, "ravi")
    assert db.email_taken(engine, "ravi@example.com")
    assert db.vehicle_number_taken(engine, "MH12AB0001")
    assert not db.username_taken(engine, "someone")


def test_driver_cannot_delete_someone_elses_vehicle(engine):
    a = add_driver(engine, "a_driver", "a@example.com")
    b = add_driver(engine, "b_driver", "b@example.com")
    vehicle_id = db.add_vehicle(engine, a, "Truck A", "Truck", "MH12AB0001", "A")
    db.delete_vehicle(engine, vehicle_id, driver_id=b)
    assert len(db.list_vehicles(engine, a)) == 1
    db.delete_vehicle(engine, vehicle_id, driver_id=a)
    assert db.list_vehicles(engine, a).empty


def test_set_password(engine):
    add_driver(engine)
    assert db.set_password(engine, "ravi", hash_password("New@Pass1"))
    assert check_password("New@Pass1", db.get_user(engine, "ravi")["password_hash"])
    assert not db.set_password(engine, "nobody", "x")


def test_seed_demo_creates_consistent_data(temp_database, capsys):
    manage.seed_demo()
    counts = db.count_rows(temp_database)
    assert counts["drivers"] == len(manage.DEMO_DRIVERS)
    assert counts["monitoring_sessions"] > counts["drivers"]
    assert db.get_user(temp_database, "admin")["role"] == "admin"
    sessions = db.list_sessions(temp_database)
    # The fatigue profile should show up in the normalised rates.
    ranking = analytics.driver_summary(sessions)["driver_name"].tolist()
    assert ranking[0] in ("Rahul Verma", "Vikram Singh")
    assert "synthetic" in capsys.readouterr().out


# ------------------------------------------------------------- analytics


def sessions_frame():
    return pd.DataFrame(
        {
            "id": [1, 2, 3],
            "driver_name": ["A", "A", "B"],
            "started_at": pd.to_datetime(["2026-11-02 09:00", "2026-11-03 21:00", "2026-11-10 10:00"]),
            "monitored_s": [3600.0, 1800.0, 7200.0],
            "drowsy_episodes": [1, 2, 0],
            "yawns": [2, 1, 1],
            "head_nods": [0, 1, 0],
            "distractions": [1, 0, 2],
            "face_lost": [0, 0, 1],
            "alarms": [1, 3, 0],
            "perclos": [0.05, 0.20, 0.03],
            "longest_closure_s": [2.0, 3.5, 0.8],
        }
    )


def test_kpis_normalise_by_time():
    k = analytics.kpis(sessions_frame())
    assert k["hours"] == pytest.approx(3.5)
    assert k["drowsy_per_hour"] == pytest.approx(3 / 3.5)
    # Time-weighted: (0.05*1 + 0.2*0.5 + 0.03*2) / 3.5
    assert k["perclos"] == pytest.approx(0.21 / 3.5)


def test_driver_summary_and_risk():
    s = analytics.driver_summary(sessions_frame()).set_index("driver_name")
    assert s.loc["A", "drowsy_per_hour"] == pytest.approx(2.0)
    assert s.loc["A", "perclos"] == pytest.approx((0.05 * 3600 + 0.2 * 1800) / 5400)
    assert s.loc["A", "risk"] == "High"
    assert s.loc["B", "risk"] == "Low"


@pytest.mark.parametrize(
    ("rate", "perclos", "level"),
    [(0.0, 0.0, "Low"), (0.6, 0.0, "Medium"), (0.0, 0.09, "Medium"), (2.5, 0.0, "High"), (0.1, 0.2, "High")],
)
def test_risk_level(rate, perclos, level):
    assert analytics.risk_level(rate, perclos) == level


def test_weekly_trend_and_event_tables():
    df = sessions_frame()
    trend = analytics.weekly_trend(df)
    assert len(trend) == 2
    assert trend.iloc[0]["drowsy_per_hour"] == pytest.approx(3 / 1.5)
    long = analytics.events_by_session(df)
    assert len(long) == 3 * len(analytics.EVENT_COLUMNS)
    totals = analytics.event_totals(df).set_index("event")
    assert totals.loc["Eyes off road", "count"] == 3


def test_empty_frames_are_handled():
    empty = sessions_frame().iloc[0:0]
    assert analytics.kpis(empty)["sessions"] == 0
    assert analytics.driver_summary(empty).empty
    assert analytics.weekly_trend(empty).empty
    assert analytics.events_by_session(empty).empty
