"""Bonus: read the clean Parquet file, but load only the columns and rows we need.

Parquet stores data column by column, with min/max statistics for each block.
So pandas (with pyarrow) can skip the columns we do not ask for, and skip
row blocks that cannot match the filter. A CSV must always be read in full.

Example question: fatal and injury accidents on the D100 in 2025.
"""

import time
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq

DATA_DIR = Path(__file__).parent / "data"
PARQUET_PATH = DATA_DIR / "clean_traffic.parquet"
RAW_CSV_PATH = DATA_DIR / "raw_traffic_announcements.csv"

COLUMNS = ["start_time", "road", "severity", "hour", "lat", "lon"]
FILTERS = [
    ("year", "==", 2025),
    ("event_type", "==", "Accident"),
    ("road", "==", "D100 (E5)"),
    ("severity", "in", ["Injury", "Fatal"]),
]


def megabytes(df):
    return df.memory_usage(deep=True).sum() / 1e6


def read_selected():
    """Only 6 columns, only the matching rows."""
    start = time.perf_counter()
    df = pd.read_parquet(PARQUET_PATH, columns=COLUMNS, filters=FILTERS)
    return df, time.perf_counter() - start


def read_everything():
    """The whole clean file, for comparison."""
    start = time.perf_counter()
    df = pd.read_parquet(PARQUET_PATH)
    return df, time.perf_counter() - start


def read_raw_csv():
    """The raw CSV: no way to skip anything."""
    start = time.perf_counter()
    df = pd.read_csv(RAW_CSV_PATH)
    return df, time.perf_counter() - start


def row_groups_read():
    """How many row groups (blocks of 20,000 rows) can match year 2025, out of all of them."""
    total = pq.ParquetFile(PARQUET_PATH).num_row_groups
    fragment = next(ds.dataset(PARQUET_PATH).get_fragments())
    matching = len(fragment.split_by_row_group(ds.field("year") == 2025))
    return matching, total


def main():
    selected, t_sel = read_selected()
    full, t_full = read_everything()
    print(f"{'What was read':<32}{'Rows':>10}{'Columns':>9}{'Memory MB':>11}{'Seconds':>9}")
    if RAW_CSV_PATH.exists():
        raw, t_raw = read_raw_csv()
        print(f"{'Raw CSV (everything)':<32}{len(raw):>10,}{raw.shape[1]:>9}{megabytes(raw):>11.1f}{t_raw:>9.2f}")
    print(f"{'Clean Parquet (everything)':<32}{len(full):>10,}{full.shape[1]:>9}{megabytes(full):>11.1f}{t_full:>9.2f}")
    print(f"{'Clean Parquet (only needed)':<32}{len(selected):>10,}{selected.shape[1]:>9}{megabytes(selected):>11.1f}{t_sel:>9.2f}")
    matching, total = row_groups_read()
    print(f"\nRow groups read for 2025: {matching} of {total}. The other {total - matching} are skipped without reading.")
    print()
    print("Injury and fatal accidents on the D100 in 2025, by hour:")
    print(selected.groupby("hour").size().rename("accidents").to_frame().T.to_string())


if __name__ == "__main__":
    main()
