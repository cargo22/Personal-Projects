# the goal of this file is to match Basketball Reference player ids (from the awards data) to a single player id in our database
# this is necessary because the awards data comes from a different source than the rest of our data, and uses a different player id system
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text
from db_connection import SessionLocal
import db_tables
from pipeline.utils import DATA_DIR, normalize_name, nba_awards_only


# helper to build a lookup of our players by cleaned name, so we can match them to the Basketball Reference players
def build_name_index(db):
    players = db.query(db_tables.Player).all()

    index = {}

    # cleaning names to be uniform (lowercase, no punctuation, no accents) so we can match them to the Basketball Reference names
    for player in players:
        clean = normalize_name(player.name)
        if clean not in index:
            index[clean] = []
        index[clean].append(player.id)

    return index

# helper to get the Basketball Reference player ids and cleaned names from the awards CSV
def get_bbref_players(df):
    # dict is {bbref id: cleaned name}
    players = df[["player_id", "player"]].dropna()
    players = players.drop_duplicates(subset=["player_id", "player"])

    index = {}

    for _, row in players.iterrows():
        clean = normalize_name(row["player"])
        index[row["player_id"]] = clean

    return index


# returns {bbref id: set of seasons they received award votes in}, ie: {"doncilu01": {"2018-19", ...}}
# the CSV stores the year the season ended (2025), so we convert it to our format (2024-25)
def get_bbref_seasons(df):
    seasons = {}

    for _, row in df.dropna(subset=["player_id", "season"]).iterrows():
        end_year = int(row["season"])
        season = f"{end_year - 1}-{str(end_year)[2:]}"

        if row["player_id"] not in seasons:
            seasons[row["player_id"]] = set()
        seasons[row["player_id"]].add(season)

    return seasons


# returns the candidates who actually played (have box scores) in at least one of the given seasons
# this handles both kinds of ties:
#   - "ghost" profiles from non-NBA games have no box scores at all, so they get filtered out
#   - real namesakes (ie: Mike Dunleavy Sr. and Jr.) played in different eras, so only one fits the award season
def break_tie(db, candidates, seasons):
    still_possible = []

    for player_id in candidates:
        games_that_season = db.execute(text("""
            SELECT COUNT(*)
            FROM player_box_scores pbs
            JOIN games g ON g.id = pbs.game_id
            WHERE pbs.player_id = :player_id
                AND g.season = ANY(:seasons)
        """), {"player_id": player_id, "seasons": list(seasons)}).scalar()

        if games_that_season > 0:
            still_possible.append(player_id)

    return still_possible


# returns {bbref id: nba id}, read from our hand-written overrides file
def load_overrides():
    path = os.path.join(os.path.dirname(__file__), "..", "reference", "player_id_overrides.csv")

    df = pd.read_csv(path)
    overrides = {}

    for _, row in df.iterrows():
        overrides[row["bbref_id"]] = int(row["nba_player_id"])

    return overrides

# uses the functions above to match every bbref id to one of our players,
 # and prints a report 
def match_bbref_ids():
    df = pd.read_csv(os.path.join(DATA_DIR, "Player Award Shares.csv"))
    df = nba_awards_only(df)
    db = SessionLocal()

    name_index = build_name_index(db)
    bbref = get_bbref_players(df)
    bbref_seasons = get_bbref_seasons(df)
    overrides = load_overrides()

    nba_to_ours = {p.nba_player_id: p.id for p in db.query(db_tables.Player).all()}

    matched = {}     # {bbref id: our player id}
    tied = {}        # {bbref id: [several of our ids]}
    not_found = []   # [bbref ids with no match]

    for bbref_id, clean_name in bbref.items():
        # case 1: you wrote a manual fix → trust it over everything else
        if bbref_id in overrides:
            our_id = nba_to_ours.get(overrides[bbref_id])
            if our_id is None:
                # the override points at an NBA id we don't have, most likely a typo in the overrides file
                print(f"  WARNING: override for {bbref_id} uses NBA id {overrides[bbref_id]}, which isn't in our players table")
                not_found.append(bbref_id)
            else:
                matched[bbref_id] = our_id
            continue

        # look up which of our players have this cleaned name
        candidates = name_index.get(clean_name, [])

        # several players share the name → keep only the ones who played in the award seasons
        if len(candidates) > 1:
            candidates = break_tie(db, candidates, bbref_seasons.get(bbref_id, set()))

        if len(candidates) == 1:      # case 2: exactly one → match!
            matched[bbref_id] = candidates[0]
        elif len(candidates) > 1:     # case 3: still several, even after the tie-break
            tied[bbref_id] = candidates
        else:                         # case 4: none → not found
            not_found.append(bbref_id)

    # the report
    print(f"Matched:   {len(matched)}")
    print(f"Tied:      {len(tied)}")
    print(f"Not found: {len(not_found)}")

    if tied:
        print("\nTied (need an override):")
        for bbref_id, ids in tied.items():
            print(f"  {bbref_id:12} {bbref[bbref_id]:25} our ids: {ids}")

    if not_found:
        print("\nNot found (need an override, or aren't in our NBA data):")
        for bbref_id in not_found:
            print(f"  {bbref_id:12} {bbref[bbref_id]}")

    # assign correct bbref ids to our players table, making sure we first clear all ids to overwrite any old values
    db.query(db_tables.Player).update({db_tables.Player.bbref_player_id: None})
    for bbref_id, our_id in matched.items():
        player = db.get(db_tables.Player, our_id)
        player.bbref_player_id = bbref_id

    db.commit()
    print(f"\nSaved {len(matched)} bbref ids to the players table")
    
    db.close()


if __name__ == "__main__":
    match_bbref_ids()