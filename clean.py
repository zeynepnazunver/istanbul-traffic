"""Step 2 of the pipeline: clean the messy traffic data, step by step.

Every cleaning step is one function. Each step says what the problem was,
what it caused, how it is fixed, and how many rows it touched. The results
go to:
    data/clean_traffic.parquet   the clean table (bonus: Parquet)
    data/cleaning_log.json       numbers and examples for the dashboard
    CLEANING_REPORT.md           the cleaning report

Only pandas / numpy library functions are used on the data, no row loops.
"""

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
RAW_PATH = DATA_DIR / "raw_traffic_announcements.csv"
PARQUET_PATH = DATA_DIR / "clean_traffic.parquet"
LOG_PATH = DATA_DIR / "cleaning_log.json"
REPORT_PATH = BASE_DIR / "CLEANING_REPORT.md"

ISTANBUL_BOX = {"lat_min": 40.80, "lat_max": 41.60, "lon_min": 27.95, "lon_max": 29.95}
DUPLICATE_SECONDS = 60
SHORT_EVENT_LIMIT_MIN = 24 * 60
PLANNED_EVENT_LIMIT_MIN = 90 * 24 * 60
DEFAULT_PIN_MIN_REPEATS = 300
AUTO_CLOSE_WINDOW = (27.0, 30.5)
AUTO_CLOSE_WINDOW_2 = (87.5, 90.0)
RARE_CATEGORY_LIMIT = 50
FULL_YEARS = range(2014, 2026)
PARQUET_ROW_GROUP = 20_000

TYPE_NAMES = {
    "Kaza Bildirimi": "Accident",
    "Araç Arızası": "Vehicle breakdown",
    "Bakım-Onarım Çalışması": "Maintenance work",
    "Yoğun Trafik": "Heavy traffic",
    "Yolun Trafiğe Kapanması": "Road closure",
    "Çevre Düzenlemesi": "Landscaping work",
    "Haber": "News",
    "Araç Yangını": "Vehicle fire",
    "Yol Yapım Çalışması": "Road construction",
    "Alt Yapı Çalışması": "Infrastructure work",
    "Etkinlik (Geçit, koşu, miting vb.)": "Public event",
    "Yolu Etkileyen Hava Koşulu": "Weather",
    "İmalat Çalışması": "Construction work",
    "Kontrollü Kapama (Protokol)": "Controlled closure",
    "Diğer": "Other",
    "Kavşak Durumları": "Other",
    "Yeni Kamera": "Other",
    "Yeni Sensör": "Other",
}
FERRY_TYPES = ["İDO Sefer Bildirisi", "Şehir Hatları Sefer Bildirisi"]
SHORT_EVENTS = ["Accident", "Vehicle breakdown", "Heavy traffic", "Vehicle fire"]

SEVERITY_NAMES = {
    "hasarlı": "Damage only",
    "zincirleme": "Chain collision",
    "yaralanmalı": "Injury",
    "can kaybı": "Fatal",
}
SEVERITY_RANK = {"Damage only": 1, "Chain collision": 2, "Injury": 3, "Fatal": 4}
PLACEHOLDERS = ["Seçiniz", "Bilgi yok", ""]

ROAD_PATTERNS = [
    ("15 Temmuz Bridge", r"15 temmuz|boğaziçi köp"),
    ("FSM Bridge", r"\bfsm\b|fatih sultan"),
    ("Yavuz Sultan Selim Bridge", r"yavuz sultan|\byss\b"),
    ("Eurasia Tunnel", r"avrasya"),
    ("D100 (E5)", r"\bd[- ]?100\b|\be[- ]?5\b"),
    ("TEM", r"\btem\b"),
    ("Basın Ekspres", r"basın ekspres"),
    ("Büyükdere Avenue", r"büyükdere"),
]

STEPS = []


def step(title, problem, effect, fix):
    """Register a cleaning step together with its explanation for the report."""
    def register(func):
        STEPS.append({"func": func, "title": title, "problem": problem, "effect": effect, "fix": fix})
        return func
    return register


