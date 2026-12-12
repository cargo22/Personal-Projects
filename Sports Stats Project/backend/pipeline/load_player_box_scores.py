# this file is responsible for loading the player box scores CSV into our database
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, CHUNK_SIZE, pad_game_id, to_int

# function to load individual player box scores
def load_player_box_scores(since=None):
    print("\n--- Loading Player Box Scores ---")

    db = SessionLocal()

    print("  Building lookup caches...")

    # creating maps to link NBA IDs to our internal database IDs
    game_map = {g.nba_game_id: g.id for g in db.query(db_tables.Game).all()}
    player_map = {p.nba_player_id: p.id for p in db.query(db_tables.Player).all()}
    team_map = {t.nba_team_id: t.id for t in db.query(db_tables.Team).all()}

    total = 0

    # basic file covers full history since 1947 — extended stats are loaded separately
    # we read in chunks to avoid memory issues with large CSV
    for chunk in pd.read_csv(os.path.join(DATA_DIR, "PlayerStatistics.csv"), chunksize=CHUNK_SIZE, low_memory=False):

        rows_to_insert = []
        
        # on an update, only keep games on or after `since` (see update_database.py); on a fresh load, since is None and every row is kept
        if since is not None:
            chunk["gameDateTimeEst"] = pd.to_datetime(chunk["gameDateTimeEst"], errors="coerce")
            chunk = chunk[chunk["gameDateTimeEst"].notna() & (chunk["gameDateTimeEst"] >= pd.Timestamp(since))]

        for _, row in chunk.iterrows():
            # making sure that our data is valid
            if pd.isna(row.get("personId")) or pd.isna(row.get("gameId")):
                continue

            # making sure the player actually played that day
            if pd.isna(row.get("numMinutes")):
                continue

            raw_min = row["numMinutes"]

            # converting time played into number of minutes
            try:
                if ":" in str(raw_min):
                    parts = str(raw_min).split(":")
                    minutes_val = int(parts[0]) + int(parts[1]) / 60
                else:
                    minutes_val = float(raw_min)
            except (ValueError, IndexError):
                continue

            # if they played 0 minutes, don't add since it's likely a DNP
            if minutes_val == 0:
                continue

            nba_game_id = pad_game_id(row["gameId"])
            game_id = game_map.get(nba_game_id)
            player_id = player_map.get(int(row["personId"]))
            team_id = team_map.get(to_int(row.get("playerteamId")))

            if not game_id or not player_id:
                continue

            rows_to_insert.append({
                "player_id": player_id,
                "game_id": game_id,
                "team_id": team_id,
                "points": to_int(row.get("points")),
                "rebounds": to_int(row.get("reboundsTotal")),
                "assists": to_int(row.get("assists")),
                "steals": to_int(row.get("steals")),
                "blocks": to_int(row.get("blocks")),
                "turnovers": to_int(row.get("turnovers")),
                "personal_fouls": to_int(row.get("foulsPersonal")),
                "minutes_played": minutes_val,
                "fgm": to_int(row.get("fieldGoalsMade")),
                "fga": to_int(row.get("fieldGoalsAttempted")),
                "fg3m": to_int(row.get("threePointersMade")),
                "fg3a": to_int(row.get("threePointersAttempted")),
                "ftm": to_int(row.get("freeThrowsMade")),
                "fta": to_int(row.get("freeThrowsAttempted")),
                "plus_minus": to_int(row.get("plusMinusPoints")),
            })

        # an "upsert": new player-games are inserted, and ones we already have are overwritten with the
        # CSV's current numbers, so stat corrections the NBA makes after a game reach our database
        if rows_to_insert:
            result = db.execute(
                text("""
                    INSERT INTO player_box_scores
                    (player_id, game_id, team_id, points, rebounds, assists, steals, blocks,
                     turnovers, personal_fouls, minutes_played, fgm, fga, fg3m, fg3a, ftm, fta, plus_minus)
                    VALUES (:player_id, :game_id, :team_id, :points, :rebounds, :assists, :steals, :blocks,
                            :turnovers, :personal_fouls, :minutes_played, :fgm, :fga, :fg3m, :fg3a, :ftm, :fta, :plus_minus)
                    ON CONFLICT (player_id, game_id) DO UPDATE SET
                        team_id = EXCLUDED.team_id,
                        points = EXCLUDED.points,
                        rebounds = EXCLUDED.rebounds,
                        assists = EXCLUDED.assists,
                        steals = EXCLUDED.steals,
                        blocks = EXCLUDED.blocks,
                        turnovers = EXCLUDED.turnovers,
                        personal_fouls = EXCLUDED.personal_fouls,
                        minutes_played = EXCLUDED.minutes_played,
                        fgm = EXCLUDED.fgm,
                        fga = EXCLUDED.fga,
                        fg3m = EXCLUDED.fg3m,
                        fg3a = EXCLUDED.fg3a,
                        ftm = EXCLUDED.ftm,
                        fta = EXCLUDED.fta,
                        plus_minus = EXCLUDED.plus_minus
                """),
                rows_to_insert
            )

            db.commit()
            total += result.rowcount
            if result.rowcount > 0:
                print(f"  {total} player box scores inserted or updated...")

    print(f"Player box scores inserted or updated: {total}")
    db.close()


if __name__ == "__main__":
    load_player_box_scores()
