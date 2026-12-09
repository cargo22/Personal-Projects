# this file is responsible for loading the Players.csv file into our PostgreSQL database.
# new players are inserted; for players we already have, only draft info and position are refreshed.

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR
from pipeline.update_active_players import update_active_players

# helper to remove duplicate players from the CSV, keeping only the real NBA player row (nbaFlag = 1) and dropping "ghost" copies of players from non-NBA games
def remove_player_duplicates(df):
    has_birthday = df["birthDate"].notna()
    with_bday = (df[has_birthday]
                 .sort_values("nbaFlag", ascending=False)
                 .drop_duplicates(subset=["firstName", "lastName", "birthDate"], keep="first"))
    # rows with no birthday can't be safely matched, so leave them untouched
    return pd.concat([with_bday, df[~has_birthday]])


# function to load players to the database
def load_players():
    print("\n--- Loading Players ---")
    db = SessionLocal()

    df = pd.read_csv(os.path.join(DATA_DIR, "Players.csv"))
    df = remove_player_duplicates(df)

    # one query up front instead of one per player (~6,800 queries)
    existing_players = {p.nba_player_id: p for p in db.query(db_tables.Player).all()}

    seeded = 0

    for _, row in df.iterrows():
        position = None

        # extracting player's position
        if row.get("guard") == 1:
            position = "G"
        elif row.get("forward") == 1:
            position = "F"
        elif row.get("center") == 1:
            position = "C"

        existing = existing_players.get(int(row["personId"]))

        # case for if the player already exists in the database. just update the values
        if existing:
            existing.draft_year = int(row["draftYear"]) if pd.notna(row.get("draftYear")) else existing.draft_year
            existing.draft_round = int(row["draftRound"]) if pd.notna(row.get("draftRound")) else existing.draft_round
            existing.draft_number = int(row["draftNumber"]) if pd.notna(row.get("draftNumber")) else existing.draft_number
            existing.position = position or existing.position
            continue

        # adding a brand new player to the database and assigning their values
        db.add(db_tables.Player(
            nba_player_id=int(row["personId"]),
            name=f"{row['firstName']} {row['lastName']}".strip(),
            first_name=row["firstName"] if pd.notna(row.get("firstName")) else None,
            last_name=row["lastName"] if pd.notna(row.get("lastName")) else None,
            position=position,
            height_inches=int(row["heightInches"]) if pd.notna(row.get("heightInches")) else None,
            weight_lbs=int(row["bodyWeightLbs"]) if pd.notna(row.get("bodyWeightLbs")) else None,
            jersey_number=str(row["jersey"]) if pd.notna(row.get("jersey")) else None,
            birthdate=pd.to_datetime(row["birthDate"]).date() if pd.notna(row.get("birthDate")) else None,
            country=row["country"] if pd.notna(row.get("country")) else None,
            school=row["school"] if pd.notna(row.get("school")) else None,
            draft_year=int(row["draftYear"]) if pd.notna(row.get("draftYear")) else None,
            draft_round=int(row["draftRound"]) if pd.notna(row.get("draftRound")) else None,
            draft_number=int(row["draftNumber"]) if pd.notna(row.get("draftNumber")) else None,
        ))
        seeded += 1

    db.commit()
    print(f"Players inserted: {seeded}")
    db.close()


if __name__ == "__main__":
    load_players()
