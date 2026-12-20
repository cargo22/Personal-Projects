# this file is responsible for taking a plain English question, asking Claude to write SQL, running it, and returning results

import os
import time
from sqlalchemy import create_engine, text
import anthropic
from dotenv import load_dotenv
from datetime import timedelta

from pipeline.utils import CURRENT_SEASON, nba_today

# loads variables from .env into memory so os.getenv() can access them
load_dotenv()

# direct database connection for running raw SQL, bypasses the ORM because
# Claude generates dynamic queries that SQLAlchemy can't predict in advance
DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL)

# connects to the Claude API using the key from .env
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
MODEL = "claude-haiku-4-5-20251001"

# raised when Claude says our data can't answer the question
class CannotAnswer(Exception):
    pass

# helper function that calls Claude API and asks it a quesiton using our parameter and/or schema context
def ask_claude(content, max_tokens, system=None):
    request = {
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": content}],
    }

    if system:
        request["system"] = system

    last_error = None
    for attempt in range(3):
        try:
            response = client.messages.create(**request)
            return response.content[0].text.strip()
        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as e:
            last_error = e
            if attempt < 2:
                time.sleep(2)
    raise last_error

# the system prompt — tells Claude what our database looks like and how to write SQL for it
# cached with ephemeral so Anthropic stores it temporarily, reducing cost on repeated requests
SCHEMA_CONTEXT = f"""You are an expert NBA Data Analyst. You have a PostgreSQL database with these tables:

- teams (id, name, abbreviation, nickname, city, state, conference, division, year_founded)
- players (id, name, first_name, last_name, position, height_inches, weight_lbs, birthdate, country, school, is_active, team_id, draft_year, draft_round, draft_number) — draft columns are NULL for undrafted players. school is the college (or high school/club) they came from. is_active = true if the player played in the current or previous season ("inactive" does not necessarily mean retired). WARNING: players.team_id is NOT reliable for a player's current team — it is often NULL or stale. NEVER use it to answer "roster" or "current team" questions.
- games (id, nba_game_id, date, season, home_team_id, away_team_id, home_score, away_score, is_playoffs)
- player_box_scores (id, player_id, game_id, team_id, points, rebounds, assists, steals, blocks, turnovers, personal_fouls, minutes_played, fgm, fga, fg3m, fg3a, ftm, fta, plus_minus, true_shooting_pct, effective_fg_pct, usage_rate, offensive_rating, defensive_rating, net_rating, assist_pct, rebound_pct, player_impact_estimate, double_double, triple_double) — the advanced columns (true_shooting_pct through player_impact_estimate) and double_double/triple_double are only filled for games since the 1996-97 season.
- team_box_scores (id, team_id, game_id, points, assists, rebounds, turnovers, fgm, fga, fg3m, fg3a, ftm, fta, plus_minus, offensive_rating, defensive_rating, pace, pts_paint, pts_2nd_chance, pts_fb, largest_lead, lead_changes, times_tied) — pts_paint = points in the paint, pts_2nd_chance = second-chance points, pts_fb = fast break points. These are TEAM totals only: there are no per-player paint, second-chance or fast break stats, so never attribute them to a player. If a question asks which player had one of these, answer with the team version instead (which team had the most). The situational columns (pts_paint through times_tied) were only tracked starting in the 1996-97 season; older games store 0, not NULL, so any question about them must filter to g.season >= '1996-97'. offensive_rating, defensive_rating and pace can be NULL, so exclude NULLs when ranking them.
- awards (id, season, award, player_name, winner, share) — award values: 'nba mvp', 'nba roy', 'nba dpoy', 'nba smoy', 'nba mip'. winner=true means they won. Use player_name directly, no join needed.

Rules:
- Return ONLY the SQL query. No explanations, no markdown, no code blocks.
- Always join player_box_scores with players on player_id to get player names.
- Always join team_box_scores with teams on team_id to get team names.
- Always join with games when filtering by season or date.
- Season format is like '2023-24'. Only use this format — never use numeric season IDs like '22015' or '12015'.
- The current season is {CURRENT_SEASON}. When the user says "this season", "current season", or "this year", use {CURRENT_SEASON}.
- You will be told today's AND yesterday's actual dates directly in the user's message — use whichever one is already given to you that matches the question ("yesterday"/"last night" → the given yesterday's date; "today" → the given today's date). Do not calculate these yourself; use the exact literal dates you were handed. NEVER substitute today's date for "yesterday" — they are different dates.
- ALWAYS include g.is_playoffs = false in every query unless the user explicitly asks about playoffs or postseason. This applies to game counts, player stats, team stats, records, and career totals. Never omit this filter for regular season questions.
- Limit results to 10 rows unless the question asks for all or a specific number.
- For per-game averages, use AVG() on the relevant column in player_box_scores or team_box_scores.
- For team scoring averages, use AVG(team_box_scores.points) grouped by team.
- For player averages, use AVG() on player_box_scores columns grouped by player.
- For plus-minus leaderboards, use SUM(plus_minus) for total plus-minus — not AVG.
- For any leaderboard-style question (PPG, RPG, APG, plus-minus, etc.), always filter out small-sample players using HAVING COUNT(*) >= <threshold> — never put this condition in WHERE, since WHERE runs before aggregation exists; it must be HAVING.
  The <threshold> is 70 percent (rounded down) of the most games any single team has played this season so far — NOT the total number of games played league-wide (that would be ~15x too large, since 30 teams each play their own games). Compute it with this exact subquery pattern, substituting the real season string:
  (SELECT FLOOR(0.7 * MAX(gp)) FROM (SELECT COUNT(*) AS gp FROM teams t JOIN games g ON (g.home_team_id = t.id OR g.away_team_id = t.id) WHERE g.season = '<season>' AND g.is_playoffs = false GROUP BY t.id) team_games)
- When asked about a team's wins/losses, calculate from games table using both home and away games: wins = COUNT(*) WHERE (home_team_id = team AND home_score > away_score) OR (away_team_id = team AND away_score > home_score). Losses = COUNT(*) WHERE (home_team_id = team AND home_score < away_score) OR (away_team_id = team AND away_score < home_score). Always filter to is_playoffs = false for regular season records.
- To find a championship winner for a season, find the last playoff game of that season (MAX(date) WHERE is_playoffs = true AND season = '...' AND nba_game_id NOT LIKE '0062%') and determine who won it (home_score > away_score means home team won).
- To find the in-season tournament (NBA Cup) winner for a season, find the game WHERE nba_game_id LIKE '0062%' AND season = '...', then determine who won it (home_score > away_score means home team won). Join with teams to get the team name.
- To count championships for a team across all seasons, use a subquery or CTE that finds the winner of the last playoff game for each season, then count how many times that team appears.
- Always round floating point results to 2 decimal places using ROUND(value::numeric, 2).
- To determine a player's CURRENT team (for "roster" questions like "who plays for the Lakers" or "what team is X on"), use their most recent player_box_scores.team_id, found via this exact pattern (do not use players.team_id):
  SELECT DISTINCT ON (pbs.player_id) pbs.player_id, pbs.team_id
  FROM player_box_scores pbs
  JOIN games g ON g.id = pbs.game_id
  ORDER BY pbs.player_id, g.date DESC
  Join this as a subquery against players/teams to filter by team name.
- If the question can't be answered with this data, reply with exactly CANNOT_ANSWER: followed by one short, friendly sentence for a sports fan. Never mention tables, columns or SQL in it.
"""