def tr_lower(series):
    """Lower-case Turkish text correctly. Python turns 'İ' into 'i̇' (i + a dot) and 'I' into 'i'."""
    return series.str.replace("İ", "i", regex=False).str.replace("I", "ı", regex=False).str.lower()


def examples(before, after, mask, n=2):
    """Take a few before -> after pairs to show in the report."""
    picked = mask[mask].index[:n]
    return [[str(before[i]), str(after[i])] for i in picked]


@step("Extra spaces in titles",
      "Titles have spaces at the start or end, and double spaces inside.",
      "The same text looks different to the computer, so grouping and searching fail.",
      "str.strip() and replace every run of spaces with one space.")
def fix_spaces(df):
    old = df["title"]
    new = old.str.strip().str.replace(r"\s+", " ", regex=True)
    changed = old != new
    df["title"] = new.replace("", np.nan)
    return df, int(changed.sum()), examples(old, new, changed)


@step("Turkish İ and I in lower-case",
      "Plain Python lower() turns 'İSTİKAMETİ' into 'i̇sti̇kameti̇' (each i gets a separate dot) "
      "and 'Ispartakule' into 'ispartakule' (Turkish needs 'ı'). pandas' new string type does it differently.",
      "The same word gives different text depending on the tool, so searches like 'istikameti' miss rows.",
      "A small tr_lower() helper replaces İ -> i and I -> ı before lower(). All text matching uses it.")
def make_search_text(df):
    df["search_text"] = tr_lower(df["title"].fillna(""))
    has_upper_i = df["title"].fillna("").str.contains("[İI]", regex=True)
    python_lower = df["title"].astype(object).str.lower()
    return df, int(has_upper_i.sum()), examples(python_lower, df["search_text"], has_upper_i)


@step("Placeholder text instead of missing values",
      "Form defaults like 'Seçiniz' (Please select) and 'Bilgi yok' (No info) are stored as real categories.",
      "They would appear as extra accident types in every chart.",
      "Replace them with NaN, so they count as missing.")
def fix_placeholders(df):
    cols = ["accident_type", "accident_description"]
    real_text = df[cols].isin(PLACEHOLDERS) & df[cols].ne("")
    old = df["accident_type"].copy()
    df[cols] = df[cols].replace(PLACEHOLDERS, np.nan)
    return df, int(real_text.to_numpy().sum()), examples(old, df["accident_type"], real_text["accident_type"])


@step("Two date formats",
      "Some times have milliseconds (12:30:00.610), some do not (12:30:00).",
      "A strict parser fails on one of the formats.",
      "pd.to_datetime(format='mixed') reads both.")
def parse_dates(df):
    cols = ["start_time", "end_time", "intervention_time"]
    short = df[cols].apply(lambda col: col.str.len() == 19).any(axis=1)
    sample = [[t, "parsed"] for t in df.loc[short, "end_time"].head(1)] + [[t, "parsed"] for t in df.loc[~short, "end_time"].head(1)]
    df[cols] = df[cols].apply(pd.to_datetime, format="mixed")
    return df, int(short.sum()), sample


@step("Duplicate announcements",
      "The same announcement was entered twice: same title, started less than 60 seconds apart.",
      "One accident would be counted two times.",
      "Sort by title and time, use diff() inside each title, drop rows within 60 seconds of the previous one.")
def drop_duplicates(df):
    df = df.sort_values(["search_text", "start_time"])
    gap = df.groupby("search_text")["start_time"].diff().dt.total_seconds()
    dup = gap.le(DUPLICATE_SECONDS) & df["search_text"].ne("")
    removed = df[dup]
    df = df[~dup].sort_values("start_time")
    sample = [[t, "removed (second copy)"] for t in removed["title"].head(2)]
    return df, int(dup.sum()), sample


