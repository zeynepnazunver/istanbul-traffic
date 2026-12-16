"""Step 3 of the pipeline: store the clean data in a SQLite database.

Data model (3 tables):
    event_types (id, name)              Accident, Vehicle breakdown, ...
    roads       (id, name)              D100 (E5), TEM, FSM Bridge, ...
    events      (id, type_id -> event_types.id, road_id -> roads.id, ...)
"""

import sqlite3
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).parent
PARQUET_PATH = BASE_DIR / "data" / "clean_traffic.parquet"
DB_PATH = BASE_DIR / "data" / "traffic.db"

SCHEMA = """
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS event_types;
DROP TABLE IF EXISTS roads;

CREATE TABLE event_types (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE roads (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE events (
    id                   INTEGER PRIMARY KEY,
    type_id              INTEGER NOT NULL REFERENCES event_types(id),
    road_id              INTEGER NOT NULL REFERENCES roads(id),
    start_time           TEXT NOT NULL,
    end_time             TEXT,
    duration_min         REAL,
    duration_auto_closed INTEGER NOT NULL,
    severity             TEXT,
    direction_from       TEXT,
    direction_to         TEXT,
    lane_side            TEXT,
    closed_lanes         INTEGER,
    all_lanes_closed     INTEGER NOT NULL,
    lat                  REAL,
    lon                  REAL,
    location_quality     TEXT NOT NULL,
    year                 INTEGER NOT NULL,
    month                TEXT NOT NULL,
    hour                 INTEGER NOT NULL,
    weekday              TEXT NOT NULL,
    full_year            INTEGER NOT NULL,
    title                TEXT
);
CREATE INDEX idx_events_type ON events(type_id);
CREATE INDEX idx_events_road ON events(road_id);
CREATE INDEX idx_events_start ON events(start_time);
CREATE INDEX idx_events_year ON events(year);
"""


def lookup_table(values):
    """Make an id/name table from the unique values of one column."""
    names = sorted(values.dropna().unique())
    return pd.DataFrame({"id": range(1, len(names) + 1), "name": names})


def build_events(df, types, roads):
    events = df.copy()
    events["type_id"] = events["event_type"].map(types.set_index("name")["id"])
    events["road_id"] = events["road"].map(roads.set_index("name")["id"])
    for col in ["start_time", "end_time"]:
        events[col] = events[col].dt.strftime("%Y-%m-%d %H:%M:%S")
    events["month"] = events["month"].dt.strftime("%Y-%m")
    events["closed_lanes"] = events["closed_lanes"].astype("Int64")
    for col in ["duration_auto_closed", "all_lanes_closed", "full_year"]:
        events[col] = events[col].astype(int)
    return events.drop(columns=["event_type", "road"])


def load():
    df = pd.read_parquet(PARQUET_PATH)
    types = lookup_table(df["event_type"])
    roads = lookup_table(df["road"])
    events = build_events(df, types, roads)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        types.to_sql("event_types", conn, if_exists="append", index=False)
        roads.to_sql("roads", conn, if_exists="append", index=False)
        events.to_sql("events", conn, if_exists="append", index=False, chunksize=20000)
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("event_types", "roads", "events")}
        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    print(f"Database {DB_PATH.name}: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()))
    print("Foreign key problems:", len(broken))
    return counts


if __name__ == "__main__":
    load()
