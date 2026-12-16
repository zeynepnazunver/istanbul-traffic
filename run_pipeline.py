"""Run the whole pipeline in order:
    1. download.py   messy CSV from the Istanbul open data portal
    2. clean.py      cleaning steps -> Parquet + cleaning report
    3. load_db.py    clean data -> SQLite database
Then start the dashboard with:  streamlit run app.py
"""

import clean
import download
import load_db


def main():
    print("1/3 Download")
    download.download()
    print("\n2/3 Clean")
    clean.clean()
    print("\n3/3 Database")
    load_db.load()
    print("\nDone. Start the dashboard with:  streamlit run app.py")


if __name__ == "__main__":
    main()