@step("Rows that are not road traffic",
      "Ferry timetable notices (İDO, Şehir Hatları) are mixed into the traffic data.",
      "They are about the sea, not roads, and would add noise to road statistics.",
      "Remove these two announcement types.")
def drop_ferry(df):
    ferry = df["type_tr"].isin(FERRY_TYPES)
    sample = [[t, "removed"] for t in df.loc[ferry, "title"].head(2)]
    return df[~ferry], int(ferry.sum()), sample


@step("Turkish category names and rare categories",
      "Categories are in Turkish, and some appear only once ('Yeni Kamera': new camera).",
      "English charts would be hard to read, and tiny categories make charts noisy.",
      "map() to English names; categories with fewer than 50 rows become 'Other'.")
def translate_types(df):
    df["event_type"] = df["type_tr"].map(TYPE_NAMES)
    counts = df["event_type"].map(df["event_type"].value_counts())
    rare = counts.lt(RARE_CATEGORY_LIMIT)
    df["event_type"] = df["event_type"].mask(rare, "Other")
    return df, int(rare.sum()), examples(df["type_tr"], df["event_type"], rare)


@step("Severity hidden inside a sentence",
      "accident_type is a sentence: 'trafik kazası (yaralanmalı)'. The useful part is in brackets.",
      "We cannot count injuries or deaths directly.",
      "str.extract() takes the word in brackets, then map() to English: Damage only, Chain collision, Injury, Fatal.")
def extract_severity(df):
    word = tr_lower(df["accident_type"]).str.extract(r"\((.*?)\)")[0]
    df["severity"] = word.map(SEVERITY_NAMES)
    found = df["severity"].notna()
    return df, int(found.sum()), examples(df["accident_type"], df["severity"], found)


@step("Title and severity disagree",
      "In many accidents the dropdown says one severity and the title says another "
      "(mostly dropdown 'damage only', title 'injury').",
      "Injuries would be under-counted.",
      "Titles are updated when new information arrives, the dropdown is not. "
      "Keep the more severe of the two (rank: damage < chain < injury < fatal).")
def resolve_severity(df):
    word = df["search_text"].str.extract(r"\((hasarlı|zincirleme|yaralanmalı|can kaybı)\)")[0]
    title_sev = word.map(SEVERITY_NAMES)
    rank_field = df["severity"].map(SEVERITY_RANK)
    rank_title = title_sev.map(SEVERITY_RANK)
    use_title = rank_title.gt(rank_field) | (rank_field.isna() & rank_title.notna() & df["event_type"].eq("Accident"))
    old = df["severity"].copy()
    df["severity"] = df["severity"].mask(use_title, title_sev)
    return df, int(use_title.sum()), examples(old, df["severity"], use_title)


@step("Closed lanes: -1 is a code, not a number",
      "closed_lane = -1 appears 16,000+ times, almost only for breakdowns and news.",
      "As a number, -1 would pull every average below zero.",
      "-1 means 'not recorded', so it becomes NaN.")
def fix_lane_minus_one(df):
    df["closed_lanes"] = pd.to_numeric(df["closed_lane"], errors="coerce")
    minus = df["closed_lanes"].eq(-1)
    df["closed_lanes"] = df["closed_lanes"].mask(minus)
    return df, int(minus.sum()), examples(df["closed_lane"], df["closed_lanes"], minus)


@step("Closed lanes: empty is not zero",
      "closed_lane is empty in 90,000+ rows, mostly breakdowns, closures and news.",
      "The easy fix fillna(0) would say 'no lane was closed' for all of them, "
      "and the average lanes closed would drop a lot.",
      "Empty stays NaN (we do not know). A written 0 stays 0: those are accidents and road works "
      "where the operator really chose 'no lane closed'.")
def keep_empty_lanes(df):
    empty = df["closed_lane"].eq("")
    real_zero = df["closed_lanes"].eq(0)
    sample = [["(empty)", "NaN, not 0"], ["0 (accident)", "0, a real zero"]] if real_zero.any() else []
    return df, int(empty.sum()), sample


