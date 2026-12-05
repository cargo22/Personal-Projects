# the sole responsibility of this file is to check if the kaggle database is on the most current version, then update it if not
# the necessary imports so that we know where we are in the directory
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text
from db_connection import engine

# the loaders that put the downloaded data into our PostgreSQL database
# (fetch_kaggle_data is imported later, inside the main block — see the note there)
from pipeline.load_all import load_all
from pipeline.match_bbref_ids import match_bbref_ids
from pipeline.load_awards import load_awards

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

if __name__ == "__main__":
    if not kaggle_token_is_set():
        print("KAGGLE_API_TOKEN is not set. Add your Kaggle API token to .env (see README, step 2), then run: docker compose up -d")
        sys.exit(1)

    # imported here, after the token check, because importing the kaggle library prints
    # its long login instructions right away when there's no token
    from pipeline.fetch_kaggle_data import fetch_kaggle_data, save_kaggle_version

    awards_version = fetch_kaggle_data(AWARDS_DATASET, "awards_version", AWARDS_FILE)
    main_version = fetch_kaggle_data(MAIN_DATASET, "kaggle_version")  
    if main_version is not None:
        # checking if the database already has box scores — if it's empty (a fresh
        # machine/rebuild), we need the full history, not just the recent-games shortcut
        with engine.connect() as conn:
            existing_box_scores = conn.execute(text("SELECT COUNT(*) FROM player_box_scores")).scalar()

        database_already_populated = existing_box_scores > 0
        load_all(recent_only=database_already_populated)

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