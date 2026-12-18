# FreeToGame Catalog Watch with n8n, Slack, Google Sheets and CSV

This repository contains an importable **n8n workflow** and a matching **GitHub Action** that run the [FreeToGame Catalog Scraper](https://apify.com/benthepythondev/freetogame-catalog-scraper) Apify Actor on a schedule. Each run normalizes the returned free-to-play PC and browser game rows, compares game IDs with a per-scope snapshot, reports new games plus optional updated and removed games, and sends a digest to Slack with optional Google Sheets rows and a CSV export. It is built for game sites and aggregators, newsletters and bots, catalogue and market researchers, fan dashboards and agencies tracking FreeToGame.com releases.

The workflow needs one Apify API token and n8n workflow static data. It needs no FreeToGame login, FreeToGame API key, database, LLM key or separate scraping code. The Actor reads the public FreeToGame API at `https://www.freetogame.com/api/games`, which answered HTTP 200 anonymously on 17 December 2026 and returned 419 games. FreeToGame's API docs say "100% Free Forever", "No Keys or Accounts required" and "Free for personal and commercial use", and require attribution with an active hyperlink.

## What is in this repository

- `workflows/freetogame-catalog-watch.json`: importable n8n workflow with sticky notes, a Set node for every watch setting, a daily schedule, a normalized game snapshot, new and optional updated or removed game detection, local filters, a Slack digest and Google Sheets append.
- `action.yml` and `scripts/run_freetogame_watch.py`: composite GitHub Action and standard-library Python CLI that run the same Actor, keep an optional JSON state file, write a JSON array of changed game rows, an optional CSV export and a plain-text digest.
- `examples/real-run.json`: five real game rows from the live Actor run on 17 December 2026 with input `{"platform": "all", "category": "", "maxResults": 5}`: `Overwatch` (id `540`, Shooter, PC (Windows), 2022-10-04, Activision Blizzard), `PUBG: BATTLEGROUNDS` (`516`, Shooter, KRAFTON, Inc.), `Enlisted` (`508`, Shooter, Gaijin Entertainment), `Neverness to Everness` (`642`, RPG, release 2026-04-29, Perfect World Entertainment) and `Fall Guys` (`523`, Battle Royale, Mediatonic).
- `examples/input-real-run.json`: the input used for the live run.
- `data/actor.json`: snapshot of the public Apify Store metadata and pricing events.
- `tests/`: offline tests for the workflow JSON, the Code node logic, the runner CLI, CSV output, filters, snapshot change detection and the published bundle.
- `docs/listing-research.md` and `docs/launch-plan.md`: listing research and launch notes.

## Quick start in n8n

1. Create an n8n **HTTP Request** credential of type **Header Auth**. Set the header name to `Authorization` and the value to `Bearer YOUR_APIFY_TOKEN` (the full header looks like `Authorization: Bearer YOUR_APIFY_TOKEN`). Never put a token in the workflow JSON.
2. In n8n, create a new workflow, choose **Import from File** and select `workflows/freetogame-catalog-watch.json`.
3. Open **Set watch settings** and edit the values. The defaults request `maxResults` 500 from the Actor for platform `all` with no category, leave the local filters empty, report new games only (`includeChanges` false) and leave the Slack webhook placeholder to replace.
4. Select your Header Auth credential on **Run FreeToGame Catalog Scraper**.
5. Replace the Slack webhook URL in **Set watch settings** and the Google Sheet ID on **Append to Google Sheets**. Disable either destination node if you only need one.
6. Click **Execute workflow** once to seed the snapshot, then activate **Daily schedule**. The first run reports every returned game as new. Later runs report only new games, or new, updated and removed games when `includeChanges` is true.

If the Actor returns no rows, or every returned game is already in the snapshot or is filtered out, the Code node returns no items and the Slack and Sheets nodes are skipped.

## Watch settings

| Setting | Default | What it does |
|---|---|---|
| `platform` | `all` | Platform filter sent to the Actor: `all`, `pc` or `browser`. On 17 December 2026 the public API returned 419 games for `all`, 357 for `pc` and 72 for `browser`. |
| `category` | empty | Optional FreeToGame tag sent to the Actor, such as `mmorpg`, `shooter`, `fantasy`, `moba`, `battle-royale` or `strategy`. Leave empty for all categories. |
| `maxResults` | `500` | Maximum games the Actor saves (1 to 1000). The full catalog held 419 games on 17 December 2026, so 500 covers it. Lower values return only the first rows in the API's default order, which is not sorted by release date. |
| `genreFilter` | empty | Comma-separated local include filter matched against the game `genre` field, case-insensitive, for example `mmorpg, strategy`. |
| `keywordFilter` | empty | Comma-separated local include filter matched against title, short description, publisher, developer and genre, case-insensitive. |
| `excludeKeyword` | empty | Comma-separated local exclude filter matched against the same fields. |
| `releaseAfter` | empty | Optional `YYYY-MM-DD` local filter keeping games released on or after that date. Games without a valid release date are dropped when this is set. |
| `includeChanges` | `false` | When false, only new game IDs are reported. When true, changed tracked fields and removed games are reported too. |
| `slackWebhookUrl` | placeholder | Slack incoming webhook used by **Send Slack digest**. |

The HTTP Request node sends `platform`, `maxResults` and `category` (only when non-empty) to the Actor input schema. `genreFilter`, `keywordFilter`, `excludeKeyword` and `releaseAfter` are applied in the Code node after the Actor returns rows.

## Output fields

Each changed game becomes one row with these fields:

| Field | Example from the live run |
|---|---|
| `game_id` | `540` |
| `title` | `Overwatch` |
| `thumbnail` | `https://www.freetogame.com/g/540/thumbnail.jpg` |
| `short_description` | `A hero-focused first-person team shooter from Blizzard Entertainment.` |
| `game_url` | `https://www.freetogame.com/open/overwatch` |
| `genre` | `Shooter` |
| `platform` | `PC (Windows)` |
| `publisher` | `Activision Blizzard` |
| `developer` | `Blizzard Entertainment` |
| `release_date` | `2022-10-04` |
| `profile_url` | `https://www.freetogame.com/overwatch` |
| `source` | `FreeToGame` |
| `scraped_at` | `2026-12-17T20:53:05.524089+00:00` |
| `change_type` | `new`, `updated` or `removed` |
| `changed_fields` | Comma-separated tracked fields that changed, empty for new and removed rows |
| `previous` | Old values for changed fields, `{}` for new and removed rows |
| `first_seen` | First run timestamp of the game in this watch scope |
| `last_seen` | Latest run timestamp that saw the game |
| `watch_key` | Snapshot scope for the run |

Tracked fields compared between runs: `title`, `genre`, `platform`, `publisher`, `developer`, `release_date`, `short_description`, `thumbnail`, `game_url` and `profile_url`.

## How change detection works

The Code node keeps a snapshot of every game it has seen in n8n workflow static data under `freeToGameCatalog`, keyed by watch scope and by FreeToGame game ID. The GitHub Action runner stores the same snapshots in a JSON file under `scopes`.

- **new:** the game ID is not in the current watch scope. The first run reports every returned game as new.
- **updated:** the game ID is in the snapshot and a tracked field differs. Reported only when `includeChanges` is true. The row carries `changed_fields` and `previous` values.
- **removed:** the game ID was in the same watch scope and is missing from a complete result. Reported only when `includeChanges` is true.
- **complete result:** a run is complete when it returned more than 0 games and fewer than `maxResults` rows. Capped runs and empty runs never report removals, and the snapshot keeps the missing game IDs.
- **filtered rows:** a game returned by the Actor but excluded by a local filter stays in the snapshot and is not reported as removed. Filtered rows are not written to Slack, Sheets or the changed-rows output.
- **watch scope changes:** the watch key combines `platform`, `category`, sorted local filters and `releaseAfter`. Changing any of them starts a new snapshot scope, so the old scope's games are not reported as removed.
- **updates while includeChanges is false:** tracked fields in the snapshot still refresh, so switching `includeChanges` on later compares against the latest seen values.

## Why the default maxResults is 500

On 17 December 2026 the public FreeToGame API returned 419 games for `platform=all`. The API's default order is not sorted by release date: for example, game `642` (release `2026-04-29`) sat at position 4 while several 2001 to 2003 releases sat at the end. A monitor that fetched only the first 3 or 50 rows would miss new games that appear deeper in the response, so the workflow default requests 500 rows to cover the full catalogue. Narrow `platform` or `category` if you want fewer billed rows, or lower `maxResults` when you accept that only the first rows are watched.

## CSV output and GitHub Action

`action.yml` wraps `scripts/run_freetogame_watch.py` with the same settings as the workflow. Pin the release tag `v1.0.0`:

```yaml
name: FreeToGame catalog watch

on:
  schedule:
    - cron: "0 8 * * *"
  workflow_dispatch:

permissions:
  contents: write

jobs:
  freetogame-catalog:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: benthepythondev00/freetogame-catalog-scraper-n8n-workflow@v1.0.0
        with:
          apify_token: ${{ secrets.APIFY_TOKEN }}
          platform: all
          category: ""
          max_results: "500"
          genre_filter: ""
          keyword_filter: ""
          exclude_keyword: ""
          release_after: ""
          include_changes: "false"
          state_file: freetogame-catalog-state.json
          output_path: freetogame-catalog.json
          csv_path: freetogame-catalog.csv
      - name: Save the catalog state and output
        run: |
          git config user.name github-actions
          git config user.email github-actions@users.noreply.github.com
          git add freetogame-catalog-state.json freetogame-catalog.json freetogame-catalog.csv
          git commit -m "chore: update FreeToGame catalog snapshot" || true
          git push
```

The Action writes the JSON array to `output_path`, writes the CSV to `csv_path`, updates `state_file` with per-scope snapshots and exposes outputs: `count`, `new_count`, `updated_count`, `removed_count`, `digest`, `output_path` and `csv_path`. Use the digest in a Slack or email step.

Run the same runner locally with Python 3.9 or newer:

```bash
APIFY_TOKEN=your_token python3 scripts/run_freetogame_watch.py \
  --max-results 500 \
  --platform all \
  --category "" \
  --genre-filter "mmorpg, strategy" \
  --keyword-filter "fantasy" \
  --exclude-keyword "mobile" \
  --release-after 2026-01-01 \
  --include-changes \
  --state-file freetogame-catalog-state.json \
  --output freetogame-catalog.json \
  --csv freetogame-catalog.csv
```

Add `--dry-run` to print the Actor input, filters and watch key without making a request. Use `--probe` to add the `X-IE-Probe: 1` header on live QA calls.

## Cost

The workflow, Action and runner code are MIT licensed and free. Apify bills the Actor separately under pay-per-event pricing. Every run charges a start event plus the per-result event for each game the Actor saves to its dataset.

As of 17 December 2026:

- The Apify Store page listed the Actor from `$1.20` per 1,000 results.
- Free plan event prices were `$0.00005` per run start (`apify-actor-start`) and `$0.0015` per saved game (`apify-default-dataset-item`), about `$1.50` per 1,000 results plus the start event. Higher Apify plans carry lower per-result event prices: Bronze `$0.00135`, Silver `$0.001275` and Gold `$0.0012`.
- A full-catalog run on 17 December 2026 returned 419 games, so it cost about `$0.63` on the Free plan (`419` times `$0.0015` plus the start event).
- The live 5-game example run cost about `$0.008` on the Free plan.
- Local filters run after the Actor saved the rows, so they do not reduce the event charge. Keep `maxResults` small or narrow `platform` and `category` to lower the number of billed rows.

Check the [Actor page](https://apify.com/benthepythondev/freetogame-catalog-scraper) for current rates before your first paid run.

## Data source and attribution

The Actor reads the public FreeToGame API at `https://www.freetogame.com/api/games`. The [FreeToGame API documentation](https://www.freetogame.com/api-doc) lists the `/games` endpoint with optional `category`, `platform` and `sort-by` parameters and describes the data as "100% Free Forever", "Free for personal and commercial use" and available without keys or accounts. Its terms row states: "Free for personal and commercial use; attribution to FreeToGame required with an active hyperlink." Its rate limit row asks callers to "avoid doing more than 10 requests per second". FreeToGame's separate [Terms of Use](https://www.freetogame.com/terms-of-use) page is linked from the site footer.

The Actor sends one catalog request per run with retries for transient errors, which stays far below the 10 requests per second guidance. This repository wraps the already-listed Apify Actor and adds no new scraping code. Output rows keep `game_id`, `game_url`, `profile_url` and `source`, and every digest includes an active link to FreeToGame and to the Actor page. Preserve those fields and links when you publish or share rows. This repository is an independent automation package and is not affiliated with or endorsed by FreeToGame or Digiwalls Media.

The fields are catalogue metadata only: game ID, title, thumbnail URL, short description, game and profile links, genre, platform, publisher, developer and release date. The workflow does not collect player accounts, emails or other personal data.

## Compared with other n8n and Apify options

| Option | What it offers | How this repository differs |
|---|---|---|
| [FreeToGame Free Games Catalog Scraper](https://apify.com/parseforge/freetogame-scraper) | Flat FreeToGame rows with `platform`, `category`, `sortBy` and `maxItems`; Store page from `$7.50` per 1,000 results (`$0.0085` per result on Free); 2 total users, 0 monthly users; no ratings. Its page says it "adds platform and sort filters and a higher item limit" compared with the FreeToGame Catalog Scraper. | Wraps our `$1.20` per 1,000 Store-page Actor (`$0.0015` per saved game on Free) and adds the monitoring layer: per-scope snapshots, new and optional updated or removed game alerts, local filters, Slack digest, Google Sheets rows, CSV export, n8n workflow and GitHub Action. We do not expose a sort filter. |
| [Free-to-Play Games Scraper (FreeToGame)](https://apify.com/hipersoft/freetogame-scraper) | Platform, category, sort order and max games (`0` = no limit); from `$0.00015` per game scraped (`$0.15` per 1,000); 2 total users, 1 monthly user; no ratings. | Cheaper per raw row, but ships no cross-run state, alerts, workflow or delivery layer. Ours costs more per row and includes the scheduled monitor with Slack, Sheets, CSV and GitHub Action delivery. |
| [FreeToGame Free PC and Web Games Catalog Radar](https://apify.com/adaptive_nightmare/freetogame-games-radar) | Platform, category, `sortBy` default `release-date` and `maxGames` 50; `$0.80` per 1,000 results; 2 total users, 1 monthly user; no ratings. | Cheaper per raw row and adds sorting; ships no snapshot, change alerts, n8n workflow, Slack/Sheets delivery or GitHub Action. |
| [Free To Game Scraper - No Login, $3/1k](https://apify.com/velvety_bedbug/free-to-game-scraper) | Genre and platform filters, `maxItems` default 10; from `$3.00` per 1,000 results plus a `$0.005` start event; 2 total users, 1 monthly user; no ratings. | Ours is lower per row on the Free plan (`$1.50` per 1,000 plus a `$0.00005` start) and adds monitoring, local keyword and release date filters and delivery. |
| [Freetogame Scraper](https://apify.com/kawsar/freetogame-scraper) | List, game and tags modes, `gameIds`, `sortBy`, request delays and a 1,000 hard cap; from `$2.99` per 1,000 results (`$0.00599` per result on Free); 2 total users, 1 monthly user; no ratings. | Ours lacks game detail and tag modes, costs less per row on the Free plan and ships the scheduled monitor with snapshots and Slack, Sheets, CSV and GitHub Action output. |
| [Epic Games Store Scraper: Free Games & Product Data](https://apify.com/recordsdata/epic-games-store-scraper) | Epic Games Store free game giveaways with promo dates and prices; `$0.01` per free-game record on Free; 2 total users, 1 monthly user; no ratings. | Covers Epic Games Store giveaways, not the FreeToGame catalogue, and ships no n8n workflow or GitHub Action. |
| [n8n template 4701](https://n8n.io/workflows/4701-notify-on-discord-about-new-epic-games-free-game-releases/) | Notify on Discord about new Epic Games free game releases; free template created 2025-06-05, 3,882 views in the n8n API on 17 December 2026. | Watches Epic Games Store HTML changes and posts to Discord. Ours watches the FreeToGame catalogue with deterministic snapshots, optional updated and removed alerts, Slack, Google Sheets, CSV and a GitHub Action, and needs no HTML change watcher. |

## FAQ

**How do I monitor new FreeToGame games in n8n?** Import `workflows/freetogame-catalog-watch.json`, add an Apify token in a Header Auth credential, keep `maxResults` at 500 (or narrow `platform` and `category`) in **Set watch settings**, and activate **Daily schedule**. The workflow stores game IDs per watch scope and reports unseen games to Slack and Google Sheets.

**Is there an n8n workflow for FreeToGame?** Yes. This repository ships an importable n8n workflow and a GitHub Action that run the FreeToGame Catalog Scraper Actor, keep a game ID snapshot, filter rows and deliver a digest. No FreeToGame n8n template or workflow repository was found on 17 December 2026.

**Can I filter FreeToGame games by platform, category, genre, keyword or release date?** Yes. `platform`, `category` and `maxResults` are sent to the Actor. `genreFilter`, `keywordFilter`, `excludeKeyword` and `releaseAfter` run locally in the Code node and the runner.

**Why does the workflow request 500 rows by default?** The public API returned 419 games on 17 December 2026 and its default order is not sorted by release date. Requesting 500 rows covers the full catalogue so new releases are not missed wherever they sit in the response.

**Can I track updated or removed games?** Yes. Set `includeChanges` to true (or pass `--include-changes`). Updated rows carry `changed_fields` and `previous` values. Removed rows are reported only when the run returned more than 0 and fewer than `maxResults` rows.

**Can I run the FreeToGame scraper from GitHub Actions and export CSV?** Yes. The composite Action in `action.yml` wraps the standard-library runner, keeps a JSON state file, writes the changed rows to JSON and an optional CSV, and exposes `count`, `new_count`, `updated_count`, `removed_count`, `digest`, `output_path` and `csv_path` outputs.

**How much does the FreeToGame Catalog Scraper cost per run?** The workflow and Action code are free. Apify bills pay-per-event pricing: on 17 December 2026 the Store page listed the Actor from `$1.20` per 1,000 results and the Free plan prices were `$0.00005` per run start and `$0.0015` per saved game. A full 419-game run cost about `$0.63` on the Free plan; a 5-game example cost about `$0.008`.

**Does the FreeToGame workflow need a FreeToGame login or API key?** No. The Actor reads the public FreeToGame API without a FreeToGame account, token or cookie. You need an Apify API token to run the Actor.

**Why did my run return no rows?** The filters may be too narrow, every returned game may already be in the snapshot, or the upstream API may be temporarily unavailable. Check the Actor log, widen one filter at a time, and set `includeChanges` false or point at a fresh state file to see all matching rows.

**Do I need to attribute FreeToGame?** Yes. FreeToGame's API docs require attribution with an active hyperlink for personal and commercial use. The workflow digests include a link to FreeToGame and the rows keep `game_url`, `profile_url` and `source`.

**Why did my n8n run skip Slack and Google Sheets?** The Code node returns no items when no new or changed game matches, which ends the branch before the delivery nodes. That is expected on quiet days.
