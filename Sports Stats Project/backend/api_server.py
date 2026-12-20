# this file is responsible for  establishing and defining FastAPI behavior

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from db_connection import engine
from ai_query import run_oracle_query, summarize_results, CannotAnswer
import logging

# calling the variable that denotes the current season (prevents magic numbers)
from pipeline.utils import CURRENT_SEASON

#  writes errors to the server log
logger = logging.getLogger(__name__)

# the FastAPI app — everything attaches to this object
app = FastAPI(title="Sports Oracle API")


# allows the React frontend (localhost:5173) to make requests to this backend
# without this, the browser would block all requests due to CORS security rules
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# defines what a valid /ask request must look like — Pydantic rejects anything that doesn't match
class AskRequest(BaseModel):
    question: str

# health check — confirms the server is running
@app.get("/")
def read_root():
    return {"message": "The engine is live!"}

# main endpoint — receives a question, runs the oracle, returns results
@app.post("/ask")
def ask(request: AskRequest):
    try:
        results = run_oracle_query(request.question)
        summarized_result = summarize_results(request.question, results)
        return {"question": request.question, "summary": summarized_result, "results": results}
    except CannotAnswer as e:
        return {"question": request.question, "summary": str(e), "results": []}
    except Exception:
        logger.exception("/ask failed")
        raise HTTPException(status_code=500, detail="Sorry, I couldn't answer that question.")