@step("Closed lanes: 5 means 'all lanes'",
      "closed_lane = 5 goes with titles like 'Tüm şeritler trafiğe kapalı' (all lanes closed).",
      "Roads have different widths, so '5 lanes' is not a real count.",
      "Make a True/False column all_lanes_closed, and set the count to NaN.")
def fix_lane_five(df):
    five = df["closed_lanes"].eq(5)
    df["all_lanes_closed"] = five
    df["closed_lanes"] = df["closed_lanes"].mask(five)
    return df, int(five.sum()), examples(df["title"], df["all_lanes_closed"], five)


@step("Negative durations",
      "Some events end before they start.",
      "Average clearance time would be wrong (one row is -364 days).",
      "Duration = end - start. If it is negative, end time and duration become NaN. The row stays: "
      "the event did happen, we only do not know how long it took.")
def fix_negative_duration(df):
    df["duration_min"] = (df["end_time"] - df["start_time"]).dt.total_seconds() / 60
    negative = df["duration_min"].lt(0)
    df.loc[negative, ["end_time", "duration_min"]] = pd.NaT, np.nan
    return df, int(negative.sum()), []


@step("Impossible long durations",
      "Some accidents 'last' for months (the longest: 943 days). The announcement was never closed.",
      "One forgotten row can move the average clearance time by hours.",
      "Limit depends on the type: accidents, breakdowns, fires and heavy traffic over 24 hours "
      "become NaN; planned works may last long, so their limit is 90 days.")
def fix_long_duration(df):
    limit = np.where(df["event_type"].isin(SHORT_EVENTS), SHORT_EVENT_LIMIT_MIN, PLANNED_EVENT_LIMIT_MIN)
    too_long = df["duration_min"].gt(limit)
    old = (df["duration_min"] / 1440).round(1).astype(str) + " days"
    df["duration_min"] = df["duration_min"].mask(too_long)
    return df, int(too_long.sum()), examples(old, df["duration_min"], too_long)


@step("Automatic 30-minute closing",
      "About half of all durations fall in a narrow window around 28-30 minutes, and a second peak sits near 89 minutes. "
      "The peak starts in 2015. Real accidents do not end on a timer: the system closes old announcements by itself.",
      "The median duration would be '30 minutes', but that is the timer, not the clearance time.",
      "Durations in the timer windows (27-30.5 and 87.5-90 minutes) get duration_auto_closed = True "
      "and their duration becomes NaN, so clearance-time charts use only real closings.")
def flag_auto_closed(df):
    auto = df["duration_min"].between(*AUTO_CLOSE_WINDOW) | df["duration_min"].between(*AUTO_CLOSE_WINDOW_2)
    df["duration_auto_closed"] = auto
    old = df["duration_min"].round(1)
    df["duration_min"] = df["duration_min"].mask(auto)
    return df, int(auto.sum()), examples(old, df["duration_min"], auto)


@step("Intervention before the event",
      "intervention_time is earlier than start_time in some rows. Also, in 91% of rows it equals end_time.",
      "It looks like a response time, but it is not one.",
      "Times before the start become NaN, and the column is not used as 'response time'.")
def fix_intervention(df):
    early = df["intervention_time"].lt(df["start_time"])
    df["intervention_time"] = df["intervention_time"].mask(early)
    return df, int(early.sum()), []


@step("One road, many spellings",
      "The same road is written as TEM / Tem, D100 / D-100 / D 100 / E5, FSM / Fsm / Fatih Sultan.",
      "One road would be split into several groups.",
      "Regular expressions on the Turkish-lower-case text, and np.select() picks the first match.")
def extract_road(df):
    text = df["search_text"]
    conditions = [text.str.contains(pattern, regex=True) for _, pattern in ROAD_PATTERNS]
    names = [name for name, _ in ROAD_PATTERNS]
    df["road"] = np.select(conditions, names, default="Other")
    variants = text.str.contains(r"\btem\b") & ~df["title"].fillna("").str.contains("TEM")
    return df, int(df["road"].ne("Other").sum()), examples(df["title"], df["road"], variants)


