# this file is responsible for loading the teams CSV into our database
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR


def load_teams():
    print("\n--- Loading Teams ---")
    db = SessionLocal()

    df = pd.read_csv(os.path.join(DATA_DIR, "TeamHistories.csv"))

    # narrowing down to just the 30 current NBA franchises:
    # - seasonActiveTill == 2100 marks a team that is still active
    # - league == 'NBA' drops international and All-Star teams
    # - the 1610612xxx id format is the NBA's real team id (filters out the 9xxx placeholders)
    df = df[
        (df["seasonActiveTill"] == 2100)
        & (df["league"] == "NBA")
        & (df["teamId"] > 1000000000)
    ]

    seeded = 0
    team_metadata = load_team_metadata()

    for _, row in df.iterrows():
        nba_team_id = int(row["teamId"])

        # pulling the three fields the csv doesn't have, which we hand-wrote in a separate CSV file
        conference, division, state = team_metadata.get(nba_team_id, (None, None, None))

        # building the display fields from the csv (e.g. "Los Angeles" + "Lakers")
        city = str(row["teamCity"]).strip()
        nickname = str(row["teamName"]).strip()
        full_name = f"{city} {nickname}"
        abbreviation = str(row["teamAbbrev"]).strip()
        year_founded = int(row["seasonFounded"]) if pd.notna(row.get("seasonFounded")) else None

        # a new or relocated team would otherwise load with a blank conference/division/state, with no sign anything is wrong
        if nba_team_id not in team_metadata:
            print(f"  WARNING: no metadata for {full_name} ({nba_team_id}). Add it to reference/team_metadata.csv")

        # check if the team already exists so re-running the loader never duplicates rows
        existing = db.query(db_tables.Team).filter(
            db_tables.Team.nba_team_id == nba_team_id
        ).first()

        if existing:
            existing.name = full_name
            existing.abbreviation = abbreviation
            existing.nickname = nickname
            existing.city = city
            existing.state = state
            existing.conference = conference
            existing.division = division
            existing.year_founded = year_founded
            continue

        db.add(db_tables.Team(
            nba_team_id=nba_team_id,
            name=full_name,
            abbreviation=abbreviation,
            nickname=nickname,
            city=city,
            state=state,
            conference=conference,
            division=division,
            year_founded=year_founded,
        ))
        seeded += 1

    db.commit()
    print(f"Teams inserted: {seeded}")
    db.close()

# loads the team metadata from our hand-written CSV file, which contains conference, division, and state for each NBA team
# the reason we do this is because Kaggle doesn't provide this data
def load_team_metadata():
    path = os.path.join(os.path.dirname(__file__), "..", "reference", "team_metadata.csv")

    df = pd.read_csv(path)
    metadata = {}

    for _, row in df.iterrows():
        metadata[int(row["nba_team_id"])] = (
            str(row["conference"]).strip() if pd.notna(row.get("conference")) else None,
            str(row["division"]).strip() if pd.notna(row.get("division")) else None,
            str(row["state"]).strip() if pd.notna(row.get("state")) else None
        )

    return metadata


if __name__ == "__main__":
    load_teams()
