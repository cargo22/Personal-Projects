# the purpose of this file is to load the games CSV into our database, and update scores for games already in the database

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, SKIP_GAME_TYPES, CUP_GAME_TYPES, get_season, pad_game_id

# loads new games from Games.csv, and fills in scores for games already in the database
def load_games():
    print("\n--- Loading Games ---")

    # creating a live connection to PostgreSQL
    db = SessionLocal()

    # WILL CREATE A FIX FOR THIS ONCE DONE CLEANING CODEBOASE
    # NOTE: the NBA uses a structured ID game format, such that every game's ID has specific prefixes: (002 - regular season, 004 - playoffs, -006 - in-season tournament)
    # thus, 0062 will guarantee us a cup knockout game, regardless of the season
    fixed = db.execute(text("UPDATE games SET is_playoffs = true WHERE nba_game_id LIKE '0062%' AND is_playoffs = false"))
    if fixed.rowcount > 0:
        print(f"  Fixed {fixed.rowcount} in-season tournament game(s)")
    db.commit()

    # making maps that hold teams and games already in the database, so we can check if a game is new or already exists
    team_map = {t.nba_team_id: t.id for t in db.query(db_tables.Team).all()}
    existing_games = {g.nba_game_id: g for g in db.query(db_tables.Game).all()}

    df = pd.read_csv(os.path.join(DATA_DIR, "Games.csv"), low_memory=False)

    # skip preseason and All-Star games: they don't count toward any stats
    df = df[~df["gameType"].isin(SKIP_GAME_TYPES)]

    seeded = 0

    for _, row in df.iterrows():
        # the CSV stores ids as numbers, which drops the leading zeros ("0022400001" -> 22400001)
        nba_game_id = pad_game_id(row["gameId"])

        existing = existing_games.get(nba_game_id)

        # if in our database, update missing scores and correct is_playoffs if wrong
        if existing:
            if existing.home_score is None and pd.notna(row.get("homeScore")):
                existing.home_score = int(row["homeScore"])
            if existing.away_score is None and pd.notna(row.get("awayScore")):
                existing.away_score = int(row["awayScore"])

            # defining in-season tournament finals
            is_cup_final = row["gameType"] in CUP_GAME_TYPES and nba_game_id.startswith("0062")

            # making sure in-season tournament finals, play-in games, and playoff games are not counted towards regular season
            correct = row["gameType"] in ("Playoffs", "Play-in Tournament") or is_cup_final
            if existing.is_playoffs != correct:
                existing.is_playoffs = correct
            continue

        # skip cup finals that aren't already in the DB — they don't count as regular season
        if row["gameType"] in CUP_GAME_TYPES:
            continue

        home_team_id = team_map.get(int(row["hometeamId"])) if pd.notna(row.get("hometeamId")) else None
        away_team_id = team_map.get(int(row["awayteamId"])) if pd.notna(row.get("awayteamId")) else None

        # skip games where either team isn't one of our 30 NBA teams
        # (exhibition games against international clubs, or franchises that no longer exist)
        if not home_team_id or not away_team_id:
            continue

        game_date = pd.to_datetime(row["gameDate"]).date()

        db.add(db_tables.Game(
            nba_game_id=nba_game_id,
            date=game_date,
            season=get_season(game_date),
            home_team_id=home_team_id,
            away_team_id=away_team_id,
            home_score=int(row["homeScore"]) if pd.notna(row.get("homeScore")) else None,
            away_score=int(row["awayScore"]) if pd.notna(row.get("awayScore")) else None,
            is_playoffs=row["gameType"] in ("Playoffs", "Play-in Tournament"),
        ))
        seeded += 1

        # commit in batches of 1,000: a crash partway through a fresh load keeps what's already saved,
        # and the progress line shows the load is still moving
        if seeded % 1000 == 0:
            db.commit()
            print(f"  {seeded} games inserted...")

    db.commit()
    print(f"Games inserted: {seeded}")
    db.close()


if __name__ == "__main__":
    load_games()
