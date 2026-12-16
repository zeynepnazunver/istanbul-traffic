"""Step 1 of the pipeline: download the raw, messy data set.

Source: Istanbul Metropolitan Municipality open data portal (data.ibb.gov.tr),
"Ulaşım Yönetim Merkezi Trafik Duyuruları Verisi" - every traffic announcement
of the Istanbul Traffic Management Center since 2013.
"""

from pathlib import Path

import requests

DATA_DIR = Path(__file__).parent / "data"
RAW_PATH = DATA_DIR / "raw_traffic_announcements.csv"
PORTAL_API = "https://data.ibb.gov.tr/api/3/action/package_show"
DATASET_ID = "ulasim-yonetim-merkezi-trafik-duyurulari-verisi"


def find_csv_url():
    """Ask the portal's API for the newest CSV link, because the file name changes with every update."""
    response = requests.get(PORTAL_API, params={"id": DATASET_ID}, timeout=30)
    response.raise_for_status()
    resources = response.json()["result"]["resources"]
    csv_files = [r for r in resources if r.get("format", "").upper() == "CSV"]
    return csv_files[0]["url"]


def download(force=False):
    if RAW_PATH.exists() and not force:
        print(f"Raw data already here: {RAW_PATH.name}")
        return RAW_PATH
    DATA_DIR.mkdir(exist_ok=True)
    url = find_csv_url()
    print("Downloading", url)
    with requests.get(url, stream=True, timeout=120) as response:
        response.raise_for_status()
        with open(RAW_PATH, "wb") as file:
            for chunk in response.iter_content(chunk_size=1 << 20):
                file.write(chunk)
    print(f"Saved {RAW_PATH.stat().st_size / 1e6:.1f} MB to {RAW_PATH.name}")
    return RAW_PATH


if __name__ == "__main__":
    download()