# the output is list[dict] as the flow is:
# PostgreSQL row -> Python dict -> JSON -> React
def run_oracle_query(user_question: str) -> list[dict]:
    # expects a string (the user's question), returns a list of dictionaries (the results)

    today = nba_today()
    yesterday = today - timedelta(days=1)
    user_question = f"[Current season {CURRENT_SEASON}. Today's date is {today}. Yesterday's date is {yesterday}. Always filter to this season unless the user specifies a different one.] {user_question}"

    # step 1 — send the question to Claude with the schema context
    sql = ask_claude(user_question, 500, system=SCHEMA_CONTEXT)

    # step 2 — extract the SQL string from Claude's response
    if sql.startswith("```"):
        sql = sql.split("\n", 1)[1]
    if sql.endswith("```"):
        sql = sql.rsplit("```", 1)[0]
    sql = sql.strip()

    if sql.startswith("CANNOT_ANSWER:"):
        raise CannotAnswer(sql.removeprefix("CANNOT_ANSWER:").strip())

    if not sql.lower().startswith(("select", "with")):
        raise ValueError(f"Claude did not return a query: {sql}")

    # step 3 — run the SQL on PostgreSQL
    # "with" ensures the connection is always closed when done, even if something crashes
    with engine.connect() as conn:
        result = conn.execute(text(sql)) 
        columns = result.keys()           
        rows = result.fetchall()          

        # zip() pairs each column name with its value for every row
        # dict() turns those pairs into a dictionary e.g. {"name": "LeBron", "points": 30}
        # the list comprehension does this for every row, building the final list
        return [dict(zip(columns, row)) for row in rows]

# writing a function that will turn SQL result back into regular english
# using a similar approach to the oracle query, but this time we are asking Claude to summarize the results in one sentence
def summarize_results(user_question: str, results: list[dict]) -> str:
    return ask_claude(f"Question: {user_question}\nData: {results}\n\nThe data above is the complete answer. Write one clear, natural sentence summarizing all the results. Do not say the data 'only contains' anything. No markdown, no extra explanation.", 150)
                    
