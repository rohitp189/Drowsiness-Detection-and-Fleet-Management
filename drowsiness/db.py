"""Database schema and queries (SQLAlchemy Core).

Works with SQLite (default, zero setup) and MySQL. All queries are
parameterised.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache

import pandas as pd
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    event,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

from .settings import database_url

metadata = MetaData()

drivers = Table(
    "drivers",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(80), nullable=False),
    Column("email", String(120), nullable=False, unique=True),
    Column("phone", String(20), nullable=False),
    Column("address", String(200)),
    Column("gender", String(10)),
    Column("dob", Date),
    Column("city", String(60)),
    Column("country", String(60)),
    Column("license_no", String(30), nullable=False),
    Column("registered_at", DateTime, nullable=False, default=datetime.now),
)

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(40), nullable=False, unique=True),
    Column("password_hash", String(100), nullable=False),
    Column("role", String(10), nullable=False),  # "admin" or "driver"
    Column("driver_id", Integer, ForeignKey("drivers.id", ondelete="CASCADE")),
)

vehicles = Table(
    "vehicles",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("driver_id", Integer, ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(60), nullable=False),
    Column("type", String(40), nullable=False),
    Column("number", String(20), nullable=False, unique=True),
    Column("owner_name", String(80), nullable=False),
)

journeys = Table(
    "journeys",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("driver_id", Integer, ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False),
    Column("vehicle_id", Integer, ForeignKey("vehicles.id", ondelete="SET NULL")),
    Column("goods_type", String(60)),
    Column("source", String(80), nullable=False),
    Column("destination", String(80), nullable=False),
    Column("start_date", Date, nullable=False),
    Column("expected_end_date", Date),
    Column("distance_km", Float, default=0.0),
    Column("status", String(12), nullable=False, default="planned"),  # planned/completed
    Column("created_at", DateTime, nullable=False, default=datetime.now),
)

sessions = Table(
    "monitoring_sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("journey_id", Integer, ForeignKey("journeys.id", ondelete="CASCADE")),
    Column("driver_id", Integer, ForeignKey("drivers.id", ondelete="CASCADE")),
    Column("started_at", DateTime, nullable=False),
    Column("ended_at", DateTime, nullable=False),
    Column("duration_s", Float, nullable=False),
    Column("monitored_s", Float, nullable=False),
    Column("eye_closures", Integer, nullable=False, default=0),
    Column("drowsy_episodes", Integer, nullable=False, default=0),
    Column("yawns", Integer, nullable=False, default=0),
    Column("head_nods", Integer, nullable=False, default=0),
    Column("distractions", Integer, nullable=False, default=0),
    Column("face_lost", Integer, nullable=False, default=0),
    Column("alarms", Integer, nullable=False, default=0),
    Column("perclos", Float, nullable=False, default=0.0),
    Column("longest_closure_s", Float, nullable=False, default=0.0),
    Column("ear_threshold", Float),
)

session_events = Table(
    "session_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), nullable=False),
    Column("offset_s", Float, nullable=False),
    Column("kind", String(20), nullable=False),
)


def get_engine(url: str | None = None) -> Engine:
    """Return a shared engine for ``url`` (default: :func:`~drowsiness.settings.database_url`)."""
    return _engine(url or database_url())


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    engine = create_engine(url, future=True, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn, _record) -> None:
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    metadata.create_all(engine)
    return engine


# ------------------------------------------------------------------- users
def create_driver(engine: Engine, username: str, password_hash: str, **details) -> int:
    with engine.begin() as conn:
        driver_id = conn.execute(insert(drivers).values(**details)).inserted_primary_key[0]
        conn.execute(
            insert(users).values(username=username, password_hash=password_hash, role="driver", driver_id=driver_id)
        )
    return driver_id


def create_admin(engine: Engine, username: str, password_hash: str) -> None:
    with engine.begin() as conn:
        conn.execute(insert(users).values(username=username, password_hash=password_hash, role="admin"))


def get_user(engine: Engine, username: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(users).where(users.c.username == username)).mappings().first()
    return dict(row) if row else None


def username_taken(engine: Engine, username: str) -> bool:
    return get_user(engine, username) is not None


def email_taken(engine: Engine, email: str) -> bool:
    with engine.connect() as conn:
        return conn.execute(select(drivers.c.id).where(drivers.c.email == email)).first() is not None


def set_password(engine: Engine, username: str, password_hash: str) -> bool:
    with engine.begin() as conn:
        result = conn.execute(update(users).where(users.c.username == username).values(password_hash=password_hash))
    return result.rowcount > 0


# ----------------------------------------------------------------- drivers
def get_driver(engine: Engine, driver_id: int) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(select(drivers).where(drivers.c.id == driver_id)).mappings().first()
    return dict(row) if row else None


def list_drivers(engine: Engine) -> pd.DataFrame:
    query = (
        select(drivers, users.c.username)
        .select_from(drivers.join(users, users.c.driver_id == drivers.c.id))
        .order_by(drivers.c.name)
    )
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def update_driver(engine: Engine, driver_id: int, **fields) -> None:
    with engine.begin() as conn:
        conn.execute(update(drivers).where(drivers.c.id == driver_id).values(**fields))


# ---------------------------------------------------------------- vehicles
def list_vehicles(engine: Engine, driver_id: int | None = None) -> pd.DataFrame:
    query = select(vehicles).order_by(vehicles.c.name)
    if driver_id is not None:
        query = query.where(vehicles.c.driver_id == driver_id)
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def add_vehicle(engine: Engine, driver_id: int, name: str, type: str, number: str, owner_name: str) -> int:
    with engine.begin() as conn:
        return conn.execute(
            insert(vehicles).values(driver_id=driver_id, name=name, type=type, number=number, owner_name=owner_name)
        ).inserted_primary_key[0]


def delete_vehicle(engine: Engine, vehicle_id: int, driver_id: int) -> None:
    """Delete a vehicle, but only if it belongs to ``driver_id``."""
    with engine.begin() as conn:
        conn.execute(vehicles.delete().where(vehicles.c.id == vehicle_id, vehicles.c.driver_id == driver_id))


def vehicle_number_taken(engine: Engine, number: str) -> bool:
    with engine.connect() as conn:
        return conn.execute(select(vehicles.c.id).where(vehicles.c.number == number)).first() is not None


# ---------------------------------------------------------------- journeys
def create_journey(
    engine: Engine,
    driver_id: int,
    vehicle_id: int,
    source: str,
    destination: str,
    start_date: date,
    expected_end_date: date | None = None,
    goods_type: str = "",
    distance_km: float = 0.0,
) -> int:
    with engine.begin() as conn:
        return conn.execute(
            insert(journeys).values(
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                source=source,
                destination=destination,
                start_date=start_date,
                expected_end_date=expected_end_date,
                goods_type=goods_type,
                distance_km=distance_km,
            )
        ).inserted_primary_key[0]


def complete_journey(engine: Engine, journey_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(update(journeys).where(journeys.c.id == journey_id).values(status="completed"))


def list_journeys(engine: Engine, driver_id: int | None = None) -> pd.DataFrame:
    query = (
        select(
            journeys,
            drivers.c.name.label("driver_name"),
            vehicles.c.name.label("vehicle_name"),
            vehicles.c.number.label("vehicle_number"),
        )
        .select_from(
            journeys.join(drivers, drivers.c.id == journeys.c.driver_id).outerjoin(
                vehicles, vehicles.c.id == journeys.c.vehicle_id
            )
        )
        .order_by(journeys.c.start_date.desc(), journeys.c.id.desc())
    )
    if driver_id is not None:
        query = query.where(journeys.c.driver_id == driver_id)
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


# ---------------------------------------------------------------- sessions
def save_session(
    engine: Engine,
    summary,
    started_at: datetime,
    ended_at: datetime,
    journey_id: int | None = None,
    driver_id: int | None = None,
) -> int:
    """Store a :class:`~drowsiness.detector.SessionSummary` and its event log."""
    with engine.begin() as conn:
        session_id = conn.execute(
            insert(sessions).values(
                journey_id=journey_id,
                driver_id=driver_id,
                started_at=started_at,
                ended_at=ended_at,
                duration_s=summary.duration_s,
                monitored_s=summary.monitored_s,
                perclos=summary.perclos,
                longest_closure_s=summary.longest_closure_s,
                alarms=summary.alarms,
                ear_threshold=summary.ear_threshold,
                **summary.counts(),
            )
        ).inserted_primary_key[0]
        if summary.events:
            conn.execute(
                insert(session_events),
                [{"session_id": session_id, "offset_s": t, "kind": kind} for t, kind in summary.events],
            )
    return session_id


def list_sessions(engine: Engine, driver_id: int | None = None, journey_id: int | None = None) -> pd.DataFrame:
    query = (
        select(sessions, drivers.c.name.label("driver_name"))
        .select_from(sessions.outerjoin(drivers, drivers.c.id == sessions.c.driver_id))
        .order_by(sessions.c.started_at)
    )
    if driver_id is not None:
        query = query.where(sessions.c.driver_id == driver_id)
    if journey_id is not None:
        query = query.where(sessions.c.journey_id == journey_id)
    with engine.connect() as conn:
        df = pd.read_sql(query, conn)
    for col in ("started_at", "ended_at"):
        df[col] = pd.to_datetime(df[col])
    return df


def list_events(engine: Engine, session_id: int) -> pd.DataFrame:
    query = select(session_events).where(session_events.c.session_id == session_id).order_by(session_events.c.offset_s)
    with engine.connect() as conn:
        return pd.read_sql(query, conn)


def count_rows(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return {
            t.name: conn.execute(select(func.count()).select_from(t)).scalar_one()
            for t in (drivers, vehicles, journeys, sessions)
        }
