"""Step 4 of the pipeline: the web dashboard.

Run it with:
    streamlit run app.py

Two pages:
    Dashboard  charts and alerts about accidents in Istanbul (data from SQLite)
    Pipeline   the whole pipeline: messy data, every cleaning step, database, Parquet
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.figure_factory as ff
import pyarrow.parquet as pq
import streamlit as st

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "traffic.db"
LOG_PATH = DATA_DIR / "cleaning_log.json"
PARQUET_PATH = DATA_DIR / "clean_traffic.parquet"
RAW_PATH = DATA_DIR / "raw_traffic_announcements.csv"

ORANGE = "#E07A2F"
NAVY = "#14213D"
SEVERITY_ORDER = ["Damage only", "Chain collision", "Injury", "Fatal"]
SEVERITY_COLORS = {"Damage only": "#9AA4B5", "Chain collision": "#E5A93B", "Injury": ORANGE, "Fatal": "#8E2F14"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ALERT_CHANGE_PERCENT = 10

ACCIDENTS_SQL = """
SELECT e.id, e.start_time, e.year, e.month, e.hour, e.weekday, e.full_year,
       e.severity, e.duration_min, e.duration_auto_closed,
       e.lat, e.lon, e.location_quality, e.lane_side, r.name AS road
FROM events e
JOIN roads r       ON r.id = e.road_id
JOIN event_types t ON t.id = e.type_id
WHERE t.name = 'Accident'
"""

st.set_page_config(page_title="Istanbul Traffic Accidents", page_icon="🚗", layout="wide")


def query(sql, params=()):
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql, conn, params=params)


@st.cache_data
def load_accidents():
    df = query(ACCIDENTS_SQL)
    df["start_time"] = pd.to_datetime(df["start_time"])
    df["month"] = pd.to_datetime(df["month"])
    return df


@st.cache_data
def load_log():
    return json.loads(LOG_PATH.read_text(encoding="utf-8"))


def sidebar_filters(df):
    st.sidebar.header("Filters")
    years = st.sidebar.slider("Years", int(df["year"].min()), int(df["year"].max()), (2014, 2025))
    roads = st.sidebar.multiselect("Roads", sorted(df["road"].unique()), placeholder="All roads")
    severities = st.sidebar.multiselect("Severity", SEVERITY_ORDER, placeholder="All severities")
    mask = df["year"].between(*years)
    if roads:
        mask &= df["road"].isin(roads)
    if severities:
        mask &= df["severity"].isin(severities)
    st.sidebar.caption("Data: Istanbul Traffic Management Center (data.ibb.gov.tr), cleaned in 23 steps.")
    return df[mask], years


def percent_change(new, old):
    return (new - old) / old * 100 if old else float("nan")


def show_alerts(df, all_accidents):
    """The notification part: rules that turn numbers into warnings."""
    st.subheader("🔔 Alerts")
    full = df[df["full_year"].eq(1)]
    by_year = full.groupby("year").size()
    if len(by_year) >= 2:
        last, prev = by_year.index[-1], by_year.index[-2]
        change = percent_change(by_year[last], by_year[prev])
        text = f"Accidents in {last}: {by_year[last]:,} ({change:+.0f}% compared with {prev})."
        (st.error if change >= ALERT_CHANGE_PERCENT else st.success if change < 0 else st.info)(text)

    end = all_accidents["start_time"].max()
    recent = all_accidents["start_time"].between(end - pd.Timedelta(days=30), end)
    year_ago = all_accidents["start_time"].between(end - pd.Timedelta(days=395), end - pd.Timedelta(days=365))
    recent_change = percent_change(recent.sum(), year_ago.sum())
    if recent_change >= ALERT_CHANGE_PERCENT:
        st.warning(f"Last 30 days of data: {recent.sum():,} accidents, {recent_change:+.0f}% "
                   f"compared with the same 30 days one year before.")

    serious = df[df["severity"].isin(["Injury", "Fatal"])]
    if not serious.empty:
        worst_hour = serious.groupby("hour").size().idxmax()
        st.info(f"Most injury and fatal accidents in this selection happen at {worst_hour:02d}:00-{worst_hour:02d}:59.")


def kpis(df):
    real = df["duration_min"].dropna()
    serious_share = df["severity"].isin(["Injury", "Fatal"]).mean() * 100
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Accidents", f"{len(df):,}")
    c2.metric("Injury or fatal", f"{serious_share:.1f}%")
    c3.metric("Median clearance time", f"{real.median():.0f} min" if len(real) else "-",
              help="Only real closings. Timer closings (about 30 min) are excluded.")
    c4.metric("Timer closings removed", f"{df['duration_auto_closed'].mean() * 100:.0f}%",
              help="Announcements closed by the system's timer, not by the operator.")


def hexbin_map(df):
    exact = df[df["location_quality"].eq("exact")]
    fig = ff.create_hexbin_map(
        data_frame=exact, lat="lat", lon="lon", nx_hexagon=45, opacity=0.65, min_count=1,
        color_continuous_scale="OrRd", labels={"color": "Accidents"},
        map_style="carto-positron", zoom=9.2, center={"lat": 41.03, "lon": 28.95},
    )
    fig.update_layout(margin=dict(l=0, r=0, t=0, b=0), height=520)
    return fig, len(df) - len(exact)


def hour_weekday_heatmap(df):
    table = df.pivot_table(index="weekday", columns="hour", values="id", aggfunc="count").reindex(WEEKDAYS)
    fig = px.imshow(table, color_continuous_scale="OrRd", aspect="auto",
                    labels={"x": "Hour of day", "y": "", "color": "Accidents"})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=330)
    return fig


def monthly_trend(df):
    monthly = df[df["full_year"].eq(1)].groupby("month").size().rename("accidents").to_frame()
    monthly["12-month average"] = monthly["accidents"].rolling(12, center=True).mean()
    fig = px.line(monthly, y=["accidents", "12-month average"],
                  color_discrete_map={"accidents": "#C9D3E3", "12-month average": ORANGE},
                  labels={"value": "Accidents per month", "month": "", "variable": ""})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=330, legend=dict(orientation="h", y=1.1))
    return fig


def roads_bar(df):
    known = df[df["road"].ne("Other")]
    table = (known.groupby(["road", "severity"]).size().rename("accidents").reset_index())
    order = known["road"].value_counts().index[::-1]
    fig = px.bar(table, x="accidents", y="road", color="severity", orientation="h",
                 category_orders={"road": list(order), "severity": SEVERITY_ORDER},
                 color_discrete_map=SEVERITY_COLORS, labels={"road": "", "accidents": "Accidents"})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=330, legend=dict(orientation="h", y=1.15))
    return fig


def clearance_box(df):
    real = df.dropna(subset=["duration_min", "severity"])
    fig = px.box(real, x="severity", y="duration_min", color="severity", points=False, log_y=True,
                 category_orders={"severity": SEVERITY_ORDER}, color_discrete_map=SEVERITY_COLORS,
                 labels={"duration_min": "Minutes until the road is clear (log scale)", "severity": ""})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=330, showlegend=False)
    return fig


def dashboard_page():
    accidents = load_accidents()
    df, years = sidebar_filters(accidents)
    st.title("🚗 Istanbul Traffic Accidents")
    st.caption(f"{years[0]}-{years[1]} · {len(df):,} accidents after cleaning")
    if df.empty:
        st.warning("No accidents match these filters.")
        return
    kpis(df)
    show_alerts(df, accidents)

    st.subheader("Where do accidents happen?")
    fig, hidden = hexbin_map(df)
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Hexbin, not scatter: 100,000+ points would cover each other. "
               f"{hidden:,} accidents with a default pin or no location are not on the map.")

    left, right = st.columns(2)
    with left:
        st.subheader("When? Hour × weekday")
        st.plotly_chart(hour_weekday_heatmap(df), width="stretch")
    with right:
        st.subheader("Is it getting worse? Per month")
        st.plotly_chart(monthly_trend(df), width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Which roads?")
        st.plotly_chart(roads_bar(df), width="stretch")
    with right:
        st.subheader("How long until the road is clear?")
        st.plotly_chart(clearance_box(df), width="stretch")
        st.caption("Box plot on a log scale: a few long cases would squash everything else.")


def raw_duration_chart():
    raw = query("""
        SELECT (julianday(end_time) - julianday(start_time)) * 1440 AS minutes, duration_auto_closed
        FROM events WHERE end_time IS NOT NULL
    """)
    raw = raw[raw["minutes"].between(0, 150)]
    raw["kind"] = raw["duration_auto_closed"].map({1: "Timer closing (removed)", 0: "Real closing (kept)"})
    fig = px.histogram(raw, x="minutes", color="kind", nbins=150,
                       color_discrete_map={"Timer closing (removed)": "#8E2F14", "Real closing (kept)": "#9AA4B5"},
                       labels={"minutes": "Duration in minutes", "kind": ""})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=330, legend=dict(orientation="h", y=1.1),
                      yaxis_title="Announcements", bargap=0)
    return fig


def pipeline_page():
    log = load_log()
    st.title("🧹 The Pipeline")
    st.markdown("**Messy CSV → cleaning in pandas → SQLite database → web dashboard**, all in code: "
                "`download.py` → `clean.py` → `load_db.py` → `app.py` (or `run_pipeline.py` for everything).")

    st.header("1. The messy data")
    c1, c2, c3 = st.columns(3)
    c1.metric("Rows", f"{log['raw_rows']:,}")
    c2.metric("Columns", "11")
    if RAW_PATH.exists():
        c3.metric("File size", f"{RAW_PATH.stat().st_size / 1e6:.0f} MB")
    st.caption("Istanbul Traffic Management Center announcements, Feb 2013 - Dec 2026. First rows, exactly as they come:")
    st.dataframe(pd.DataFrame(log["raw_sample"]), width="stretch", hide_index=True)

    st.header(f"2. Cleaning: {len(log['steps'])} steps")
    steps = pd.DataFrame(log["steps"])
    steps["step"] = [f"{i}. {t}" for i, t in enumerate(steps["title"], 1)]
    fig = px.bar(steps.iloc[::-1], x="rows", y="step", orientation="h", log_x=True,
                 color_discrete_sequence=[ORANGE], labels={"rows": "Rows affected (log scale)", "step": ""})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), height=620)
    st.plotly_chart(fig, width="stretch")
    st.info(f"Rows: {log['raw_rows']:,} → {log['clean_rows']:,}. Rows are removed only when they are copies or not "
            "road traffic. A bad value inside a good row becomes NaN, so the row still counts where it is valid.")

    st.subheader("The hardest one: a timer that looks like data")
    st.plotly_chart(raw_duration_chart(), width="stretch")
    st.caption("About half of all announcements 'last' 28-30 minutes. That is the system closing old announcements, "
               "not the road being cleared. With the timer closings the median is about 30 minutes; without them it is about 52.")

    for i, s in enumerate(log["steps"], 1):
        with st.expander(f"Step {i}: {s['title']}  ·  {s['rows']:,} rows"):
            st.markdown(f"**Problem:** {s['problem']}  \n**What it caused:** {s['effect']}  \n**Fix:** {s['fix']}")
            if s["examples"]:
                st.table(pd.DataFrame(s["examples"], columns=["Before", "After"]))

    st.header("3. The database (SQLite)")
    left, right = st.columns([1, 1])
    with left:
        st.graphviz_chart("""
            digraph { rankdir=LR; node [shape=record, fontname=Helvetica, fontsize=11];
              event_types [label="event_types|id PK|name UNIQUE"];
              roads [label="roads|id PK|name UNIQUE"];
              events [label="events|id PK|type_id FK|road_id FK|start_time|duration_min|severity|lat, lon|..."];
              event_types -> events [label="1 : N"]; roads -> events [label="1 : N"]; }
        """)
    with right:
        counts = query("""
            SELECT 'event_types' AS "table", COUNT(*) AS rows FROM event_types
            UNION ALL SELECT 'roads', COUNT(*) FROM roads
            UNION ALL SELECT 'events', COUNT(*) FROM events
        """)
        st.dataframe(counts, hide_index=True, width="stretch")
        sql = ("SELECT t.name AS type, COUNT(*) AS events\nFROM events e\n"
               "JOIN event_types t ON t.id = e.type_id\nGROUP BY t.name\nORDER BY events DESC\nLIMIT 5")
        st.code(sql, language="sql")
        st.dataframe(query(sql), hide_index=True, width="stretch")

    st.header("4. Parquet (bonus)")
    meta = pq.ParquetFile(PARQUET_PATH).metadata
    c1, c2, c3 = st.columns(3)
    c1.metric("Parquet file", f"{PARQUET_PATH.stat().st_size / 1e6:.0f} MB")
    c2.metric("Row groups", meta.num_row_groups)
    c3.metric("Columns", meta.num_columns)
    st.markdown("`parquet_reader.py` reads only 6 columns and only the 2025 D100 injury/fatal accidents: "
                "about 1,000 rows instead of 266,000, and it skips the row groups of other years.")

    st.header("5. The dashboard")
    st.markdown("Use the **Dashboard** page in the sidebar.")


page = st.sidebar.radio("Page", ["Dashboard", "Pipeline"])
if page == "Dashboard":
    dashboard_page()
else:
    pipeline_page()
