# this file marks which players are active, using our own box scores instead of the CSV's toYear column
# (Kaggle leaves toYear blank for current players, so it can't be trusted for this).
# must run after the player box scores are loaded.
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text
from db_connection import SessionLocal


# NOTE: in my terms, active = played in the current or previous season.
# looking back two seasons keeps a player active through one season lost to injury,
# and keeps everyone active at the start of a season, before they've played a game.
# "inactive" means "hasn't played recently", not necessarily retired.
def update_active_players():
    print("\n--- Updating Active Players ---")
    db = SessionLocal()

    db.execute(text("""
        UPDATE players SET is_active = (id IN (
            SELECT DISTINCT b.player_id
            FROM player_box_scores b
            JOIN games g ON g.id = b.game_id
            WHERE g.season IN (
                -- the two most recent seasons that have box scores
                SELECT DISTINCT g2.season
                FROM games g2
                JOIN player_box_scores b2 ON b2.game_id = g2.id
                ORDER BY g2.season DESC
                LIMIT 2
            )
        ))
    """))
    db.commit()

    active = db.execute(text("SELECT COUNT(*) FROM players WHERE is_active")).scalar()
    print(f"Active players: {active}")
    db.close()


if __name__ == "__main__":
    update_active_players()