# returns current season leaders for regular season and playoffs
@app.get("/api/leaders")
def get_leaders():
    try:
        with engine.connect() as conn:
            # function that returns top 10 players, sorting by specified stat column and displaying ppg, rpg, and apg
            def fetch_players(is_playoffs, min_games, sort_column):
                # creating a dictionary to sort by actual averages, not rounded ones
                sort_by = {
                    "ppg": "AVG(pbs.points)",
                    "rpg": "AVG(pbs.rebounds)",
                    "apg": "AVG(pbs.assists)",
                }[sort_column]
                rows = conn.execute(text(f"""
                    SELECT
                        p.name,
                        ROUND(AVG(pbs.points)::numeric, 1)   AS ppg,
                        ROUND(AVG(pbs.rebounds)::numeric, 1) AS rpg,
                        ROUND(AVG(pbs.assists)::numeric, 1)  AS apg,
                        COUNT(*) AS gp
                    FROM player_box_scores pbs
                    JOIN players p ON p.id = pbs.player_id
                    JOIN games g   ON g.id = pbs.game_id
                    WHERE g.season = :season AND g.is_playoffs = :playoffs
                      AND g.nba_game_id NOT LIKE '0062%'
                    GROUP BY p.id
                    HAVING COUNT(*) >= :min_games
                    ORDER BY {sort_by} DESC
                    LIMIT 10
                """), {"season": CURRENT_SEASON, "playoffs": is_playoffs, "min_games": min_games}).fetchall()
                return [{"name": r[0], "ppg": float(r[1]), "rpg": float(r[2]),
                         "apg": float(r[3]), "gp": r[4]} for r in rows]

            # we will also be displaying team 
            def fetch_team_record(is_playoffs):
                rows = conn.execute(text("""
                    SELECT
                        t.name,
                        COUNT(CASE WHEN (g.home_team_id = t.id AND g.home_score > g.away_score)
                                     OR (g.away_team_id = t.id AND g.away_score > g.home_score)
                                   THEN 1 END) AS wins,
                        COUNT(CASE WHEN (g.home_team_id = t.id AND g.home_score < g.away_score)
                                     OR (g.away_team_id = t.id AND g.away_score < g.home_score)
                                   THEN 1 END) AS losses,
                        ROUND(
                            COUNT(CASE WHEN (g.home_team_id = t.id AND g.home_score > g.away_score)
                                         OR (g.away_team_id = t.id AND g.away_score > g.home_score)
                                       THEN 1 END)::numeric / NULLIF(COUNT(*), 0), 3
                        ) AS win_pct
                    FROM teams t
                    JOIN games g ON (g.home_team_id = t.id OR g.away_team_id = t.id)
                    WHERE g.season = :season AND g.is_playoffs = :playoffs
                      AND g.home_score IS NOT NULL
                      AND g.nba_game_id NOT LIKE '0062%'
                    GROUP BY t.name
                    ORDER BY wins DESC
                    LIMIT 10
                """), {"season": CURRENT_SEASON, "playoffs": is_playoffs}).fetchall()
                return [{"name": r[0], "wins": r[1], "losses": r[2],
                         "win_pct": float(r[3]) if r[3] else 0.0} for r in rows]

            # fetching more team stats
            def fetch_team_stats(is_playoffs, min_games, sort_column, direction):
                sort_by = {
                    "ppg": "AVG(tbs.points)",
                    "ortg": "AVG(tbs.offensive_rating)",
                    "drtg": "AVG(tbs.defensive_rating)",
                    "pace": "AVG(tbs.pace)",
                }[sort_column]

                # ensuring direction can either be ascending or descending
                possible_directions = ["ASC", "DESC"]
                if direction not in possible_directions:
                    raise ValueError("Cannot sort data this way.")

                rows = conn.execute(text(f"""
                    SELECT
                        t.name,
                        ROUND(AVG(tbs.points)::numeric, 1)            AS ppg,
                        ROUND(AVG(tbs.offensive_rating)::numeric, 1)  AS ortg,
                        ROUND(AVG(tbs.defensive_rating)::numeric, 1)  AS drtg,
                        ROUND(AVG(tbs.pace)::numeric, 1)              AS pace,
                        COUNT(*) AS gp
                    FROM team_box_scores tbs
                    JOIN teams t ON t.id = tbs.team_id
                    JOIN games g  ON g.id = tbs.game_id
                    WHERE g.season = :season AND g.is_playoffs = :playoffs
                      AND tbs.offensive_rating IS NOT NULL
                      AND g.nba_game_id NOT LIKE '0062%'
                    GROUP BY t.name
                    HAVING COUNT(*) >= :min_games
                    ORDER BY {sort_by} {direction}
                    LIMIT 10
                """), {"season": CURRENT_SEASON, "playoffs": is_playoffs, "min_games": min_games}).fetchall()
                return [{"name": r[0], "ppg": float(r[1]), "ortg": float(r[2]),
                         "drtg": float(r[3]), "pace": float(r[4]), "gp": r[5]} for r in rows]

            # finding the most games any team has played this season, so the player
            # leaderboard's min-games filter can adapt early in the season 
            max_games_played = conn.execute(text("""
                SELECT MAX(gp) FROM (
                    SELECT COUNT(*) AS gp
                    FROM teams t
                    JOIN games g ON (g.home_team_id = t.id OR g.away_team_id = t.id)
                    WHERE g.season = :season AND g.is_playoffs = false
                    GROUP BY t.id
                ) sub
            """), {"season": CURRENT_SEASON}).scalar()

            # accounting for start of season where no games have been played yet
            min_games = int((max_games_played or 0) * 0.7)

            # defining what we return depending on whether we display regular season or playoff stats
            return {
                "regular": {
                    "players_by_points": fetch_players(False, min_games, "ppg"),
                    "players_by_rebounds": fetch_players(False, min_games, "rpg"),
                    "players_by_assists": fetch_players(False, min_games, "apg"),
                    "teams_record": fetch_team_record(False),
                    "teams_by_points":  fetch_team_stats(False, min_games, "ppg", "DESC"),
                    "teams_by_ortg":    fetch_team_stats(False, min_games, "ortg", "DESC"),
                    "teams_by_drtg":    fetch_team_stats(False, min_games, "drtg", "ASC"),
                    "teams_by_pace":    fetch_team_stats(False, min_games, "pace", "DESC")
                },
                "playoffs": {
                    "players_by_points": fetch_players(True, 5, "ppg"),
                    "players_by_rebounds": fetch_players(True, 5, "rpg"),
                    "players_by_assists": fetch_players(True, 5, "apg"),
                    "teams_record": fetch_team_record(True),
                    "teams_by_points":  fetch_team_stats(True, 5, "ppg", "DESC"),
                    "teams_by_ortg":    fetch_team_stats(True, 5, "ortg", "DESC"),
                    "teams_by_drtg":    fetch_team_stats(True, 5, "drtg", "ASC"),
                    "teams_by_pace":    fetch_team_stats(True, 5, "pace", "DESC")      
                }
            }
    except Exception:
        logger.exception("/api/leaders failed")
        raise HTTPException(status_code=500, detail="Sorry, the stats couldn't be loaded.")
