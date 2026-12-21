# Sports Oracle

I am creating a natural language NBA stats platform. Ask any question in plain English; the app uses Claude to generate SQL, queries a PostgreSQL database of real NBA data, and returns results alongside a one-sentence summary.

<img width="1903" height="870" alt="nba website" src="https://github.com/user-attachments/assets/ef097407-54c8-4e02-ae6e-f3acaa7c60bd" />


---

## Features

- **Natural language querying** — type a question like "Who averaged the most points in 2023-24?" and get a real answer
- **AI-powered SQL generation** — Claude (Haiku) reads the database schema and writes the query
- **Natural language summaries** — results are translated back into a plain English sentence
- **Three-mode themes** — Past (blue), Present (purple), Future (green). The past and present functionally work the same, it just keeps data separated. The future will form predicative answers using ML.
- **Animated placeholder** — rotating example questions with a typing animation

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, CSS custom properties |
| Backend | FastAPI, SQLAlchemy, Python |
| Database | PostgreSQL (Docker) |
| AI | Anthropic Claude (Haiku) |
| Data Pipeline | Kaggle CSV datasets, pandas |

---

## Data Sources

All data comes from two public datasets on [Kaggle](https://www.kaggle.com/), a platform for sharing datasets. Both are released under the **CC0-1.0 (public domain)** license.

### Why Kaggle?

My first choice was to pull data directly from the NBA's stats API or from Basketball Reference. Both enforce strict rate limits on automated requests, so I was constantly timed out, and a full historical load (every game since 1947) was impractical. The Kaggle dataset below is updated daily and covers that full history, which makes it a reliable foundation for the database.

### 1. NBA Dataset: Box Scores and Stats (1947 - Today)

[kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores](https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores) by **eoinamoore**

- **Used for:** `teams`, `players`, `games`, `player_box_scores`, `team_box_scores`
- **Files:** `TeamHistories.csv`, `Players.csv`, `Games.csv`, `PlayerStatistics.csv`, `PlayerStatisticsExtended.csv`, `TeamStatistics.csv`, `TeamStatisticsExtended.csv`
- **Updates:** daily. `pipeline/update_database.py` checks the dataset version through the Kaggle API and only reloads when a new version is published.

### 2. NBA Stats (1947-present)

[kaggle.com/datasets/sumitrodatta/nba-aba-baa-stats](https://www.kaggle.com/datasets/sumitrodatta/nba-aba-baa-stats) by **sumitrodatta**, sourced from [Basketball Reference](https://www.basketball-reference.com/)

- **Used for:** `awards` (MVP, ROY, DPOY, Sixth Man, Most Improved, Clutch Player, including voting shares)
- **Files:** `Player Award Shares.csv`
- **Updates:** downloaded and version-checked automatically, the same way as the first dataset. It's updated less often and currently ends at the **2024-25** season.

### Planned

- Scrape Basketball Reference's yearly awards pages to fill in seasons this dataset hasn't caught up to. Awards only change once a year, so this only takes a handful of requests and stays well within their rate limits.

---

## Project Structure

```
Sports Stats Project/
├── backend/
│   ├── api_server.py          # FastAPI routes
│   ├── ai_query.py            # Claude SQL generation + summarization
│   ├── db_tables.py           # SQLAlchemy table definitions
│   ├── db_connection.py       # PostgreSQL engine + session
│   ├── alembic/               # Database migrations (schema changes, versioned)
│   ├── data/                  # Kaggle CSV files (downloaded automatically, not committed)
│   ├── pipeline/
│   │   ├── update_database.py           # Entry point: checks Kaggle for new data, loads it if found
│   │   ├── fetch_kaggle_data.py         # Downloads a dataset and tracks its version
│   │   ├── load_all.py                  # Runs all loaders in order
│   │   ├── load_teams.py                # Loads TeamHistories.csv
│   │   ├── load_games.py                # Loads Games.csv
│   │   ├── load_players.py              # Loads Players.csv
│   │   ├── load_player_box_scores*.py   # Loads PlayerStatistics(Extended).csv
│   │   ├── load_team_box_scores*.py     # Loads TeamStatistics(Extended).csv
│   │   ├── match_bbref_ids.py           # Links Basketball Reference IDs to our player IDs
│   │   ├── load_awards.py               # Loads Player Award Shares.csv
│   │   └── utils.py                     # Shared helpers (get_season, normalize_name, ...)
│   ├── reference/             # Hand-maintained facts no data source provides (committed)
│   │   └── player_id_overrides.csv      # Manual BBRef → NBA ID matches for names that differ between sources
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── components/        # Toggle, SearchBar, ResultsTable
│   │   ├── hooks/             # useTheme, useTypingPlaceholder
│   │   ├── api/               # oracle.js (axios wrapper)
│   │   └── styles/            # Per-component CSS
│   ├── Dockerfile
│   └── index.html
├── docker-compose.yml         # Starts the whole stack: db, migrate, backend, pipeline, frontend
└── .env.example               # Template for your .env (copy it and add your keys)
```

---

## Getting Started

The whole app (database, API, data pipeline and frontend) runs in Docker, so setup is three steps.

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- An [Anthropic API key](https://console.anthropic.com/) (powers the natural-language questions)
- A free [Kaggle](https://www.kaggle.com/) account and API token (the pipeline downloads the NBA data from Kaggle)

### 1. Clone the repo

```bash
git clone https://github.com/cargo22/Personal-Projects.git
```

```bash
cd "Personal-Projects/Sports Stats Project"
```

### 2. Add your keys

```bash
cp .env.example .env
```

Open `.env` and fill in `ANTHROPIC_API_KEY` and `KAGGLE_API_TOKEN`. The comments in the file say where to get each one. The database settings already have working defaults.

### 3. Start everything

```bash
docker compose up -d
```

Docker starts the services in order: the database, then the migrations that create the tables, then the API, the data pipeline and the frontend.

**The first run takes a while.** The pipeline downloads several GB of NBA data and loads every game since 1947, which takes about 5–10 minutes depending on your internet speed. The app opens right away, but stats fill in as the load runs. To watch its progress:

```bash
docker logs -f sports_pipeline
```

It prints `Done.` when it's finished. Then open **http://localhost:5173**.

After the first run, each `docker compose up -d` checks Kaggle for new data and loads only the latest games. That takes a few seconds.

### Useful commands

Stop everything (your data is kept):

```bash
docker compose down
```

Check for new data without restarting:

```bash
docker compose run --rm pipeline
```

See what a service is doing (`backend`, `pipeline`, `frontend`, `migrate` or `db`):

```bash
docker compose logs -f backend
```

> **Warning:** `docker compose down -v` also deletes the database volume, so the next start reloads everything from scratch.

**Troubleshooting**

- **`sports_pipeline` exits with "KAGGLE_API_TOKEN is not set":** add your token to `.env` (step 2), then run `docker compose up -d` again.
- **"password authentication failed" after changing the `POSTGRES_` values in `.env`:** Postgres only reads those values when it first creates the database. To start over with the new values, run `docker compose down -v`, then `docker compose up -d`. This deletes the existing database, and it reloads from scratch.

### Already had this project set up before Alembic?

If your database was created before migrations were added (before December 2026), mark it as being at the baseline schema once, before your first `docker compose up`:

```bash
docker compose run --rm migrate alembic stamp 69b3ad438828
```

This tells Alembic that the tables already exist, so it applies only the newer changes and doesn't try to create them again. Fresh setups skip this step.

---

## Data Pipeline

On every `docker compose up`, the `pipeline` service runs `pipeline/update_database.py`, which:

1. Asks the Kaggle API for the current version of each dataset and compares it with the version saved in `backend/kaggle_version.json`.
2. Downloads only the datasets that changed.
3. Loads them into PostgreSQL. On an empty database it loads the full history. Otherwise it loads only recent games.
4. Saves the new version numbers, but only after the load succeeds, so a failed load is retried next time.

Award winners come from Basketball Reference, which uses its own player IDs. `match_bbref_ids.py` links them to the NBA player IDs used everywhere else by matching normalized names. It breaks ties using who actually played in the award season, and `reference/player_id_overrides.csv` covers players whose names differ between the two sources.

The schema is managed with [Alembic](https://alembic.sqlalchemy.org/). The `migrate` service runs `alembic upgrade head` before the API and pipeline start, so every machine ends up with the same tables.

---

## Example Questions

- Who scored the most points in a single game in 2023-24?
- What was LeBron James' average in the 2021-22 season?
- Which team had the best offensive rating in 2022-23?
- Who led the league in assists per game last season?