@step("A bridge that changed its name",
      "The Bosphorus Bridge ('Boğaziçi Köprüsü') was renamed '15 Temmuz Şehitler Köprüsü' in 2016. "
      "The old name stops in 2016 and the new one starts.",
      "By name only, it looks like two bridges, each with half the history.",
      "Both names map to one road: '15 Temmuz Bridge'.")
def merge_bridge_names(df):
    old_name = df["search_text"].str.contains("boğaziçi köp")
    return df, int(old_name.sum()), examples(df["title"], df["road"], old_name)


@step("Direction and lane hidden in the text",
      "'D100 İncirli-Şirinevler Yönü, sağ şerit trafik kazası' holds a from-place, a to-place and a lane.",
      "We cannot filter by direction or lane.",
      "str.extract() with regex: 'A - B Yönü / İstikameti' gives from/to, '(sağ|sol|orta) şerit' gives the lane.")
def extract_direction(df):
    parts = df["title"].str.extract(r"^(.*?)\s*[-–]\s*(.*?)\s+(?:[Yy]önü|[Yy]önünde|[İi]stikameti)")
    df["direction_from"] = parts[0].str.strip()
    df["direction_to"] = parts[1].str.replace(r"\(.*?\)", "", regex=True).str.strip()
    lane = df["search_text"].str.extract(r"\b(sağ|sol|orta|emniyet)\s+şerit")[0]
    df["lane_side"] = lane.map({"sağ": "Right", "sol": "Left", "orta": "Middle", "emniyet": "Shoulder"})
    found = df["direction_to"].notna()
    return df, int(found.sum()), examples(df["title"], df["direction_to"], found)


@step("Coordinates with low precision",
      "A few coordinates have only 1 or 2 decimals (41.0, 29.05).",
      "2 decimals is about 1 km of error: the point can land in the sea.",
      "Count decimals with str.split('.'); fewer than 3 decimals become NaN.")
def fix_precision(df):
    decimals = df["latitude"].str.split(".").str[1].str.len().fillna(0)
    low = decimals.lt(3)
    df["lat"] = pd.to_numeric(df["latitude"], errors="coerce").mask(low)
    df["lon"] = pd.to_numeric(df["longitude"], errors="coerce").mask(low)
    return df, int(low.sum()), examples(df["latitude"], df["lat"], low)


@step("Points outside Istanbul",
      "Some points are in the sea or in other cities.",
      "They would stretch the map and create fake hot spots.",
      "Keep only points inside the Istanbul box (lat 40.80-41.60, lon 27.95-29.95); others become NaN. "
      "The row stays for time statistics.")
def fix_outside(df):
    box = ISTANBUL_BOX
    inside = df["lat"].between(box["lat_min"], box["lat_max"]) & df["lon"].between(box["lon_min"], box["lon_max"])
    outside = df["lat"].notna() & ~inside
    old = df["latitude"] + ", " + df["longitude"]
    df[["lat", "lon"]] = df[["lat", "lon"]].mask(outside)
    return df, int(outside.sum()), examples(old, df["lat"], outside)


@step("Default map pins",
      "35 exact points repeat 300+ times. The operator picked the road's default pin, not the real place.",
      "A hexbin map shows a fake hot spot at each default pin.",
      "groupby on lat+lon with transform('size'); points used 300+ times get location_quality = 'default pin'. "
      "They still count for roads and times, but not on the map.")
def flag_default_pins(df):
    repeats = df.groupby(["lat", "lon"])["lat"].transform("size")
    pin = repeats.ge(DEFAULT_PIN_MIN_REPEATS)
    df["location_quality"] = np.select([df["lat"].isna(), pin], ["missing", "default pin"], default="exact")
    return df, int(pin.sum()), []


