# this file is responsible for loading the team box scores CSV into our database
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, CHUNK_SIZE, pad_game_id, to_int

# function to load a team's box score
def load_team_box_scores():
    print("\n--- Loading Team Box Scores ---")
    # creating a live connection to PostgreSQL
    db = SessionLocal()

    print("  Building lookup caches...")

    # connecting NBA game id to internal ID as well as the team
    game_map = {g.nba_game_id: g.id for g in db.query(db_tables.Game).all()}
    team_map = {t.nba_team_id: t.id for t in db.query(db_tables.Team).all()}

    total = 0
    # basic file covers full history — extended stats (ortg, drtg, pace) are loaded separately
    for chunk in pd.read_csv(os.path.join(DATA_DIR, "TeamStatistics.csv"), chunksize=CHUNK_SIZE, low_memory=False):
        rows_to_insert = []

        # for each row in the chunk
        for _, row in chunk.iterrows():
            # extract necessary id's
            nba_game_id = pad_game_id(row["gameId"])
            game_id = game_map.get(nba_game_id)
            team_id = team_map.get(to_int(row.get("teamId")))

            # if id's are not valid, continue
            if not game_id or not team_id:
                continue

            # inserting the game and necessary values associated with each game
            rows_to_insert.append({
                "team_id": team_id,
                "game_id": game_id,
                "points": to_int(row.get("teamScore")),
                "rebounds": to_int(row.get("reboundsTotal")),
                "assists": to_int(row.get("assists")),
                "turnovers": to_int(row.get("turnovers")),
                "fgm": to_int(row.get("fieldGoalsMade")),
                "fga": to_int(row.get("fieldGoalsAttempted")),
                "fg3m": to_int(row.get("threePointersMade")),
                "fg3a": to_int(row.get("threePointersAttempted")),
                "ftm": to_int(row.get("freeThrowsMade")),
                "fta": to_int(row.get("freeThrowsAttempted")),
                "plus_minus": to_int(row.get("plusMinusPoints")),
                "pts_paint": to_int(row.get("pointsInThePaint")),
                "pts_2nd_chance": to_int(row.get("pointsSecondChance")),
                "pts_fb": to_int(row.get("pointsFastBreak")),
                "largest_lead": to_int(row.get("biggestLead")),
                "lead_changes": to_int(row.get("leadChanges")),
                "times_tied": to_int(row.get("timesTied")),
            })

        # an "upsert": new team-games are inserted, and ones we already have are overwritten with the
        # CSV's current numbers, so stat corrections the NBA makes after a game reach our database
        if rows_to_insert:
            result = db.execute(
                text("""
                    INSERT INTO team_box_scores
                    (team_id, game_id, points, rebounds, assists, turnovers, fgm, fga, fg3m, fg3a,
                     ftm, fta, plus_minus, pts_paint, pts_2nd_chance, pts_fb, largest_lead, lead_changes, times_tied)
                    VALUES (:team_id, :game_id, :points, :rebounds, :assists, :turnovers, :fgm, :fga, :fg3m, :fg3a,
                            :ftm, :fta, :plus_minus, :pts_paint, :pts_2nd_chance, :pts_fb, :largest_lead, :lead_changes, :times_tied)
                    ON CONFLICT (team_id, game_id) DO UPDATE SET
                        points = EXCLUDED.points,
                        rebounds = EXCLUDED.rebounds,
                        assists = EXCLUDED.assists,
                        turnovers = EXCLUDED.turnovers,
                        fgm = EXCLUDED.fgm,
                        fga = EXCLUDED.fga,
                        fg3m = EXCLUDED.fg3m,
                        fg3a = EXCLUDED.fg3a,
                        ftm = EXCLUDED.ftm,
                        fta = EXCLUDED.fta,
                        plus_minus = EXCLUDED.plus_minus,
                        pts_paint = EXCLUDED.pts_paint,
                        pts_2nd_chance = EXCLUDED.pts_2nd_chance,
                        pts_fb = EXCLUDED.pts_fb,
                        largest_lead = EXCLUDED.largest_lead,
                        lead_changes = EXCLUDED.lead_changes,
                        times_tied = EXCLUDED.times_tied
                """),
                rows_to_insert
            )

            db.commit()
            total += result.rowcount
            if result.rowcount > 0:
                print(f"  {total} team box scores inserted or updated...")

    print(f"Team box scores inserted or updated: {total}")
    db.close()


if __name__ == "__main__":
    # call function when file is executed
    load_team_box_scores()
