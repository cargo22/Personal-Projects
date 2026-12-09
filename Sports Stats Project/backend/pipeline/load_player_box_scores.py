# this file is responsible for loading the player box scores CSV into our database
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, CHUNK_SIZE, pad_game_id, RECENT_DATA_CUTOFF

# function to load individual player box scores
def load_player_box_scores(recent_only=False):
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
        
        # WILL CHANGE SOON: idea is to shorten the load times by creating a cutoff for recent data, so we don't have to load the entire CSV every time we run the pipeline
        if recent_only:
            chunk["gameDateTimeEst"] = pd.to_datetime(chunk["gameDateTimeEst"], errors="coerce")    
            chunk = chunk[chunk["gameDateTimeEst"].notna() & (chunk["gameDateTimeEst"] >= RECENT_DATA_CUTOFF)]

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
            team_id = team_map.get(int(row["playerteamId"])) if pd.notna(row.get("playerteamId")) else None

            if not game_id or not player_id:
                continue

            rows_to_insert.append({
                "player_id": player_id,
                "game_id": game_id,
                "team_id": team_id,
                "points": int(row["points"]) if pd.notna(row.get("points")) else None,
                "rebounds": int(row["reboundsTotal"]) if pd.notna(row.get("reboundsTotal")) else None,
                "assists": int(row["assists"]) if pd.notna(row.get("assists")) else None,
                "steals": int(row["steals"]) if pd.notna(row.get("steals")) else None,
                "blocks": int(row["blocks"]) if pd.notna(row.get("blocks")) else None,
                "turnovers": int(row["turnovers"]) if pd.notna(row.get("turnovers")) else None,
                "personal_fouls": int(row["foulsPersonal"]) if pd.notna(row.get("foulsPersonal")) else None,
                "minutes_played": minutes_val,
                "fgm": int(row["fieldGoalsMade"]) if pd.notna(row.get("fieldGoalsMade")) else None,
                "fga": int(row["fieldGoalsAttempted"]) if pd.notna(row.get("fieldGoalsAttempted")) else None,
                "fg3m": int(row["threePointersMade"]) if pd.notna(row.get("threePointersMade")) else None,
                "fg3a": int(row["threePointersAttempted"]) if pd.notna(row.get("threePointersAttempted")) else None,
                "ftm": int(row["freeThrowsMade"]) if pd.notna(row.get("freeThrowsMade")) else None,
                "fta": int(row["freeThrowsAttempted"]) if pd.notna(row.get("freeThrowsAttempted")) else None,
                "plus_minus": int(row["plusMinusPoints"]) if pd.notna(row.get("plusMinusPoints")) else None,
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
