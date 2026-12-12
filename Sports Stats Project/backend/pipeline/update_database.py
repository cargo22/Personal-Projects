# the sole responsibility of this file is to check if the Kaggle databases are on the most current version, then update it if not
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pipeline.fetch_kaggle_data import fetch_kaggle_data, save_kaggle_version
from sqlalchemy import text
from db_connection import engine
from pipeline.load_all import load_all
from pipeline.match_bbref_ids import match_bbref_ids
from pipeline.load_awards import load_awards
from pipeline.utils import RELOAD_BUFFER_DAYS
from datetime import timedelta

MAIN_DATASET = "eoinamoore/historical-nba-data-and-player-box-scores"
AWARDS_DATASET = "sumitrodatta/nba-aba-baa-stats"
AWARDS_FILE = "Player Award Shares.csv"

# the placeholder value from .env.example, so we can tell "never filled in" apart from a real token
KAGGLE_TOKEN_PLACEHOLDER = "your_kaggle_api_token_here"

# checking the Kaggle token before anything else, so a missing key gives one clear message
# instead of Kaggle's long login instructions buried in the logs
def kaggle_token_is_set():
    token = os.getenv("KAGGLE_API_TOKEN", "").strip()
    return token != "" and token != KAGGLE_TOKEN_PLACEHOLDER


# checks both Kaggle datasets for new versions, and loads whatever changed
def update_database():
    if not kaggle_token_is_set():
        print("KAGGLE_API_TOKEN is not set. Add your Kaggle API token to .env (see README, step 2), then run: docker compose up -d")
        sys.exit(1)

    awards_version = fetch_kaggle_data(AWARDS_DATASET, "awards_version", AWARDS_FILE)
    main_version = fetch_kaggle_data(MAIN_DATASET, "kaggle_version")
    if main_version is not None:
        # the "high-water mark": reload from a couple of weeks before our newest game.
        # an empty database (fresh machine/rebuild) has no newest game, so since = None and all of history loads
        with engine.connect() as conn:
            latest_date = conn.execute(text("SELECT MAX(date) FROM games")).scalar()

        if latest_date is None:
            since = None
        else:
            since = latest_date - timedelta(days=RELOAD_BUFFER_DAYS)

        load_all(since=since)

        # only reached if load_all didn't crash — now it's safe to mark this version as done
        save_kaggle_version("kaggle_version", main_version)

        if awards_version is not None:
            save_kaggle_version("awards_version", awards_version)

    elif awards_version is not None:
        match_bbref_ids()
        load_awards()
        save_kaggle_version("awards_version", awards_version)
    else:
        print("Database is already up to date!")


if __name__ == "__main__":
    update_database()
