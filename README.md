# JVStable

[English](#english) · [日本語](#日本語)

---

## English

[日本語](#日本語)

### Introduction

JVStable is the data foundation for Japanese Thoroughbred racing analysis. It reads the official JRA-VAN Data Lab. feed (JV-Data, delivered by the JV-Link COM API), fills the few fields that feed does not carry, and stores both in PostgreSQL as a race card a model can train on.

JRA racing data runs on two clocks. The archive holds cards, results, masters, pedigree, odds, payouts, and JRA-VAN's own mining predictions from 1986 onward. Race day adds a live wire of odds, pools, body weights, scratches, jockey changes, and results. A prediction system needs both clocks in one database, with pre-race inputs separated from post-race labels, and with the past of every horse and rider already reachable from the card. JVStable is that database. Downstream jobs read SQL, materialized views, or a small HTTP API.

The schema is built around the query that dominates the workload: today's card, the previous starts of everyone on it, and the pedigree behind the horse. Those paths are indexed. Where a join would sit on the hot path, the column is stored on the row that needs it. Finish times are seconds, margins are lengths, and odds are a time series with movement features computed before post time. Stable comments and training notes are scored for a gradient-boosted model and embedded for similarity search.

The people who run JVStable are developers and operators building analysis or prediction on top of this store. The interface is the `jvstable` CLI, Windows Task Scheduler, and an admin UI. PostgreSQL, the scraper, and the comment pipeline run in Docker. JV-Link itself stays on Windows: the COM server is 32-bit and Windows-only, and the C# bridge that drives it ships in this repository.

Design and operations documents under [`docs/`](docs/) are written in Japanese. This section is the English map of the product. The [Japanese half](#日本語) below is the same README.

### Contents

- [Introduction](#introduction)
- [Technical strengths](#technical-strengths)
- [What the database holds](#what-the-database-holds)
- [Machine-learning surface](#machine-learning-surface)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Commands](#commands)
- [Admin UI](#admin-ui)
- [Realtime API](#realtime-api)
- [Scraping](#scraping)
- [Comment pipeline](#comment-pipeline)
- [Docker](#docker)
- [Scheduled operation](#scheduled-operation)
- [Migrations](#migrations)
- [Repository layout](#repository-layout)
- [Documentation](#documentation)
- [License](#license)

### Technical strengths

#### History and race day share one database

`load-data` pulls the accumulated feed. With `--setup` it uses JV-Link option 4: a silent setup stream, full race history from 1986, and a full master download, with no GUI dialog. Day-to-day runs use option 1 over a date window (the default window is three days before today through three days after). A first full load of more than ten years should be split into ten-year chunks. See [docs/operations/scenarios.md](docs/operations/scenarios.md).

`realtime` polls the race-day wire every five minutes. It starts from the day's card, skips a non-meeting day immediately, and stops at 16:45 JST, when every result is in, or 60 minutes after the last post. Each race is visited three times: about 55–65 minutes before post, about 25–35 minutes before post (body weight, the full win-odds series, and the anomaly features), and about 35–45 minutes after post for the result. `--once` takes a single pass. `--race-id` fetches one race.

Provisional records do not clobber a result that has already been confirmed. Odds and mining rows keep the higher `data_kbn`. Race and entry rows merge `data_division` upward, so a late provisional replay leaves finishing position and time in place. A scratch sets `exception_cd` and `is_cancelled` and leaves the row in the table, because the history and the odds denominator still need it. The change is also written to `race_events`. Past dates are left alone: the live wire applies to today's meeting.

Entry state along the way is kept in `race_entry_snapshots`. A downstream service on the same Windows machine can pull one race or one meeting over HTTP. See [Realtime API](#realtime-api).

#### The race card is the schema

`race_entries` is the table a card query starts from. The row carries `race_date`, jockey and trainer names, and course, track, distance, and going. A horse's previous starts are an index range on `(horse_cd, race_date DESC)`. The same pattern exists for `jockey_cd`, `trainer_cd`, and `owner_cd`, plus a wider index for previous starts at the same course, track, and distance. The primary key is `(id, race_date)` because the table is partitioned on `race_date`.

A horse or a person is one JV-Data code for life. The master row stores the current name, so a rename stays one identity in every statistic. There is no name-history table. The entry row still carries the name fields the card query needs, which keeps that query off the master tables.

#### Three generations of pedigree sit on the horse

The horse master (record UM) writes sire and dam, the four grandparents, and all eight great-grandparents onto `horses`, each as a code and a name. A card plus a three-generation pedigree is `race_entries` joined to `horses` (`v_race_entries_with_pedigree` is that join). Sire and dam are stored without a foreign key, so the first load of horses that reference each other can commit.

The breeding-horse file (HN) loads `breeding_horses`. `refresh-pedigree` rebuilds `pedigree_closure` for three to five generations (default four) when a query wants every ancestor, not only the fourteen named on the horse.

#### A missing master does not stop the load

Foreign keys from `race_entries` to horses, jockeys, trainers, and owners, and from horses to trainers, breeders, and owners, are enforced. A card often arrives before the master it points at. Insert and update triggers create the missing row with `is_stub = TRUE`, and the batch commits. When the master file arrives, the upsert overwrites the stub and clears the flag. `check-stubs` lists stubs that are still true after seven days.

#### A 32-bit C# bridge owns JV-Link

JV-Link is a 32-bit COM server. Calling it from 64-bit Python through pywin32 or comtypes deadlocks the STA, mishandles BSTR marshalling, and blocks the message loop JV-Link uses internally, so a long read hangs. JVStable keeps the COM object inside `jvlink-bridge`, a 32-bit C# WinForms process (.NET, `win-x86`). The process hosts the ActiveX control on a real `Application.Run` message loop and schedules each `JVRead` with `BeginInvoke`, so JV-Link's own messaging keeps running.

Accumulated downloads use multi-dump mode. The bridge calls `JVInit` once and then, for each request, runs `JVOpen`, waits for the download, loops `JVRead`, Base64-encodes the Shift-JIS bytes, writes a JSONL file, and calls `JVClose`. Python's `DumpFileIterator` reads that file with the same `(return code, record, filename)` shape as a live read. Race-day access uses a JSON Lines session on the same bridge (`JVRTOpen` / `JVRead`). Bulk reads stay inside the C# process. A record-at-a-time conversation is reserved for the live session, because that conversation stalls JV-Link's message loop when it is used for a full archive.

One JV-Link instance runs at a time.

#### The parser follows the published byte layout

Field offsets, widths, and types come from `references/JVData_Struct.cs`. The C# struct is 1-based, so the Python offset is `bSt - 1`. Strings are decoded as Shift-JIS (cp932). Every record goes through `parse_record()`. A record that fails to parse produces no row. The load logs it and continues. The format CSV and the interface PDF under `references/` are the spec the parser is checked against.

#### The load can be stopped and run again

Six phases run in dependency order.

| Order | Phase    | Stream          | Records                    | Destination                                                 |
| ----- | -------- | --------------- | -------------------------- | ----------------------------------------------------------- |
| 1     | masters  | DIFF → DIFN     | UM, KS, CH, BN, BR, RC     | horses, jockeys, trainers, owners, breeders, course_records |
| 2     | pedigree | BLOD → BLDN     | HN                         | breeding_horses                                             |
| 3     | races    | RACE            | RA, SE, CS, DM, TM, JG, YS | races, race_entries, courses, mining tables                 |
| 4     | stats    | SNAP → SNPN     | CK                         | race_entry_stats                                            |
| 5     | odds     | RACE (option 2) | O1–O4, HR, H1, H6          | odds, odds_win_history, payouts, ticket pools               |
| 6     | mining   | MING            | DM, TM                     | dm_mining_predictions, tm_mining_predictions                |

`--setup` with no `--phase` runs races → stats → odds → mining. Full masters and full pedigree are loaded once, with `--phase masters --setup` and `--phase pedigree --setup`, so each ten-year race chunk does not download those files again. A normal run with no `--phase` executes all six. Masters go first so jockey and trainer names on the entry can be filled. Races go before stats, odds, and mining, which reference `race_id`.

Every table is an upsert (`INSERT ... ON CONFLICT` via SQLAlchemy Core `insertmanyvalues`). Running the same window again updates rows in place. Commits are chunked. Race rows and their entries commit together. Parsed rows accumulate in buffers and flush in batches, from about a thousand master rows to about ten thousand odds rows.

Progress is written to `logs/load_progress.json`, keyed by phase, setup or normal, and the date window. The next run resumes at the interruption, including the two-step streams (DIFF then DIFN, and the same shape for pedigree and stats). In setup mode a phase already marked complete is skipped. `--force` runs it again. If the progress file says complete and the table is empty, the phase runs again on its own. Watermarks in `etl_watermarks` drive the next incremental `fromtime`.

An unknown record type, an unknown code, or a parse error is written to `error_logs` and the load continues. A failed database batch is rolled back and retried. `JVOpen` is retried three times, waiting 1s, 2s, and 4s. Each post-step after mining is independent: one failure does not skip the others.

After mining, the pipeline refreshes statistics, backtest statistics, and derived columns (nulls only). `--setup` also builds indexes and views first, so the bulk insert itself is not paying for indexes. `--skip-post-mining-tasks` leaves that work for later. `apply-indexes` is the same idea as a manual step after a large load.

#### Pre-race columns and post-race columns stay apart

A value known before the race has no prefix: `odds`, `body_weight`, `jockey_cd`. A value known after the race uses `post_`: `post_final_position`, `post_time`, `post_prize_money`. The latest value overwrites the current column. The value it replaced is kept with `_before` (`jockey_cd_before`, `track_cd_before`). Training views read the pre-race columns as features and the `post_` columns as labels.

#### Numbers a model can use are computed in the pipeline

JV-Data stores a finish time as a four-digit string (`1375` means 1:37.5). The loader writes `post_time_sec` (`97.5`), `post_time_diff_sec`, and `post_margin_length` in horse lengths (nose 0.05, head 0.10, neck 0.25, and so on through 24 codes). After the load, three derived columns are filled:

| Column                        | Meaning                                                                                                          |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `interval_days`               | Days since the horse's previous completed start. Debuts are null. Scratches are not treated as a previous start. |
| `post_pace_position_4c_ratio` | Position at the fourth corner, scaled by field size: `(position - 1) / (starters - 1)`.                          |
| `post_speed_figure`           | A simple speed figure from a distance-band par, a distance adjustment, and a going adjustment.                   |

`post_speed_figure_nishida` is the external Nishida figure (par time, going difference, and weight allowance), scraped rather than computed. `refresh-derived` can target one column and can recompute rows that already have a value (`--force`).

Horses that never faced the starter — scratched, refused at the start, or excluded (`exception_cd` 1, 2, or 3) — remain in `race_entries` and drop out of `v_ml_features`, `v_ml_train_dataset`, and `v_race_entries_valid`. The admin UI hides them on the card by default.

#### Win odds are a time series, with eight movement features

`odds_win_history` stores the win-odds path. `load-timeseries-odds` backfills historical 0B41 series over a date range. `realtime` stores the same series on race day. From six checkpoints — the oldest quote (T1), then 240, 120, 90, 60, and 30 minutes before post (T2–T6) — the pipeline writes eight features to `race_entries.odds_anomaly`:

| Feature               | What it measures                                                                      |
| --------------------- | ------------------------------------------------------------------------------------- |
| `change_rate_60_30`   | Rate of change from 60 minutes out to 30 minutes out. Also labeled `drop` or `surge`. |
| `overall_trend`       | Slope of a linear fit over the whole series.                                          |
| `day_change`          | Overnight change from the first quote into the race-day morning.                      |
| `acceleration`        | Whether the move is speeding up between the middle checkpoints.                       |
| `max_segment_change`  | Largest swing between adjacent checkpoints.                                           |
| `timing_ratio`        | Size of the late move relative to an earlier window.                                  |
| `direction_reversals` | How often the series changes direction.                                               |
| `popularity_shift`    | Change in popularity rank from T1 to T6.                                              |

The JSON also keeps the six checkpoint prices and how many minutes before post each quote actually was. On race day the eight features are ready at the second visit, about half an hour before post. `compute-anomaly` recalculates them from rows already in `odds_win_history`, with no JV-Link call, so a formula change can be backfilled. `--with-anomaly` does the same at the end of a historical 0B41 load.

#### Comments become scores and vectors

JV-Data has no stable comment and no training note. Those texts are scraped into `race_entries_extra` and then run through three steps:

1. `extract-comments` strips boilerplate with a regular expression.
2. `analyze-comments` sends the text to OpenAI gpt-5-nano and stores scores and categories in `race_comments_features`. The Batch API path (`--batch`) is priced at half the synchronous rate. The three sources yield about 34 to 39 features: 11 from the keibabook stable comment, 11 from the netkeiba stable comment, 9 from the keibabook training analysis, plus a few gap scores between subjective and objective tone.
3. `embed-comments` embeds the text with Ruri v3-70m on the local CPU and stores a 384-dimensional vector in `race_comments_embeddings` (pgvector). The embedding step makes no external API call.

The vectors support similarity search. The JSON features are the flattened input for a model such as LightGBM.

#### PostgreSQL is sized for decades of cards

The server is PostgreSQL 18. Ten high-volume tables are range-partitioned by year and registered with pg_partman: `race_entries`, `race_entries_extra`, `odds`, `odds_win_history`, `payouts`, `training_records`, `race_entry_stats`, `race_events`, `race_entry_snapshots`, and `race_comments_features`. pg_cron runs partition maintenance on the first of each month at 02:00 and creates the next year's partitions. Each partitioned primary key includes the partition column.

JSONB holds sparse and variable-length payloads (graded-race info, ticket pools, anomaly features, comment scores), with GIN indexes where those documents are filtered. Career statistics live in materialized views so a card query does not aggregate decades of starts. Embeddings use pgvector. Timestamps are `timestamptz` and treated as JST. The Docker image also enables pg_stat_statements.

`schemas/init.sql` is the source of truth for a new database, together with `schemas/indexes.sql`, `schemas/views.sql`, and the code-master seed. An existing database with data to keep is migrated with Alembic.

#### Scraping fills only the fields JV-Data leaves empty

Playwright and BeautifulSoup collect three sites. The job is a supplement to the official feed.

| Site                   | What is collected                              | Where it lands                                                     |
| ---------------------- | ---------------------------------------------- | ------------------------------------------------------------------ |
| netkeiba               | Race name, stable comment                      | `races.race_name_netkeiba`, `race_entries_extra.nk_stable_comment` |
| 競馬ブック (Keibabook) | Stable talk, training brief, training analysis | `race_entries_extra`                                               |
| 西田式 (Nishida)       | Speed figure                                   | `race_entries.post_speed_figure_nishida`                           |

A JSONL checkpoint resumes a run that was interrupted. VPN rotation and a rate limit keep the crawl polite. The recommended place to run it is the `scraper` container (NordVPN, Playwright, Chromium). Scraping is its own command, so a site change stays inside that job.

Course geometry that JV-Data does not publish — straight length, elevation, and similar figures — is loaded from a hand-maintained CSV by `seed-courses`.

#### It runs with nobody at the keyboard

Option 4 does not raise a JV-Link dialog. The admin UI is a Windows service (NSSM) started with the machine. Task Scheduler runs the morning load, the race-day poll, the evening catch-up, and the audit. On a Synology NAS, DSM tasks run the scraper and the three comment steps after the Windows host has finished the day's JV-Link work. A weekly Docker backup keeps 60 days of dumps.

`check-integrity` compares `race_entries.race_date` with `races.race_date` and looks for duplicates. `check-stubs` watches for masters that never arrived. Logs go to `logs/`. `LOG_LEVEL` sets the level. Every command accepts `--log-file`.

### What the database holds

JV-Data is the primary source. Scraped fields are a secondary source and never overwrite the official record.

| Area              | What is stored                                                                                                              |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Masters           | Horses, jockeys, trainers, owners, breeders, courses, course records, code masters                                          |
| Cards and results | `races`, `race_entries`, `race_entries_extra`                                                                               |
| Odds and money    | `odds` (win, place, bracket quinella, quinella, wide, exacta), `odds_win_history`, `payouts`, ticket-pool totals on `races` |
| Pedigree          | Three generations on `horses`, `breeding_horses`, `pedigree_closure`                                                        |
| Form              | Per-start record counts (CK) in `race_entry_stats`, career materialized views                                               |
| Mining            | JRA-VAN time-model (DM) and matchup-model (TM) predictions, historical and live                                             |
| Race day          | `race_events`, `race_entry_snapshots`, `odds_anomaly` on the entry                                                          |
| Text              | Comments on `race_entries_extra`, structured features, embeddings                                                           |
| Operations        | `error_logs`, `audit_logs`, `etl_watermarks`                                                                                |

Trio and trifecta odds (O5, O6) have parsers and are not loaded. The combination counts are too large. Hill-work and woodchip training (HC, WC) have a parser, a loader, and a `training_records` table. The current load skips them for the same volume reason. `refresh-training-race-ids` is there for rows that do get stored.

### Machine-learning surface

`v_ml_features` exposes pre-race columns. `v_ml_train_dataset` adds the labels. `v_horse_previous_races` is the previous-start set, with the margin behind the winner scaled so a win and a loss share one direction (`post_time_behind_winner_sec`). `v_horse_race_sequence` packs a horse's career into a JSON array for a sequence model.

Career totals are materialized views, refreshed by `refresh-statistics`:

| View                           | Grain                                          |
| ------------------------------ | ---------------------------------------------- |
| `mv_horse_statistics`          | Horse, career                                  |
| `mv_jockey_statistics`         | Jockey, career                                 |
| `mv_trainer_statistics`        | Trainer, career                                |
| `mv_jockey_trainer_statistics` | Jockey and trainer as a pair                   |
| `mv_jockey_course_statistics`  | Jockey at each of the 10 JRA courses           |
| `mv_horse_course_statistics`   | Horse at each course                           |
| `mv_trainer_course_statistics` | Trainer at each course                         |
| `mv_sire_statistics`           | Sire, on his progeny                           |
| `mv_sire_course_statistics`    | Sire at each course                            |
| `mv_broodmare_sire_statistics` | Broodmare sire                                 |
| `mv_ml_features`               | Race-level JSON and arrays expanded to numbers |

`fn_horse_recent_stats` and `fn_jockey_recent_stats` take a code and an as-of date, so a feature can mean "form going into this race" rather than form as of today.

Backtest views are refreshed by `refresh-backtest-statistics`:

| View                         | Role                                                           |
| ---------------------------- | -------------------------------------------------------------- |
| `mv_payout_normalized`       | Payouts on a common scale                                      |
| `mv_multi_race_trends`       | Trends across races                                            |
| `mv_backtest_feature_vector` | One feature vector per starter. Depends on the two views above |
| `mv_price_drift`             | Odds movement. Reads `odds_anomaly`                            |

Graph views are the edge lists for a graph model:

| View                        | Edge                                                            |
| --------------------------- | --------------------------------------------------------------- |
| `v_graph_pedigree_edges`    | Sire and dam                                                    |
| `v_graph_human_edges`       | Jockey and trainer, by affiliation and by riding for each other |
| `v_graph_hetero_edges`      | ridden_by, trained_by, raced_at                                 |
| `v_graph_competition_edges` | Who beat whom                                                   |

Definitions live in `schemas/views.sql`. The write-up is [docs/development/ml-features.md](docs/development/ml-features.md) and [docs/database/views.md](docs/database/views.md).

### Prerequisites

| Requirement | Notes                                                                                |
| ----------- | ------------------------------------------------------------------------------------ |
| Python      | 3.13                                                                                 |
| uv          | Package install and command runner                                                   |
| PostgreSQL  | 18 (Docker is the supported setup)                                                   |
| JV-Link     | Only for JV-Data acquisition. Windows-only, 32-bit COM, called through the C# bridge |
| Docker      | PostgreSQL, scraping, and the comment pipeline                                       |

### Quick start

```powershell
# 1. Clone
git clone <repo-url>; cd jvstable

# 2. Environment
Copy-Item .env.example .env
# Edit .env (DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, and others)

# 3. Start PostgreSQL
docker compose up -d db

# 4. Install dependencies
uv sync

# 5. Create the schema, including the code_masters seed
uv run jvstable init-db

# 6. Load a year (run this on Windows, where JV-Link is installed)
uv run jvstable load-data --start-date 2026-01-01 --end-date 2026-12-31

# 7. Build indexes after a large load
uv run jvstable apply-indexes
```

A first load longer than ten years should be split into ten-year chunks. `--setup` requests the setup stream. See [docs/operations/scenarios.md](docs/operations/scenarios.md).

### Commands

Run `uv run jvstable <command>` (`uv run python -m jvstable.cli <command>` works as well). Every command accepts `--log-file`. Logs go to `logs/` by default. `LOG_LEVEL` changes the level. Full flags are in [docs/operations/commands.md](docs/operations/commands.md).

#### Loading

| Command                | What it does                                                                                                                                                                                                                                                                                                                                                                 |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `init-db`              | Create the schema and seed `code_masters`. `--no-seed-code-masters` skips the seed. `--no-recreate-database` keeps the existing database. `-y` skips the confirmation                                                                                                                                                                                                        |
| `load-data`            | Fetch a date range through JV-Link (Windows). `--phase` selects masters, pedigree, races, stats, odds, or mining. `--setup` is the first-build stream. `--force` reruns a finished setup phase. `--skip-post-mining-tasks` skips the index, view, statistics, and derived-column steps that follow mining. Dates default to three days before today through three days after |
| `load-timeseries-odds` | Backfill historical win-odds series (0B41) into `odds_win_history` (Windows). `--with-anomaly` computes the eight features. `--force` refetches. `--interval` sets the gap between races                                                                                                                                                                                     |
| `compute-anomaly`      | Recompute the eight features from `odds_win_history`. No JV-Link call. `--race-id` limits the run to one race                                                                                                                                                                                                                                                                |
| `realtime`             | Race-day wire (Windows). `--once` is a single pass. `--race-id` is one race. `--target-date` selects the day. `--poll-end-time` overrides 16:45 JST                                                                                                                                                                                                                          |
| `scrape`               | Scrape the web. Prefer the Docker container. `--source` is netkeiba, keibabook, nishida, or all. `--skip-vpn` and `--no-headless` are for local development                                                                                                                                                                                                                  |

#### Comment pipeline

| Command            | What it does                                                                                                                      |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `extract-comments` | Strip boilerplate from `kb_stable_comment` into `kb_stable_comment_extracted`                                                     |
| `analyze-comments` | Structure comment text with gpt-5-nano into `race_comments_features`. `--batch` uses the Batch API. `--dry-run` prints the prompt |
| `embed-comments`   | Embed comment text with Ruri v3-70m into `race_comments_embeddings`                                                               |

#### Maintenance

| Command                       | What it does                                                                                                                               |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `seed-code-masters`           | Idempotent `code_masters` seed                                                                                                             |
| `seed-courses`                | Load hand-maintained course geometry from CSV                                                                                              |
| `apply-views`                 | Create or replace analysis views and materialized views                                                                                    |
| `apply-indexes`               | Create search indexes                                                                                                                      |
| `refresh-pedigree [N]`        | Rebuild `pedigree_closure`. N is 3 to 5, default 4                                                                                         |
| `refresh-training-race-ids`   | Fill estimated race ids on training rows                                                                                                   |
| `refresh-statistics`          | Refresh the career materialized views                                                                                                      |
| `refresh-backtest-statistics` | Refresh `mv_payout_normalized`, `mv_multi_race_trends`, `mv_backtest_feature_vector`, and `mv_price_drift`                                 |
| `refresh-derived`             | Fill `interval_days`, `post_pace_position_4c_ratio`, and `post_speed_figure`. `--target` selects one. `--force` recomputes existing values |
| `link-postponed`              | Set `postponed_to_date` and `original_date` on postponed races                                                                             |

#### Audit

| Command           | What it does                                                                                  |
| ----------------- | --------------------------------------------------------------------------------------------- |
| `check-stubs`     | List masters still stubbed after seven days                                                   |
| `check-integrity` | Compare race dates and look for duplicates. `--start-date` and `--end-date` limit the summary |

### Admin UI

The admin UI is FastAPI, Jinja2, HTMX, and Alpine.js.

```powershell
uv run jvstable admin-ui   # default port 8080, override with ADMIN_UI_PORT
```

| Page                       | What it shows                                                                       |
| -------------------------- | ----------------------------------------------------------------------------------- |
| Dashboard (`/`)            | Table counts, stub counts, load progress, database health                           |
| Cards (`/entries`)         | A day's races, then the card. Scratched horses are hidden unless the box is checked |
| Operations (`/operations`) | Run `load-data`, `check-stubs`, `refresh-statistics`, and other commands            |
| Error logs (`/error-logs`) | Browse and resolve `error_logs`                                                     |
| Logs (`/logs`)             | Log files and the progress JSON                                                     |

### Realtime API

`src/jvstable/api.py` is a FastAPI server that calls JV-Link through the bridge and can write the result into the database. It accepts a netkeiba race id or a JV-Link race id (`YYYYMMDDJJRR`).

```powershell
uv run python -m jvstable.api
# or
uv run uvicorn jvstable.api:app --host 0.0.0.0 --port 8032
```

| Method | Path                  | Role                                                                  |
| ------ | --------------------- | --------------------------------------------------------------------- |
| GET    | `/health`             | Process health                                                        |
| POST   | `/realtime/race`      | One race. Body: `race_id`, optional dataspecs, body weight, save flag |
| POST   | `/realtime/kaisai`    | One meeting day                                                       |
| GET    | `/realtime/dataspecs` | Dataspecs the server knows                                            |

This process holds the JV-Link session. Run it on Windows, and run one JV-Link client at a time.

### Scraping

See the [scraping strength](#scraping-fills-only-the-fields-jv-data-leaves-empty) above for what is collected. Operations, the VPN setup, and per-site notes are in [docs/scraping/](docs/scraping/).

### Comment pipeline

Run the three steps after scraping. The `ml-pipeline` container on the NAS is the intended host. Set `OPENAI_API_KEY` in `.env` and install the extra dependencies with `uv sync --group ml`.

```powershell
uv run jvstable extract-comments
uv run jvstable analyze-comments
uv run jvstable embed-comments
```

Details, prompts, and cost notes are in [docs/development/comment-analysis.md](docs/development/comment-analysis.md).

### Docker

`docker-compose.yml` defines five services.

| Service       | Role                                                                                      |
| ------------- | ----------------------------------------------------------------------------------------- |
| `db`          | PostgreSQL 18 with pg_partman, pg_cron, and pg_stat_statements. Data directory `./pgdata` |
| `backups`     | Scheduled dumps, weekly by default, kept 60 days, written to `./pgdumps`                  |
| `pgadmin`     | pgAdmin 4. Default port 5050                                                              |
| `ml-pipeline` | Comment structuring (OpenAI) and local Ruri v3-70m embeddings                             |
| `scraper`     | NordVPN, Playwright, and Chromium                                                         |

```powershell
docker compose up -d db
docker compose up -d

docker compose run --rm ml-pipeline analyze-comments
docker compose run --rm ml-pipeline embed-comments
docker compose run --rm scraper
docker compose run --rm scraper bash
```

Extra local settings belong in a second compose file: `docker compose -f docker-compose.yml -f <override> ...`.

### Scheduled operation

Scripts under `installer/` register NSSM services and Task Scheduler jobs.

| Script                    | Role                        |
| ------------------------- | --------------------------- |
| `installer/install.ps1`   | Register services and tasks |
| `installer/uninstall.ps1` | Remove them                 |
| `installer/status.ps1`    | Show status                 |

#### Windows tasks

| Task                         | How            | When                                    |
| ---------------------------- | -------------- | --------------------------------------- |
| admin-ui                     | NSSM service   | At boot, stays up                       |
| JVStable-RealtimeOncePrevDay | Task Scheduler | Daily 01:00, previous day               |
| JVStable-RealtimeOnce        | Task Scheduler | Daily 03:00 and 19:30                   |
| JVStable-Morning             | Task Scheduler | Daily 07:00                             |
| JVStable-Realtime            | Task Scheduler | Daily 08:00. Polling stops at 16:45 JST |
| JVStable-RealtimeOnceNextDay | Task Scheduler | Daily 17:00, 20:00, and 23:20, next day |
| JVStable-Night               | Task Scheduler | Daily 20:30                             |
| JVStable-Audit               | Task Scheduler | Daily 21:30                             |

#### NAS tasks (Synology DSM)

| Task             | When        | Container   |
| ---------------- | ----------- | ----------- |
| scraper          | Daily 21:50 | scraper     |
| extract-comments | Daily 22:20 | ml-pipeline |
| analyze-comments | Daily 22:40 | ml-pipeline |
| embed-comments   | Daily 23:00 | ml-pipeline |

See [docs/operations/automation.md](docs/operations/automation.md).

### Migrations

A new database is created with `init-db` from `schemas/init.sql`. A database that already has data is changed with Alembic.

```powershell
uv run alembic upgrade head
uv run alembic current
```

See [docs/operations/migration.md](docs/operations/migration.md).

### Repository layout

```text
jvstable/
├── src/jvstable/
│   ├── cli/           # CLI commands
│   ├── core/          # Domain types, retry
│   ├── infra/         # Database, JV-Link client, dump reader, bridge process
│   ├── loaders/       # Upserts and batch writes
│   ├── ml/            # Comment extraction, LLM features, embeddings
│   ├── orchestration/ # Phases, progress, buffers, derived columns, audit
│   ├── parsers/       # JV-Data parsers
│   ├── scraping/      # Playwright scrapers and VPN
│   ├── admin_ui/      # Admin UI (FastAPI, Jinja2, HTMX)
│   ├── api.py         # Realtime HTTP API
│   └── data_loader.py # load-data orchestration
├── jvlink-bridge/     # 32-bit C# bridge for JV-Link COM
├── schemas/           # init.sql, indexes.sql, views.sql, seeds/
├── alembic/           # Migrations for an existing database
├── installer/         # NSSM and Task Scheduler setup
├── references/        # JV-Data spec (PDF, CSV, C# struct)
├── docs/              # Design and operations (Japanese)
├── tests/             # Unit and integration tests
├── docker/            # entrypoint.sh
├── Dockerfile.postgres
├── Dockerfile.ml-pipeline
├── Dockerfile.scraper
└── docker-compose.yml
```

### Documentation

#### Operations

| Document                                                           | Contents                       |
| ------------------------------------------------------------------ | ------------------------------ |
| [docs/operations/setup.md](docs/operations/setup.md)               | First-time setup               |
| [docs/operations/commands.md](docs/operations/commands.md)         | Commands and flags             |
| [docs/operations/scenarios.md](docs/operations/scenarios.md)       | First load, daily run, failure |
| [docs/operations/automation.md](docs/operations/automation.md)     | NSSM and Task Scheduler        |
| [docs/operations/docker.md](docs/operations/docker.md)             | Docker and PostgreSQL          |
| [docs/operations/backup.md](docs/operations/backup.md)             | Backup and restore             |
| [docs/operations/migration.md](docs/operations/migration.md)       | Alembic                        |
| [docs/operations/realtime.md](docs/operations/realtime.md)         | Race-day command               |
| [docs/operations/data-quality.md](docs/operations/data-quality.md) | Audits                         |

#### Design

| Document                         | Contents                            |
| -------------------------------- | ----------------------------------- |
| [docs/overview/](docs/overview/) | Product, architecture, data sources |
| [docs/database/](docs/database/) | Schema, indexes, views, partitions  |
| [docs/etl/](docs/etl/)           | Pipeline and the C# bridge          |
| [docs/scraping/](docs/scraping/) | Scraping                            |
| [docs/admin-ui/](docs/admin-ui/) | Admin UI                            |

#### Development

| Document                                                                     | Contents                        |
| ---------------------------------------------------------------------------- | ------------------------------- |
| [docs/development/comment-analysis.md](docs/development/comment-analysis.md) | Comment features and embeddings |
| [docs/development/ml-features.md](docs/development/ml-features.md)           | Feature definitions             |
| [docs/development/testing.md](docs/development/testing.md)                   | Tests                           |
| [docs/reference/](docs/reference/)                                           | Code tables and glossary        |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md)                                     | Troubleshooting                 |

### License

[MIT License](LICENSE)

---

## 日本語

[English](#english)

### はじめに

JVStable は、日本の競馬を分析・予測するためのデータ基盤である。JRA-VAN Data Lab.（JV-Link / JV-Data）の公式フィードを読み、公式フィードが持たない少数の項目を補い、両方を PostgreSQL 上の出馬表として格納する。下流の学習と推論は、このデータベースを読む。

競馬データには二つの時計がある。一つは蓄積である。出馬表、成績、マスタ、血統、オッズ、払戻、JRA-VAN 自身のマイニング予想が 1986 年以降分そろう。もう一つは開催当日である。オッズ、票数、馬体重、出走取消、騎手変更、確定成績が午後を通じて届く。予測システムが必要とするのは、この両方を一つのデータベースに置き、レース前の入力とレース後のラベルを分け、出走する馬と騎手の過去を出馬表から辿れる状態である。JVStable はそのデータベースである。下流の処理は SQL、マテリアライズドビュー、または小さな HTTP API を読む。

スキーマは、最も多い問い合わせに合わせて組んである。その問い合わせとは、そのレースの出馬表、出走者全員の前走、その馬の血統である。これらの経路にはインデックスを張り、ホットパスに JOIN が残る箇所は必要な行へカラムを持たせてある。走破タイムは秒、着差は馬身、オッズは時系列であり、発走前に変動の特徴量まで計算する。厩舎コメントと調教解説は、勾配ブースティング用のスコアと、類似検索用のベクトルになる。

JVStable を動かすのは、このストアの上に分析や予測を組む開発者と運用者である。操作面は `jvstable` CLI、Windows タスクスケジューラ、管理 UI である。PostgreSQL、スクレイパー、コメントパイプラインは Docker で動く。JV-Link 本体は Windows に残す。COM サーバは 32bit かつ Windows 専用であり、それを駆動する C# ブリッジはこのリポジトリに含まれる。

設計と運用の詳細は [`docs/`](docs/) にある。この後半は README の日本語版であり、前半の [English](#english) と同じ内容である。

### 目次

- [はじめに](#はじめに)
- [技術的な強み](#技術的な強み)
- [データベースに入るもの](#データベースに入るもの)
- [機械学習に渡す面](#機械学習に渡す面)
- [前提条件](#前提条件)
- [クイックスタート](#クイックスタート)
- [主なコマンド](#主なコマンド)
- [管理 UI](#管理-ui)
- [リアルタイム API](#リアルタイム-api)
- [スクレイピング](#スクレイピング)
- [コメントパイプライン](#コメントパイプライン)
- [Docker 構成](#docker-構成)
- [起動自動化](#起動自動化)
- [マイグレーション](#マイグレーション)
- [プロジェクト構成](#プロジェクト構成)
- [ドキュメント](#ドキュメント)
- [ライセンス](#ライセンス)

### 技術的な強み

#### 蓄積と開催当日を一つのデータベースに置く

`load-data` が蓄積系を取る。`--setup` は JV-Link の option 4 である。ダイアログを出さないセットアップストリームで、1986 年以降のレース全履歴とマスタ全件を取得する。日次は option 1 で日付窓を取る。日付を省略したときの窓は、実行日の 3 日前から 3 日後までである。10 年を超える初回フルロードは 10 年ずつに分ける。手順は [docs/operations/scenarios.md](docs/operations/scenarios.md) を参照する。

`realtime` は開催当日の速報を 5 分間隔で巡回する。当日の出馬表から始め、非開催日は直ちに終了する。終了条件は 16:45 JST、全レースの確定取得、または最終レース発走から 60 分のいずれかである。各レースは三回訪れる。発走 55〜65 分前、発走 25〜35 分前（馬体重、単勝オッズの時系列、異常検知特徴量）、発走後 35〜45 分（確定値）である。`--once` は 1 パス、`--race-id` は 1 レースである。

確定済みの値は、あとから届いた速報で潰さない。オッズとマイニングはより大きい `data_kbn` を残す。レースと出走馬は `data_division` を単調に上げてマージし、確定後に区分 2 が再送されても着順とタイムを維持する。出走取消は `exception_cd` と `is_cancelled` を立て、行は残す。履歴とオッズの分母が行を必要とするためである。変更は `race_events` にも書く。速報の反映先は当日開催であり、過去日には当てない。

途中の出馬表状態は `race_entry_snapshots` に残す。同じ Windows マシン上の下流サービスは、HTTP で 1 レースまたは 1 開催日を引ける。[リアルタイム API](#リアルタイム-api) を参照する。

#### 出馬表がスキーマの中心である

カード照会は `race_entries` から始まる。行は `race_date`、騎手名、調教師名、競馬場、馬場、距離、馬場状態を持つ。ある馬の前走は `(horse_cd, race_date DESC)` のインデックス範囲である。`jockey_cd`、`trainer_cd`、`owner_cd` にも同じ形のインデックスがあり、同一競馬場・馬場・距離の前走用に広いインデックスもある。主キーは `(id, race_date)` である。`race_date` でパーティションしているため、パーティションキーを主キーに含める。

馬と人の同一性は JV-Data のコードである。マスタ行が持つ名称は現在の名称であり、改名しても統計上の主体は割れない。名称履歴テーブルは持たない。出馬表の照会がマスタへ JOIN せずに済むよう、出走行にも名称カラムを持たせる。

#### 3代血統を馬の行に置く

競走馬マスタ（レコード UM）は、父・母、祖父母 4 頭、曾祖父母 8 頭を、コードと名前の組で `horses` に書く。出馬表と 3 代血統は `race_entries` と `horses` の JOIN である（`v_race_entries_with_pedigree` がその JOIN である）。父と母には外部キーを張らない。互いを参照する馬の初回ロードがコミットできるようにするためである。

繁殖馬ファイル（HN）は `breeding_horses` に入る。馬の行に名前がある 14 頭を超えて祖先を辿るときは、`refresh-pedigree` が `pedigree_closure` を 3〜5 世代（既定 4）で再構築する。

#### マスタが未着でもロードは止まらない

`race_entries` から馬・騎手・調教師・馬主へ、`horses` から調教師・生産者・馬主への外部キーは有効である。出馬表は、指しているマスタより先に届くことがある。INSERT / UPDATE トリガーが欠けている行を `is_stub = TRUE` で作り、バッチはコミットする。マスタファイルが後から届くと、upsert がスタブを上書きしてフラグを下ろす。`check-stubs` は、7 日経っても `is_stub = TRUE` のままの行を一覧する。

#### JV-Link は 32bit の C# ブリッジが所有する

JV-Link は 32bit の COM サーバである。64bit Python から pywin32 や comtypes で呼ぶと、STA がデッドロックし、BSTR のマーシャリングが壊れ、JV-Link 内部のメッセージループがブロックされて長い読み取りがハングする。JVStable は COM オブジェクトを `jvlink-bridge` の中に置く。これは 32bit の C# WinForms プロセス（.NET、`win-x86`）である。ActiveX コントロールを正規の `Application.Run` メッセージループ上でホストし、`JVRead` は `BeginInvoke` で 1 件ずつスケジュールする。JV-Link 自身のメッセージ処理が動き続ける。

蓄積系はマルチダンプモードである。ブリッジは `JVInit` を 1 回だけ呼び、リクエストごとに `JVOpen`、ダウンロード待機、`JVRead` ループ、Shift-JIS バイト列の Base64 化、JSONL 書き出し、`JVClose` を実行する。Python の `DumpFileIterator` は、ライブ読み取りと同じ `(戻り値, レコード, ファイル名)` の形でそのファイルを読む。開催当日は、同じブリッジ上の JSON Lines セッション（`JVRTOpen` / `JVRead`）を使う。一括読み取りは C# プロセスの中で完結させる。1 件ずつの対話はライブセッションに限る。蓄積系で同じ対話をすると、JV-Link のメッセージループが止まるためである。

JV-Link は同時に 1 インスタンスだけ動かす。

#### パーサーは公開されているバイトレイアウトに従う

フィールドの位置、幅、型は `references/JVData_Struct.cs` に合わせる。C# 構造体は 1-based なので、Python のオフセットは `bSt - 1` である。文字列は Shift-JIS（cp932）でデコードする。レコードはすべて `parse_record()` を通る。パースに失敗したレコードは行を作らない。ロードはログを残して続行する。`references/` のフォーマット CSV とインターフェース PDF が、パーサーの照合先である。

#### ロードは止めてやり直せる

6 フェーズを依存順に実行する。

| 順  | フェーズ | ストリーム       | レコード                   | 格納先                                                      |
| --- | -------- | ---------------- | -------------------------- | ----------------------------------------------------------- |
| 1   | masters  | DIFF → DIFN      | UM, KS, CH, BN, BR, RC     | horses, jockeys, trainers, owners, breeders, course_records |
| 2   | pedigree | BLOD → BLDN      | HN                         | breeding_horses                                             |
| 3   | races    | RACE             | RA, SE, CS, DM, TM, JG, YS | races, race_entries, courses, マイニング各表                |
| 4   | stats    | SNAP → SNPN      | CK                         | race_entry_stats                                            |
| 5   | odds     | RACE（option 2） | O1〜O4, HR, H1, H6         | odds, odds_win_history, payouts, 票数プール                 |
| 6   | mining   | MING             | DM, TM                     | dm_mining_predictions, tm_mining_predictions                |

`--phase` なしの `--setup` は races → stats → odds → mining を実行する。マスタ全件と血統全件は `--phase masters --setup` と `--phase pedigree --setup` で一度だけ取る。10 年ごとのレース分割のたびに、これらのファイルを取り直さないためである。`--phase` を付けない通常実行は 6 フェーズすべてを実行する。騎手名と調教師名を出走行へ埋めるため、マスタを先にする。stats、odds、mining は `race_id` を参照するため、races を先にする。

全テーブルが upsert である（SQLAlchemy Core の `insertmanyvalues` による `INSERT ... ON CONFLICT`）。同じ窓を再実行しても行は増えず、その場で更新される。コミットはチャンク単位であり、レースとその出走馬はまとめてコミットする。パース結果はバッファに溜め、マスタで約 1,000 行、オッズで約 10,000 行の規模でフラッシュする。

進捗は `logs/load_progress.json` に書く。キーはフェーズ、setup か通常か、日付窓である。次回実行は中断地点から再開する。DIFF の次に DIFN が来る二段ストリーム（血統と stats も同形）もストリーム単位で再開する。セットアップモードでは、完了マーク済みのフェーズをスキップする。`--force` で再実行する。進捗が完了でテーブルが 0 件のときは、そのフェーズを自ら再実行する。次の増分 `fromtime` は `etl_watermarks` のウォーターマークが決める。

未知のレコード種別、未知のコード、パースエラーは `error_logs` に書いてロードを続ける。失敗した DB バッチはロールバックして再試行する。`JVOpen` は 1 秒、2 秒、4 秒の間隔で 3 回再試行する。mining 後の各後処理は独立しており、一つが失敗しても残りは実行する。

mining のあと、統計、バックテスト統計、派生カラム（未計算分のみ）を更新する。`--setup` ではその前にインデックスとビューを作る。一括 INSERT の最中にインデックスのコストを払わないためである。`--skip-post-mining-tasks` は、この後処理を後回しにする。大量ロードのあとで手で実行する `apply-indexes` も同じ考え方である。

#### 事前カラムと事後カラムを分けておく

レース前に分かる値には接頭辞を付けない。`odds`、`body_weight`、`jockey_cd` がそれである。レース後に分かる値には `post_` を付ける。`post_final_position`、`post_time`、`post_prize_money` がそれである。最新値は現在のカラムを上書きする。置き換えられる前の値は `_before` で残す（`jockey_cd_before`、`track_cd_before`）。学習用ビューは、レース前カラムを特徴量、`post_` カラムをラベルとして読む。

#### モデルが使う数値はパイプラインの中で計算する

JV-Data の走破タイムは 4 桁の文字列である（`1375` は 1 分 37 秒 5）。ローダーは `post_time_sec`（`97.5`）、`post_time_diff_sec`、馬身単位の `post_margin_length` を書く（ハナ 0.05、アタマ 0.10、クビ 0.25。着差コードは 24 種）。ロード後に、三つの派生カラムを埋める。

| カラム                        | 意味                                                                      |
| ----------------------------- | ------------------------------------------------------------------------- |
| `interval_days`               | その馬の直前の完走からの日数。初出走は null。出走取消は前走として扱わない |
| `post_pace_position_4c_ratio` | 4 コーナー順位を頭数で正規化した値。`(順位 - 1) / (出走頭数 - 1)`         |
| `post_speed_figure`           | 距離帯ごとの基準タイム、距離補正、馬場補正から出す簡易スピード指数        |

`post_speed_figure_nishida` は西田式スピード指数である。基準タイム、馬場差、斤量補正を含む外部指標であり、計算では作らずスクレイピングで取る。`refresh-derived` はカラムを個別に指定でき、値が入っている行も `--force` で再計算できる。

発走しなかった馬（出走取消、発走除外、競走除外。`exception_cd` が 1、2、3）は `race_entries` に残し、`v_ml_features`、`v_ml_train_dataset`、`v_race_entries_valid` からは外す。管理 UI の出馬表も、既定ではこれらの行を隠す。

#### 単勝オッズは時系列であり、変動特徴量を 8 つ持つ

`odds_win_history` が単勝オッズの経路を持つ。`load-timeseries-odds` は過去の 0B41 を日付範囲で埋める。`realtime` は開催当日に同じ系列を格納する。6 つの時点、すなわち最古の気配（T1）、発走 240 分前、120 分前、90 分前、60 分前、30 分前（T2〜T6）から、8 特徴量を `race_entries.odds_anomaly` に書く。

| 特徴量                | 測っているもの                                                             |
| --------------------- | -------------------------------------------------------------------------- |
| `change_rate_60_30`   | 発走 60 分前から 30 分前への変化率。`drop` または `surge` のラベルも付ける |
| `overall_trend`       | 系列全体への直線の傾き                                                     |
| `day_change`          | 最初の気配から開催当日朝までの夜間の変化                                   |
| `acceleration`        | 中盤のチェックポイント間で、動きが加速しているか                           |
| `max_segment_change`  | 隣り合うチェックポイント間の最大変動                                       |
| `timing_ratio`        | 終盤の動きが、それより前の窓に対してどれだけ大きいか                       |
| `direction_reversals` | 系列が向きを変えた回数                                                     |
| `popularity_shift`    | T1 から T6 への人気順位の変化                                              |

JSON には、6 時点のオッズと、各気配が実際に発走何分前だったかも残す。開催当日は、2 回目の訪問（発走の約 30 分前）の時点で 8 特徴量が揃う。`compute-anomaly` は、既に `odds_win_history` にある行から再計算する。JV-Link を呼ばないので、式を変えたあとのバックフィルに使える。`--with-anomaly` は、過去 0B41 の取得の最後に同じ計算をする。

#### コメントをスコアとベクトルにする

JV-Data に厩舎コメントと調教解説はない。これらの文章はスクレイピングで `race_entries_extra` に入れ、三段階で処理する。

1. `extract-comments` が正規表現で定型句を除く。
2. `analyze-comments` が OpenAI gpt-5-nano に送り、スコアと分類を `race_comments_features` に格納する。`--batch` の Batch API は同期呼び出しの半額である。三つのソースからおよそ 34〜39 特徴量になる。競馬ブックの厩舎コメントが 11、netkeiba の厩舎コメントが 11、競馬ブックの攻め解説が 9、主観と客観の乖離スコアがさらに数個である。
3. `embed-comments` がローカル CPU の Ruri v3-70m で埋め込み、384 次元ベクトルを `race_comments_embeddings`（pgvector）に格納する。埋め込みに外部 API は使わない。

ベクトルは類似検索に使う。JSON の特徴量は、LightGBM のようなモデルへ平らにして渡す入力である。

#### 数十年分の出馬表を前提に PostgreSQL を組む

サーバは PostgreSQL 18 である。量の多い 10 テーブルを年でレンジパーティションし、pg_partman に登録する。対象は `race_entries`、`race_entries_extra`、`odds`、`odds_win_history`、`payouts`、`training_records`、`race_entry_stats`、`race_events`、`race_entry_snapshots`、`race_comments_features` である。pg_cron が毎月 1 日 02:00 にパーティションメンテナンスを実行し、翌年のパーティションを作る。パーティションした主キーには、パーティションカラムを含める。

疎なデータと可変長のデータ（重賞情報、票数プール、異常検知、コメントスコア）は JSONB に置き、絞り込むドキュメントには GIN インデックスを張る。通算成績はマテリアライズドビューに置き、出馬表の照会が数十年分の出走をその場で集計しないようにする。埋め込みは pgvector を使う。タイムスタンプは `timestamptz` であり、JST として扱う。Docker イメージでは pg_stat_statements も有効にする。

新規データベースの正本は `schemas/init.sql` であり、`schemas/indexes.sql`、`schemas/views.sql`、コードマスタのシードと組で使う。データを残した既存データベースの変更は Alembic で行う。

#### スクレイピングは JV-Data が空欄にしている項目だけを埋める

Playwright と BeautifulSoup で三つのサイトを取る。この処理は公式フィードの補完である。

| サイト     | 取得するもの                         | 格納先                                                             |
| ---------- | ------------------------------------ | ------------------------------------------------------------------ |
| netkeiba   | レース名、厩舎コメント               | `races.race_name_netkeiba`、`race_entries_extra.nk_stable_comment` |
| 競馬ブック | 厩舎の話（談話）、調教短評、攻め解説 | `race_entries_extra`                                               |
| 西田式     | スピード指数                         | `race_entries.post_speed_figure_nishida`                           |

JSONL のチェックポイントが、中断した実行を再開位置から続ける。VPN のローテーションとレート制限で、相手サーバへの負荷を抑える。実行場所は `scraper` コンテナ（NordVPN、Playwright、Chromium）を推奨する。スクレイピングは独立したコマンドなので、サイト側の変化はそのジョブの中に収まる。

JV-Data が公開していないコース形状（直線距離、高低差など）は、手入力の CSV を `seed-courses` で入れる。

#### キーボードの前に人がいなくても回る

option 4 は JV-Link のダイアログを出さない。管理 UI は、マシン起動時に NSSM の Windows サービスとして上がる。タスクスケジューラが朝のロード、開催当日の巡回、夜の取り込み、監査を実行する。Synology NAS では、Windows 側の当日分 JV-Link が終わったあと、DSM のタスクがスクレイパーとコメント三段階を実行する。Docker のバックアップは週次で、ダンプを 60 日保持する。

`check-integrity` は `race_entries.race_date` と `races.race_date` の不一致と重複を見る。`check-stubs` は届かなかったマスタを監視する。ログは `logs/` に出る。レベルは `LOG_LEVEL` で変える。すべてのコマンドが `--log-file` を受け付ける。

### データベースに入るもの

JV-Data が正本である。スクレイピングで取る項目は副本であり、公式レコードを上書きしない。

| 領域         | 格納するもの                                                                                        |
| ------------ | --------------------------------------------------------------------------------------------------- |
| マスタ       | 馬、騎手、調教師、馬主、生産者、競馬場、コースレコード、コードマスタ                                |
| 出馬表と成績 | `races`、`race_entries`、`race_entries_extra`                                                       |
| オッズと金銭 | `odds`（単勝、複勝、枠連、馬連、ワイド、馬単）、`odds_win_history`、`payouts`、`races` 上の票数合計 |
| 血統         | `horses` 上の 3 代、`breeding_horses`、`pedigree_closure`                                           |
| 成績集計     | 出走別着度数（CK）の `race_entry_stats`、通算成績のマテリアライズドビュー                           |
| マイニング   | JRA-VAN のタイム型（DM）と対戦型（TM）。蓄積と速報の両方                                            |
| 開催当日     | `race_events`、`race_entry_snapshots`、出走行の `odds_anomaly`                                      |
| テキスト     | `race_entries_extra` のコメント、構造化特徴量、埋め込み                                             |
| 運用         | `error_logs`、`audit_logs`、`etl_watermarks`                                                        |

3 連複と 3 連単のオッズ（O5、O6）はパーサーがあり、データベースには入れない。組み合わせ数が大きすぎるためである。坂路調教とウッドチップ調教（HC、WC）は、パーサー、ローダー、`training_records` テーブルを持つ。現行のロードは、同じ理由でこれらをスキップする。`refresh-training-race-ids` は、格納された行のレース ID を推定で埋めるためのコマンドである。

### 機械学習に渡す面

`v_ml_features` はレース前のカラムを出す。`v_ml_train_dataset` はラベルを足す。`v_horse_previous_races` は前走集合であり、勝ち馬からの遅れを、勝ちも負けも同じ向きになるよう `post_time_behind_winner_sec` で揃える。`v_horse_race_sequence` は、馬のキャリアを JSON 配列にまとめ、系列モデルへ渡す。

通算成績はマテリアライズドビューであり、`refresh-statistics` で更新する。

| ビュー                         | 粒度                                 |
| ------------------------------ | ------------------------------------ |
| `mv_horse_statistics`          | 馬の通算                             |
| `mv_jockey_statistics`         | 騎手の通算                           |
| `mv_trainer_statistics`        | 調教師の通算                         |
| `mv_jockey_trainer_statistics` | 騎手と調教師の組                     |
| `mv_jockey_course_statistics`  | 騎手 × JRA 10 場                     |
| `mv_horse_course_statistics`   | 馬 × 競馬場                          |
| `mv_trainer_course_statistics` | 調教師 × 競馬場                      |
| `mv_sire_statistics`           | 種牡馬（産駒成績）                   |
| `mv_sire_course_statistics`    | 種牡馬 × 競馬場                      |
| `mv_broodmare_sire_statistics` | 母父（BMS）                          |
| `mv_ml_features`               | レース単位の JSON と配列を数値へ展開 |

`fn_horse_recent_stats` と `fn_jockey_recent_stats` はコードと基準日を取る。特徴量が「今日時点の成績」にならず、「そのレースに向かう時点の成績」になる。

バックテスト用ビューは `refresh-backtest-statistics` で更新する。

| ビュー                       | 役割                                                            |
| ---------------------------- | --------------------------------------------------------------- |
| `mv_payout_normalized`       | 払戻を共通の尺度に置く                                          |
| `mv_multi_race_trends`       | 複数レースにまたがる傾向                                        |
| `mv_backtest_feature_vector` | 出走馬 1 頭につき 1 本の特徴量ベクトル。上の 2 ビューに依存する |
| `mv_price_drift`             | オッズの動き。`odds_anomaly` を読む                             |

グラフビューは、グラフモデル用のエッジリストである。

| ビュー                      | エッジ                          |
| --------------------------- | ------------------------------- |
| `v_graph_pedigree_edges`    | 父と母                          |
| `v_graph_human_edges`       | 騎手と調教師。所属と、騎乗関係  |
| `v_graph_hetero_edges`      | ridden_by、trained_by、raced_at |
| `v_graph_competition_edges` | 誰が誰に勝ったか                |

定義の正本は `schemas/views.sql` である。説明は [docs/development/ml-features.md](docs/development/ml-features.md) と [docs/database/views.md](docs/database/views.md) にある。

### 前提条件

| 項目       | 要件                                                                               |
| ---------- | ---------------------------------------------------------------------------------- |
| Python     | 3.13                                                                               |
| uv         | パッケージの導入とコマンド実行                                                     |
| PostgreSQL | 18（Docker を標準とする）                                                          |
| JV-Link    | JV-Data を取るときだけ必要。Windows 専用の 32bit COM であり、C# ブリッジ経由で呼ぶ |
| Docker     | PostgreSQL、スクレイピング、コメントパイプライン                                   |

### クイックスタート

```powershell
# 1. クローン
git clone <repo-url>; cd jvstable

# 2. 環境変数
Copy-Item .env.example .env
# .env を編集する（DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD など）

# 3. PostgreSQL を起動する
docker compose up -d db

# 4. 依存関係を入れる
uv sync

# 5. スキーマを作る（code_masters のシードを含む）
uv run jvstable init-db

# 6. 1 年分を取る（JV-Link がある Windows で実行する）
uv run jvstable load-data --start-date 2026-01-01 --end-date 2026-12-31

# 7. 大量ロードのあとでインデックスを作る
uv run jvstable apply-indexes
```

10 年を超える初回ロードは 10 年ずつに分ける。`--setup` はセットアップストリームを要求する。詳細は [docs/operations/scenarios.md](docs/operations/scenarios.md) を参照する。

### 主なコマンド

`uv run jvstable <command>` で実行する（`uv run python -m jvstable.cli <command>` も可）。すべてのコマンドが `--log-file` を受け付ける。ログの既定の出力先は `logs/` である。レベルは `LOG_LEVEL` で変える。フラグの全量は [docs/operations/commands.md](docs/operations/commands.md) を参照する。

#### データ取得・保存

| コマンド               | 説明                                                                                                                                                                                                                                                                                                                       |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `init-db`              | スキーマを作り `code_masters` をシードする。`--no-seed-code-masters` でシードを省く。`--no-recreate-database` で既存 DB を残す。`-y` で確認を省く                                                                                                                                                                          |
| `load-data`            | JV-Link 経由で日付範囲を取る（Windows）。`--phase` は masters、pedigree、races、stats、odds、mining。`--setup` は初回構築用ストリーム。`--force` は完了済みセットアップフェーズを再実行する。`--skip-post-mining-tasks` は mining 後のインデックス、ビュー、統計、派生カラムを省く。日付の既定は実行日の 3 日前から 3 日後 |
| `load-timeseries-odds` | 過去の単勝オッズ時系列（0B41）を `odds_win_history` に埋める（Windows）。`--with-anomaly` で 8 特徴量を計算する。`--force` で取り直す。`--interval` でレース間の間隔を指定する                                                                                                                                             |
| `compute-anomaly`      | `odds_win_history` から 8 特徴量を再計算する。JV-Link は呼ばない。`--race-id` で 1 レースに限る                                                                                                                                                                                                                            |
| `realtime`             | 開催当日の速報（Windows）。`--once` は 1 パス。`--race-id` は 1 レース。`--target-date` で日付を指定する。`--poll-end-time` で 16:45 JST を上書きする                                                                                                                                                                      |
| `scrape`               | Web を取る。Docker コンテナでの実行を推奨する。`--source` は netkeiba、keibabook、nishida、all。`--skip-vpn` と `--no-headless` はローカル開発用                                                                                                                                                                           |

#### コメントパイプライン

| コマンド           | 説明                                                                                                                            |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `extract-comments` | `kb_stable_comment` から定型句を除き `kb_stable_comment_extracted` に格納する                                                   |
| `analyze-comments` | gpt-5-nano でコメントを構造化し `race_comments_features` に格納する。`--batch` は Batch API。`--dry-run` はプロンプトを表示する |
| `embed-comments`   | Ruri v3-70m でコメントを埋め込み `race_comments_embeddings` に格納する                                                          |

#### メンテナンス

| コマンド                      | 説明                                                                                                                                  |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `seed-code-masters`           | `code_masters` の冪等なシード                                                                                                         |
| `seed-courses`                | 手入力のコース形状を CSV から投入する                                                                                                 |
| `apply-views`                 | 分析用ビューとマテリアライズドビューを作成または置換する                                                                              |
| `apply-indexes`               | 検索用インデックスを作る                                                                                                              |
| `refresh-pedigree [N]`        | `pedigree_closure` を再構築する。N は 3〜5、既定 4                                                                                    |
| `refresh-training-race-ids`   | 調教行のレース ID を推定で埋める                                                                                                      |
| `refresh-statistics`          | 通算成績のマテリアライズドビューを更新する                                                                                            |
| `refresh-backtest-statistics` | `mv_payout_normalized`、`mv_multi_race_trends`、`mv_backtest_feature_vector`、`mv_price_drift` を更新する                             |
| `refresh-derived`             | `interval_days`、`post_pace_position_4c_ratio`、`post_speed_figure` を埋める。`--target` で一つを選ぶ。`--force` で既存値も再計算する |
| `link-postponed`              | 順延レースの `postponed_to_date` と `original_date` を設定する                                                                        |

#### 監査・診断

| コマンド          | 説明                                                                                |
| ----------------- | ----------------------------------------------------------------------------------- |
| `check-stubs`     | 7 日以上スタブのままのマスタを一覧する                                              |
| `check-integrity` | レース日付の不一致と重複を調べる。`--start-date` と `--end-date` で要約の範囲を限る |

### 管理 UI

管理 UI は FastAPI、Jinja2、HTMX、Alpine.js で組んである。

```powershell
uv run jvstable admin-ui   # 既定ポート 8080。ADMIN_UI_PORT で変更できる
```

| 画面                        | 内容                                                                 |
| --------------------------- | -------------------------------------------------------------------- |
| ダッシュボード（`/`）       | テーブル件数、スタブ件数、ロード進捗、DB の健全性                    |
| 出馬表（`/entries`）        | 日付のレース一覧から出馬表へ進む。取消馬は、チェックを入れるまで隠す |
| データ運用（`/operations`） | `load-data`、`check-stubs`、`refresh-statistics` などの実行          |
| エラーログ（`/error-logs`） | `error_logs` の閲覧と解決                                            |
| ログ（`/logs`）             | ログファイルと進捗 JSON                                              |

### リアルタイム API

`src/jvstable/api.py` は FastAPI サーバである。ブリッジ経由で JV-Link を呼び、結果をデータベースへ書ける。レース ID は netkeiba 形式と JV-Link 形式（`YYYYMMDDJJRR`）のどちらも受け付ける。

```powershell
uv run python -m jvstable.api
# または
uv run uvicorn jvstable.api:app --host 0.0.0.0 --port 8032
```

| メソッド | パス                  | 役割                                                            |
| -------- | --------------------- | --------------------------------------------------------------- |
| GET      | `/health`             | プロセスの健全性                                                |
| POST     | `/realtime/race`      | 1 レース。本体は `race_id`、任意で dataspec、馬体重、保存フラグ |
| POST     | `/realtime/kaisai`    | 1 開催日                                                        |
| GET      | `/realtime/dataspecs` | サーバが知っている dataspec                                     |

このプロセスが JV-Link セッションを保持する。Windows 上で動かし、JV-Link のクライアントは同時に一つにする。

### スクレイピング

取得内容は、上の [スクレイピングは JV-Data が空欄にしている項目だけを埋める](#スクレイピングは-jv-data-が空欄にしている項目だけを埋める) を参照する。運用、VPN、サイト別のメモは [docs/scraping/](docs/scraping/) にある。

### コメントパイプライン

スクレイピングのあとに三段階を実行する。実行場所は NAS 上の `ml-pipeline` コンテナを想定する。`.env` に `OPENAI_API_KEY` を設定し、追加依存は `uv sync --group ml` で入れる。

```powershell
uv run jvstable extract-comments
uv run jvstable analyze-comments
uv run jvstable embed-comments
```

プロンプトとコストの詳細は [docs/development/comment-analysis.md](docs/development/comment-analysis.md) を参照する。

### Docker 構成

`docker-compose.yml` は 5 サービスを定義する。

| サービス      | 役割                                                                                           |
| ------------- | ---------------------------------------------------------------------------------------------- |
| `db`          | PostgreSQL 18。pg_partman、pg_cron、pg_stat_statements を含む。データディレクトリは `./pgdata` |
| `backups`     | 定期ダンプ。既定は週次、60 日保持、出力先は `./pgdumps`                                        |
| `pgadmin`     | pgAdmin 4。既定ポート 5050                                                                     |
| `ml-pipeline` | コメントの構造化（OpenAI）と、ローカルの Ruri v3-70m による埋め込み                            |
| `scraper`     | NordVPN、Playwright、Chromium                                                                  |

```powershell
docker compose up -d db
docker compose up -d

docker compose run --rm ml-pipeline analyze-comments
docker compose run --rm ml-pipeline embed-comments
docker compose run --rm scraper
docker compose run --rm scraper bash
```

ローカル追加設定は二つ目の compose ファイルに置く。`docker compose -f docker-compose.yml -f <override> ...` である。

### 起動自動化

`installer/` のスクリプトが、NSSM のサービスとタスクスケジューラのジョブを登録する。

| スクリプト                | 役割                       |
| ------------------------- | -------------------------- |
| `installer/install.ps1`   | サービスとタスクを登録する |
| `installer/uninstall.ps1` | それらを外す               |
| `installer/status.ps1`    | 状態を表示する             |

#### Windows タスク

| タスク                       | 方式               | スケジュール                            |
| ---------------------------- | ------------------ | --------------------------------------- |
| admin-ui                     | NSSM サービス      | OS 起動時（常駐）                       |
| JVStable-RealtimeOncePrevDay | タスクスケジューラ | 毎日 1:00（前日対象）                   |
| JVStable-RealtimeOnce        | タスクスケジューラ | 毎日 3:00、19:30                        |
| JVStable-Morning             | タスクスケジューラ | 毎日 7:00                               |
| JVStable-Realtime            | タスクスケジューラ | 毎日 8:00（16:45 JST でポーリング終了） |
| JVStable-RealtimeOnceNextDay | タスクスケジューラ | 毎日 17:00、20:00、23:20（翌日対象）    |
| JVStable-Night               | タスクスケジューラ | 毎日 20:30                              |
| JVStable-Audit               | タスクスケジューラ | 毎日 21:30                              |

#### NAS タスク（Synology DSM）

| タスク           | スケジュール | コンテナ    |
| ---------------- | ------------ | ----------- |
| scraper          | 毎日 21:50   | scraper     |
| extract-comments | 毎日 22:20   | ml-pipeline |
| analyze-comments | 毎日 22:40   | ml-pipeline |
| embed-comments   | 毎日 23:00   | ml-pipeline |

詳細は [docs/operations/automation.md](docs/operations/automation.md) を参照する。

### マイグレーション

新規データベースは `schemas/init.sql` から `init-db` で作る。データが既にあるデータベースの変更は Alembic で行う。

```powershell
uv run alembic upgrade head
uv run alembic current
```

詳細は [docs/operations/migration.md](docs/operations/migration.md) を参照する。

### プロジェクト構成

```text
jvstable/
├── src/jvstable/
│   ├── cli/           # CLI コマンド
│   ├── core/          # ドメイン型、リトライ
│   ├── infra/         # DB、JV-Link クライアント、ダンプリーダー、ブリッジプロセス
│   ├── loaders/       # UPSERT とバッチ書き込み
│   ├── ml/            # コメント抽出、LLM 特徴量、埋め込み
│   ├── orchestration/ # フェーズ、進捗、バッファ、派生カラム、監査
│   ├── parsers/       # JV-Data パーサー
│   ├── scraping/      # Playwright スクレイパーと VPN
│   ├── admin_ui/      # 管理 UI（FastAPI、Jinja2、HTMX）
│   ├── api.py         # リアルタイム HTTP API
│   └── data_loader.py # load-data のオーケストレーション
├── jvlink-bridge/     # JV-Link COM 用の 32bit C# ブリッジ
├── schemas/           # init.sql、indexes.sql、views.sql、seeds/
├── alembic/           # 既存 DB 向けマイグレーション
├── installer/         # NSSM とタスクスケジューラのセットアップ
├── references/        # JV-Data 仕様（PDF、CSV、C# 構造体）
├── docs/              # 設計と運用（日本語）
├── tests/             # ユニットテストと結合テスト
├── docker/            # entrypoint.sh
├── Dockerfile.postgres
├── Dockerfile.ml-pipeline
├── Dockerfile.scraper
└── docker-compose.yml
```

### ドキュメント

#### 運用

| ドキュメント                                                       | 内容                      |
| ------------------------------------------------------------------ | ------------------------- |
| [docs/operations/setup.md](docs/operations/setup.md)               | 初回セットアップ          |
| [docs/operations/commands.md](docs/operations/commands.md)         | コマンドとフラグ          |
| [docs/operations/scenarios.md](docs/operations/scenarios.md)       | 初回ロード、日次、障害    |
| [docs/operations/automation.md](docs/operations/automation.md)     | NSSM とタスクスケジューラ |
| [docs/operations/docker.md](docs/operations/docker.md)             | Docker と PostgreSQL      |
| [docs/operations/backup.md](docs/operations/backup.md)             | バックアップとリストア    |
| [docs/operations/migration.md](docs/operations/migration.md)       | Alembic                   |
| [docs/operations/realtime.md](docs/operations/realtime.md)         | 開催当日コマンド          |
| [docs/operations/data-quality.md](docs/operations/data-quality.md) | 監査                      |

#### 設計

| ドキュメント                     | 内容                                           |
| -------------------------------- | ---------------------------------------------- |
| [docs/overview/](docs/overview/) | プロダクト、アーキテクチャ、データソース       |
| [docs/database/](docs/database/) | スキーマ、インデックス、ビュー、パーティション |
| [docs/etl/](docs/etl/)           | パイプラインと C# ブリッジ                     |
| [docs/scraping/](docs/scraping/) | スクレイピング                                 |
| [docs/admin-ui/](docs/admin-ui/) | 管理 UI                                        |

#### 開発

| ドキュメント                                                                 | 内容                     |
| ---------------------------------------------------------------------------- | ------------------------ |
| [docs/development/comment-analysis.md](docs/development/comment-analysis.md) | コメント特徴量と埋め込み |
| [docs/development/ml-features.md](docs/development/ml-features.md)           | 特徴量の定義             |
| [docs/development/testing.md](docs/development/testing.md)                   | テスト                   |
| [docs/reference/](docs/reference/)                                           | コード表と用語集         |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md)                                     | トラブルシューティング   |

### ライセンス

[MIT License](LICENSE)