@step("Incomplete years",
      "The data starts in February 2013 and stops in December 2026.",
      "A yearly chart would show fake drops in 2013 and 2026.",
      "Add full_year = True only for 2014-2025, and yearly charts use only those years.")
def flag_full_years(df):
    df["year"] = df["start_time"].dt.year
    df["full_year"] = df["year"].isin(FULL_YEARS)
    return df, int((~df["full_year"]).sum()), []


def add_time_columns(df):
    df["month"] = df["start_time"].dt.to_period("M").dt.to_timestamp()
    df["hour"] = df["start_time"].dt.hour
    df["weekday"] = df["start_time"].dt.day_name()
    return df


def load_raw():
    raw = pd.read_csv(RAW_PATH, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return raw.rename(columns={
        "announcement_id": "id",
        "announcement_starting_datetime": "start_time",
        "announcement_ending_datetime": "end_time",
        "announcement_title": "title",
        "announcement_type_desc": "type_tr",
        "intervention_datetime": "intervention_time",
    })


def write_report(log, raw_rows, clean_rows):
    lines = [
        "# Cleaning Report",
        "",
        "Data set: Istanbul Traffic Management Center announcements, 2013-2026 "
        "(data.ibb.gov.tr, `Ulaşım Yönetim Merkezi Trafik Duyuruları Verisi`).",
        "",
        f"Raw: **{raw_rows:,} rows**, 11 columns, everything read as text first so pandas guesses nothing. "
        f"Clean: **{clean_rows:,} rows**.",
        "",
        "Rows are removed only when they are copies or not road traffic. "
        "Bad values inside a good row become NaN, so the row still counts where it is valid.",
        "",
        "| # | Step | Rows affected |",
        "|---|------|---------------|",
    ]
    lines += [f"| {i} | {s['title']} | {s['rows']:,} |" for i, s in enumerate(log, 1)]
    for i, s in enumerate(log, 1):
        lines += ["", f"## {i}. {s['title']}", "",
                  f"- **Problem:** {s['problem']}",
                  f"- **What it caused:** {s['effect']}",
                  f"- **Fix:** {s['fix']}",
                  f"- **Rows affected:** {s['rows']:,}"]
        if s["examples"]:
            lines.append("- **Examples:** " + "; ".join(f"`{b}` → `{a}`" for b, a in s["examples"]))
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def clean():
    started = time.time()
    df = load_raw()
    raw_rows = len(df)
    raw_sample = pd.read_csv(RAW_PATH, nrows=8, dtype=str, keep_default_na=False, encoding="utf-8-sig").to_dict(orient="records")
    print(f"Raw data: {raw_rows:,} rows")
    log = []
    for s in STEPS:
        before = len(df)
        df, affected, sample = s["func"](df)
        log.append({k: s[k] for k in ("title", "problem", "effect", "fix")} |
                   {"rows": affected, "rows_before": before, "rows_after": len(df), "examples": sample})
        print(f"  {len(log):>2}. {s['title']:<45} {affected:>8,} rows")
    df = add_time_columns(df)
    keep = ["id", "start_time", "end_time", "duration_min", "duration_auto_closed", "event_type", "severity", "road",
            "direction_from", "direction_to", "lane_side", "closed_lanes", "all_lanes_closed",
            "lat", "lon", "location_quality", "year", "month", "hour", "weekday", "full_year", "title"]
    df = df[keep].astype({"id": "int64"}).reset_index(drop=True)
    df = df.sort_values("start_time", ignore_index=True)
    df.to_parquet(PARQUET_PATH, index=False, row_group_size=PARQUET_ROW_GROUP)
    LOG_PATH.write_text(json.dumps({"raw_rows": raw_rows, "clean_rows": len(df), "steps": log,
                                    "raw_sample": raw_sample}, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")
    write_report(log, raw_rows, len(df))
    print(f"Clean data: {len(df):,} rows -> {PARQUET_PATH.name} ({time.time() - started:.1f} s)")
    return df


if __name__ == "__main__":
    clean()
