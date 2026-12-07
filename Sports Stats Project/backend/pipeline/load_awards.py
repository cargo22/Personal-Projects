# this file is responsible for loading the player awards CSV into our database

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, nba_awards_only

# function that takes the awards csv and loads it to the database
def load_awards():
    print("\n--- Loading Awards ---")

    # creating a live connection to PostgreSQL
    db = SessionLocal()

    # delete table before every run, since we have no constraints on the awards table and we want to make sure we are always loading the most up to date data
    db.query(db_tables.Award).delete()

    # using pandas to read the player awards csv
    df = pd.read_csv(os.path.join(DATA_DIR, "Player Award Shares.csv"), encoding="utf-8")

    # NOTE: the CSV contains awards from before the NBA, so we are injesting only NBA awards 
    df = nba_awards_only(df)

    seeded = 0

    # NOTE: the file we use for awards comes from a database that uses Basketball Reference, not the NBA
    # so we need to convert the Basketball Reference player id's to our own player id's in order to link the award to the correct player
    bbref_to_ours = {p.bbref_player_id: p.id for p in db.query(db_tables.Player).all() if p.bbref_player_id}

    for _, row in df.iterrows():
        # skips rows where season or player name is missing
        if pd.isna(row.get("season")) or pd.isna(row.get("player")):
            continue

        # converting year won to associated season
        # aka 2006 -> 2005-06
        season_year = int(row["season"])
        season = f"{season_year - 1}-{str(season_year)[2:]}"

        db.add(db_tables.Award(
            season=season,
            award=str(row["award"]).strip().lower(),
            player_name=str(row["player"]).strip(),
            winner=bool(row["winner"]),
            share=float(row["share"]) if pd.notna(row.get("share")) else None,
            player_id=bbref_to_ours.get(row["player_id"]),
        ))
        seeded += 1

    # finalizing changes
    db.commit()

    print(f"Awards inserted: {seeded}")
    db.close()


if __name__ == "__main__":
    load_awards()
