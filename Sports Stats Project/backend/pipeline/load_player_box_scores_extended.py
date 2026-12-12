# this file is meant to fill box scores with extra stats that are not included in the main box score CSV, such as advanced stats and double-double/triple-double flags
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, CHUNK_SIZE, pad_game_id, RELOAD_BUFFER_DAYS, to_float

# covers games since 1996 when NBA.com started tracking advanced stats
# runs as a second pass after load_player_box_scores.py to fill in advanced columns
def load_player_box_scores_extended(since=None):
    print("\n--- Loading Player Box Scores (Extended) ---")
    db = SessionLocal()

    print("  Building lookup caches...")
    game_map = {g.nba_game_id: g.id for g in db.query(db_tables.Game).all()}
    player_map = {p.nba_player_id: p.id for p in db.query(db_tables.Player).all()}

    total = 0
    for chunk in pd.read_csv(os.path.join(DATA_DIR, "PlayerStatisticsExtended.csv"), chunksize=CHUNK_SIZE, low_memory=False):
        rows_to_update = []
        # on an update, only keep games on or after `since` (see update_database.py); on a fresh load, since is None and every row is kept
        if since is not None:
            chunk["gameDateTimeEst"] = pd.to_datetime(chunk["gameDateTimeEst"], errors="coerce")
            chunk = chunk[chunk["gameDateTimeEst"].notna() & (chunk["gameDateTimeEst"] >= pd.Timestamp(since))]

        for _, row in chunk.iterrows():
            if pd.isna(row.get("personId")) or pd.isna(row.get("gameId")):
                continue

            nba_game_id = pad_game_id(row["gameId"])
            game_id = game_map.get(nba_game_id)
            player_id = player_map.get(int(row["personId"]))

            if not game_id or not player_id:
                continue

            rows_to_update.append({
                "player_id": player_id,
                "game_id": game_id,
                "true_shooting_pct": to_float(row.get("trueShootingPercentage")),
                "effective_fg_pct": to_float(row.get("effectiveFieldGoalPercentage")),
                "usage_rate": to_float(row.get("usagePercentage")),
                "offensive_rating": to_float(row.get("offensiveRating")),
                "defensive_rating": to_float(row.get("defensiveRating")),
                "net_rating": to_float(row.get("netRating")),
                "assist_pct": to_float(row.get("assistPercentage")),
                "rebound_pct": to_float(row.get("reboundPercentage")),
                "player_impact_estimate": to_float(row.get("playerImpactEstimate")),
                "double_double": bool(row["doubleDouble"]) if pd.notna(row.get("doubleDouble")) else None,
                "triple_double": bool(row["tripleDouble"]) if pd.notna(row.get("tripleDouble")) else None,
            })

        # NOTE: we are not using db.add, as we are not inserting new rows, rather we are updating certain rows (post 1996) with
        # new data that is not included in the main box score CSV. thus, we are using a raw SQL update statement to update the existing rows with the new data.
        # it always overwrites (no "only if empty" check), so stat corrections in a newer CSV are picked up
        if rows_to_update:
            result = db.execute(
                text("""
                    UPDATE player_box_scores SET
                        true_shooting_pct = :true_shooting_pct,
                        effective_fg_pct = :effective_fg_pct,
                        usage_rate = :usage_rate,
                        offensive_rating = :offensive_rating,
                        defensive_rating = :defensive_rating,
                        net_rating = :net_rating,
                        assist_pct = :assist_pct,
                        rebound_pct = :rebound_pct,
                        player_impact_estimate = :player_impact_estimate,
                        double_double = :double_double,
                        triple_double = :triple_double
                    WHERE player_id = :player_id AND game_id = :game_id
                """),
                rows_to_update
            )
            db.commit()
            total += result.rowcount
            if result.rowcount > 0:
                print(f"  {total} player box scores updated...")

    print(f"Player box scores extended total: {total}")
    db.close()


if __name__ == "__main__":
    load_player_box_scores_extended()
