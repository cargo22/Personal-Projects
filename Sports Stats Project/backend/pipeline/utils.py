# this file is responsible for utility functions used in the pipeline, such as data cleaning and normalization
import os
import unicodedata
from zoneinfo import ZoneInfo
from datetime import datetime
import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

# defining a chunk size to reduce memory usage for large files
CHUNK_SIZE = 10000

# skipping games we don't necessarily care about
SKIP_GAME_TYPES = {"Preseason", "All-Star Game"}

# in-season tournament championship games — don't count toward regular season
# NOTE: group stage games are duplicated as "Regular Season" in the CSV so they load correctly
CUP_GAME_TYPES = {"NBA Cup", "Emirates NBA Cup", "NBA Emirates Cup"}

# on an update, box scores are reloaded starting this many days before our newest game,
# so new games load and any stat corrections the NBA made in the last two weeks are picked up
RELOAD_BUFFER_DAYS = 14

# helper function to get season depending on date
def get_season(game_date):
    year = game_date.year if game_date.month >= 10 else game_date.year - 1
    return f"{year}-{str(year + 1)[2:]}"

# getting today's date in the Eastern Time Zone, since the CSV stores game times in EST 
def nba_today():
    return datetime.now(ZoneInfo("America/New_York")).date()

# defining a variable that notes the current season using today's date and our helper function
CURRENT_SEASON = get_season(nba_today())

# helper function to get the season from the year the season ended
def season_from_end_year(end_year):
    return f"{end_year - 1}-{str(end_year)[2:]}"

# making sure game id's are forced to be 10 characters long
def pad_game_id(game_id):
    return str(int(game_id)).zfill(10)

# keeping only NBA awards from the awards data. Sports Oracle is an NBA app, so ABA and BAA awards
# (the rival league and the NBA's predecessor) are skipped. most of those players aren't in our NBA data anyway
def nba_awards_only(df):
    return df[df["award"].str.startswith("nba ")]

# generational suffixes that some data sources include in a player's name and others leave out
NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

# making a name normalization function to make sure names are consistent across different data sources
def normalize_name(name):
    # checking for empty or null values
    if not name:
        return None

    # accounting for accents in names and removing them, as well as removing punctuation and whitespace
    # ie: Nikola Jokić -> nikola jokic
    name = unicodedata.normalize("NFKD", name)
    name = "".join(ch for ch in name if not unicodedata.combining(ch))

    # the Turkish dotless ı is its own letter, not an i with an accent, so NFKD leaves it alone
    # ie: Ömer Aşık -> omer asik
    name = name.replace("ı", "i")

    # removing punctuation, converting to lowercase, and splitting into words (which also collapses extra whitespace)
    words = name.replace(".", "").replace("'", "").replace("’", "").lower().split()

    # dropping a generational suffix at the end, since sources don't agree on including it
    # ie: Jimmy Butler III -> jimmy butler, Roger Mason Jr. -> roger mason
    if len(words) > 2 and words[-1] in NAME_SUFFIXES:
        words = words[:-1]

    return " ".join(words)


# CSV cells can be empty (NaN). these convert a cell when it has a value,
# and return None (stored as NULL in the database) when it doesn't
def to_int(value):
    if pd.notna(value):
        return int(value)
    return None


def to_float(value):
    if pd.notna(value):
        return float(value)
    return None