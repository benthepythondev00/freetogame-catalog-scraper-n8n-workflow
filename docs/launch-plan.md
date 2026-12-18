# Launch week: FreeToGame Catalog Watch with n8n, Slack, Google Sheets and CSV (github)

Date: 2026-12-17

## Day 1

- Engine job publishes `benthepythondev00/freetogame-catalog-scraper-n8n-workflow`, pushes the verified bundle, creates the `v1.0.0` release for the GitHub Action, reads back the raw README, workflow JSON, `action.yml`, runner, examples, docs and `llms.txt`, and records the asset through `ecosystem_dist.record_asset` and `organic.record_route`.
- Engine job adds repository topics for `n8n`, `n8n-workflow`, `freetogame`, `free-to-play-games`, `game-catalog`, `game-data`, `apify`, `github-actions`, `workflow-automation` and `game-monitoring`.

## Day 2-3

- Engine job reads GitHub repository traffic (views, clones), stars, forks and release downloads for `freetogame-catalog-scraper-n8n-workflow`.
- Draft for Ben only: one short factual reply in an n8n community forum or game developer thread where someone asks for FreeToGame monitoring, a free-game release feed or an n8n game catalogue workflow, disclosing authorship and linking the repository. No unsolicited posts and no n8n template submission, since Ben skipped n8n template submissions on 2026-10-06.
- Engine job watches Apify Actor runs for `freetogame-catalog-scraper` and refreshes the real-run example and README run date after later successful runs.
- Engine job checks the FreeToGame API docs and terms pages for changes to attribution rules, rate limits or endpoint fields.

## Day 4-7

- Engine job compares the Apify Actor run count for `freetogame-catalog-scraper` with the day 1 baseline (137 total runs before the live example run, 138 after; 29 successful runs in the last 30 days, 2 total users, 1 monthly user, 0 reviews, last run on 2026-12-15) to check for referral runs.
- Engine job refreshes `data/actor.json` if Apify pricing or metadata drifts.
- Engine job answers any GitHub issue with setup problems and fixes the workflow JSON, runner, CSV output or snapshot logic if a real import error is reported.

## Measure

- GitHub repository views: at least 50 by day 7
- GitHub clones and release downloads: at least 10 by day 7
- New Apify runs for `freetogame-catalog-scraper`: at least 1 attributable to the repository by day 7
- Workflow import or CLI failures reported: 0 unresolved by day 7
