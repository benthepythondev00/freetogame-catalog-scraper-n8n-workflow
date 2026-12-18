#!/usr/bin/env python3
"""Offline tests for the FreeToGame Catalog Watch n8n workflow, GitHub Action runner and bundle."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW_PATH = ROOT / "workflows" / "freetogame-catalog-watch.json"
ACTOR_URL = "https://apify.com/benthepythondev/freetogame-catalog-scraper"
RUNNER_PATH = ROOT / "scripts" / "run_freetogame_watch.py"
PROHIBITED = (
    "github.io",
    "stripe.com",
    "gumroad.com",
    "rapidapi.com",
    "paypal.com",
    "lemonsqueezy",
    "apify_api_",
)


def load_runner():
    spec = importlib.util.spec_from_file_location("run_freetogame_watch", RUNNER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def sample_game(game_id=700, title="Aether Rift", **overrides):
    row = {
        "game_id": game_id,
        "title": title,
        "thumbnail": f"https://www.freetogame.com/g/{game_id}/thumbnail.jpg",
        "short_description": "A fantasy MMORPG from Lumen Forge.",
        "game_url": f"https://www.freetogame.com/open/{game_id}",
        "genre": "MMORPG",
        "platform": "PC (Windows)",
        "publisher": "Lumen Forge",
        "developer": "Lumen Forge",
        "release_date": "2026-11-20",
        "profile_url": f"https://www.freetogame.com/game-{game_id}",
        "source": "FreeToGame",
        "scraped_at": "2026-12-17T20:53:05.524089+00:00",
    }
    row.update(overrides)
    return row


class WorkflowBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}
        cls.runner = load_runner()

    def test_workflow_shape(self):
        self.assertEqual(
            self.workflow["name"],
            "Watch FreeToGame new releases and catalog changes with Slack and Google Sheets",
        )
        self.assertFalse(self.workflow["active"])
        self.assertEqual(self.workflow["settings"]["executionOrder"], "v1")
        self.assertEqual(self.workflow["versionId"], "freetogame-catalog-watch-v1")
        expected = {
            "Daily schedule",
            "Set watch settings",
            "Run FreeToGame Catalog Scraper",
            "Filter games, detect changes and build digest",
            "Send Slack digest",
            "Split game rows",
            "Append to Google Sheets",
        }
        self.assertTrue(expected.issubset(self.nodes))
        self.assertEqual(
            self.workflow["connections"]["Daily schedule"]["main"][0][0]["node"],
            "Set watch settings",
        )
        self.assertEqual(
            self.workflow["connections"]["Set watch settings"]["main"][0][0]["node"],
            "Run FreeToGame Catalog Scraper",
        )
        self.assertEqual(
            self.workflow["connections"]["Run FreeToGame Catalog Scraper"]["main"][0][0]["node"],
            "Filter games, detect changes and build digest",
        )
        targets = [
            row["node"]
            for row in self.workflow["connections"]["Filter games, detect changes and build digest"]["main"][0]
        ]
        self.assertEqual(targets, ["Send Slack digest", "Split game rows"])
        self.assertEqual(
            self.workflow["connections"]["Split game rows"]["main"][0][0]["node"],
            "Append to Google Sheets",
        )

    def test_notes_and_no_embedded_credentials(self):
        notes = [node for node in self.workflow["nodes"] if node["type"] == "n8n-nodes-base.stickyNote"]
        self.assertGreaterEqual(len(notes), 4)
        all_text = json.dumps(self.workflow)
        self.assertIn(ACTOR_URL, all_text)
        self.assertNotIn('"credentials"', all_text)
        self.assertNotIn("apify_api_", all_text)
        self.assertIn("Authorization: Bearer YOUR_APIFY_TOKEN", all_text)
        self.assertIn("freeToGameCatalog", all_text)
        self.assertIn("freetogame.com", all_text)
        self.assertIn("$1.20 per 1,000 results", all_text)
        for node in self.workflow["nodes"]:
            self.assertIn("position", node)
            self.assertIn("typeVersion", node)

    def test_set_node_matches_defaults(self):
        assignments = {
            row["name"]: row
            for row in self.nodes["Set watch settings"]["parameters"]["assignments"]["assignments"]
        }
        expected = {
            "platform": "string",
            "category": "string",
            "maxResults": "number",
            "genreFilter": "string",
            "keywordFilter": "string",
            "excludeKeyword": "string",
            "releaseAfter": "string",
            "includeChanges": "boolean",
            "slackWebhookUrl": "string",
        }
        for name, value_type in expected.items():
            self.assertIn(name, assignments)
            self.assertEqual(assignments[name]["type"], value_type)
        self.assertEqual(assignments["platform"]["value"], "all")
        self.assertEqual(assignments["category"]["value"], "")
        self.assertEqual(assignments["maxResults"]["value"], 500)
        self.assertEqual(assignments["genreFilter"]["value"], "")
        self.assertEqual(assignments["keywordFilter"]["value"], "")
        self.assertEqual(assignments["excludeKeyword"]["value"], "")
        self.assertEqual(assignments["releaseAfter"]["value"], "")
        self.assertEqual(assignments["includeChanges"]["value"], False)

    def test_http_node_maps_inputs_to_actor(self):
        params = self.nodes["Run FreeToGame Catalog Scraper"]["parameters"]
        self.assertEqual(
            params["url"],
            "https://api.apify.com/v2/acts/benthepythondev~freetogame-catalog-scraper/run-sync-get-dataset-items",
        )
        self.assertEqual(params["method"], "POST")
        self.assertEqual(params["authentication"], "genericCredentialType")
        self.assertEqual(params["genericAuthType"], "httpHeaderAuth")
        body = params["body"]
        self.assertTrue(body.startswith("={{ JSON.stringify("))
        for field in ("platform", "category", "maxResults"):
            self.assertIn(field, body)

    def test_http_body_expression(self):
        body = self.nodes["Run FreeToGame Catalog Scraper"]["parameters"]["body"]
        expression = body[3:-3]
        cases = [
            (
                {"platform": "all", "category": "", "maxResults": 500},
                {"platform": "all", "maxResults": 500},
            ),
            (
                {"platform": "PC", "category": " mmorpg ", "maxResults": 10},
                {"platform": "pc", "maxResults": 10, "category": "mmorpg"},
            ),
            (
                {"platform": "browser", "category": "", "maxResults": 0},
                {"platform": "browser", "maxResults": 1},
            ),
            (
                {"platform": "console", "category": "", "maxResults": 5000},
                {"platform": "all", "maxResults": 1000},
            ),
            (
                {"platform": "", "category": "battle-royale"},
                {"platform": "all", "maxResults": 500, "category": "battle-royale"},
            ),
        ]
        script = (
            "const expr = process.argv[1];"
            "const cases = JSON.parse(process.argv[2]);"
            "const fn = new Function('$json', 'return (' + expr + ')');"
            "console.log(JSON.stringify(cases.map((c) => JSON.parse(fn(c[0])))));"
        )
        proc = subprocess.run(
            ["node", "-e", script, expression, json.dumps(cases)],
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(json.loads(proc.stdout), [case[1] for case in cases])

    def test_code_node_harness(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "workflow_code_harness.mjs")],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertIn("all checks passed", proc.stdout)

    def test_runner_build_input(self):
        self.assertEqual(
            self.runner.build_input(),
            {"platform": "all", "maxResults": 500},
        )
        self.assertEqual(
            self.runner.build_input(max_results=25, platform="PC", category=" mmorpg "),
            {"platform": "pc", "maxResults": 25, "category": "mmorpg"},
        )
        self.assertEqual(
            self.runner.build_input(max_results=1, platform="browser", category="battle-royale"),
            {"platform": "browser", "maxResults": 1, "category": "battle-royale"},
        )
        for bad in (
            {"platform": "console"},
            {"max_results": 0},
            {"max_results": 1001},
            {"max_results": True},
            {"max_results": "abc"},
            {"category": "bad/tag"},
            {"category": "x" * 81},
        ):
            with self.assertRaises(ValueError):
                self.runner.build_input(**bad)

    def test_runner_filters_and_watch_key(self):
        filters = self.runner.build_filters(
            genre_filter="MMORPG, strategy",
            keyword_filter="blizzard, Lumen",
            exclude_keyword="iron",
            release_after="2026-01-01",
        )
        self.assertEqual(
            filters,
            {
                "genre_filter": "MMORPG, strategy",
                "keyword_filter": "blizzard, Lumen",
                "exclude_keyword": "iron",
                "release_after": "2026-01-01",
            },
        )
        payload = self.runner.build_input(max_results=50, platform="PC", category="MMORPG")
        key = self.runner.watch_key(payload, filters)
        self.assertEqual(
            key,
            "platform:pc|category:mmorpg|genre:mmorpg,strategy|kw:blizzard,lumen|ex:iron|after:2026-01-01",
        )
        scope = self.runner.build_scope(payload, filters, include_changes=True)
        self.assertEqual(
            scope,
            "platform pc | category MMORPG | genre MMORPG, strategy | keywords blizzard, Lumen | "
            "exclude iron | released on or after 2026-01-01 | updates and removals included",
        )
        row = sample_game()
        self.assertTrue(self.runner.matches_filters(row, filters))
        self.assertFalse(
            self.runner.matches_filters(row, self.runner.build_filters(genre_filter="shooter"))
        )
        self.assertFalse(
            self.runner.matches_filters(row, self.runner.build_filters(keyword_filter="puzzle"))
        )
        self.assertFalse(
            self.runner.matches_filters(row, self.runner.build_filters(exclude_keyword="lumen"))
        )
        self.assertTrue(
            self.runner.matches_filters(row, self.runner.build_filters(keyword_filter="LUMEN"))
        )
        self.assertTrue(
            self.runner.matches_filters(row, self.runner.build_filters(release_after="2026-11-20"))
        )
        self.assertFalse(
            self.runner.matches_filters(row, self.runner.build_filters(release_after="2026-11-21"))
        )
        self.assertFalse(
            self.runner.matches_filters(
                sample_game(release_date=""),
                self.runner.build_filters(release_after="2026-01-01"),
            )
        )
        for bad in (
            {"release_after": "2026/01/01"},
            {"release_after": "2026-02-30"},
            {"keyword_filter": ",".join(f"term{i}" for i in range(21))},
            {"genre_filter": "x" * 81},
        ):
            with self.assertRaises(ValueError):
                self.runner.build_filters(**bad)

    def test_runner_parse_and_change_detection(self):
        response = [
            sample_game(700, genre=" MMORPG"),
            sample_game(700),
            sample_game("701", "Browser Brawl", genre="Fighting", platform="Web Browser", short_description="Quick browser fighting game.", publisher="Pixel Yard", developer="Pixel Yard", release_date="2025-06-01"),
            {"status": "no_results"},
            {"game_id": 702},
            {"title": "Missing ID"},
            "not a row",
        ]
        rows = self.runner.normalize_rows(response)
        self.assertEqual([row["game_id"] for row in rows], [700, 701])
        self.assertEqual(rows[0]["genre"], "MMORPG")
        self.assertEqual(rows[1]["game_id"], 701)
        self.assertEqual(rows[1]["source"], "FreeToGame")

        changed, snapshot = self.runner.apply_snapshot(
            rows,
            {},
            watch="scope-test",
            now_iso="2026-12-17T00:00:00+00:00",
        )
        self.assertEqual([row["change_type"] for row in changed], ["new", "new"])
        self.assertEqual(changed[0]["first_seen"], "2026-12-17T00:00:00+00:00")
        self.assertEqual(changed[0]["watch_key"], "scope-test")
        self.assertEqual(changed[0]["previous"], {})
        self.assertEqual(changed[0]["changed_fields"], "")
        self.assertIn("700", snapshot)
        self.assertIn("701", snapshot)

        updated_rows = [
            sample_game(700, short_description="Updated description.", genre="ARPG"),
        ]
        changed, snapshot2 = self.runner.apply_snapshot(
            updated_rows,
            snapshot,
            include_changes=True,
            complete=True,
            watch="scope-test",
            now_iso="2026-12-18T00:00:00+00:00",
        )
        self.assertEqual(len(changed), 2)
        by_type = {row["change_type"]: row for row in changed}
        self.assertEqual(by_type["updated"]["changed_fields"], "genre,short_description")
        self.assertEqual(by_type["updated"]["previous"]["genre"], "MMORPG")
        self.assertEqual(by_type["updated"]["previous"]["short_description"], "A fantasy MMORPG from Lumen Forge.")
        self.assertEqual(by_type["updated"]["first_seen"], "2026-12-17T00:00:00+00:00")
        self.assertEqual(by_type["removed"]["game_id"], 701)
        self.assertNotIn("701", snapshot2)

        # Capped runs never report removals and keep missing games in the snapshot.
        changed, snapshot3 = self.runner.apply_snapshot(
            updated_rows,
            snapshot,
            include_changes=True,
            complete=False,
            watch="scope-test",
            now_iso="2026-12-18T00:00:00+00:00",
        )
        self.assertEqual([row["change_type"] for row in changed], ["updated"])
        self.assertIn("701", snapshot3)

        # Without include_changes updates are not reported, but the snapshot field still refreshes.
        changed, snapshot4 = self.runner.apply_snapshot(
            updated_rows,
            snapshot,
            include_changes=False,
            complete=True,
            watch="scope-test",
            now_iso="2026-12-18T00:00:00+00:00",
        )
        self.assertEqual(changed, [])
        self.assertEqual(snapshot4["700"]["short_description"], "Updated description.")
        self.assertNotIn("701", snapshot4)

        ordered = self.runner.sort_rows(
            [
                {**changed_rows_fixture("removed", "Alpha", 3)},
                {**changed_rows_fixture("updated", "Beta", 2)},
                {**changed_rows_fixture("new", "Gamma", 1)},
                {**changed_rows_fixture("new", "Delta", 4)},
            ]
        )
        self.assertEqual(
            [(row["change_type"], row["title"]) for row in ordered],
            [("new", "Delta"), ("new", "Gamma"), ("updated", "Beta"), ("removed", "Alpha")],
        )

        digest = self.runner.format_digest(ordered, "platform all")
        self.assertIn("FreeToGame catalog watch: 2 new, 1 updated, 1 removed games", digest)
        self.assertIn("Scope: platform all", digest)
        self.assertIn("New games:", digest)
        self.assertIn("Updated games:", digest)
        self.assertIn("Removed games:", digest)
        self.assertIn("Source: FreeToGame (https://www.freetogame.com/)", digest)
        self.assertIn(ACTOR_URL, digest)
        empty_digest = self.runner.format_digest([], "")
        self.assertIn("No new or changed games matched this run.", empty_digest)

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = pathlib.Path(tmp) / "games.csv"
            self.runner.write_csv(str(csv_path), [changed_rows_fixture("new", "Gamma", 1)])
            text = csv_path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("game_id,title,genre,platform,publisher,developer,release_date,game_url,profile_url,change_type,first_seen,last_seen"))
            self.assertIn("1,Gamma", text)

    def test_cli_dry_run(self):
        proc = subprocess.run(
            [
                sys.executable, str(RUNNER_PATH), "--dry-run",
                "--max-results", "50", "--platform", "pc", "--category", "shooter",
                "--genre-filter", "Shooter, Action", "--keyword-filter", "battle",
                "--exclude-keyword", "mobile", "--release-after", "2026-01-01",
                "--include-changes", "--state-file", "freetogame-catalog-state.json",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["input"], {"platform": "pc", "maxResults": 50, "category": "shooter"})
        self.assertEqual(
            data["filters"],
            {
                "genre_filter": "Shooter, Action",
                "keyword_filter": "battle",
                "exclude_keyword": "mobile",
                "release_after": "2026-01-01",
                "include_changes": True,
            },
        )
        self.assertEqual(
            data["watch_key"],
            "platform:pc|category:shooter|genre:action,shooter|kw:battle|ex:mobile|after:2026-01-01",
        )
        self.assertIn("run-sync-get-dataset-items", data["endpoint"])
        for bad_args in (
            ["--dry-run", "--max-results", "0"],
            ["--dry-run", "--platform", "console"],
            ["--dry-run", "--release-after", "2026/01/01"],
        ):
            invalid = subprocess.run(
                [sys.executable, str(RUNNER_PATH)] + bad_args,
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(invalid.returncode, 2)
            self.assertIn("Invalid input", invalid.stderr)

    def _serve(self, handler_cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def test_cli_against_mock_apify_endpoint(self):
        captured = {}
        rows = [
            sample_game(700, "Aether Rift"),
            sample_game(701, "Browser Brawl", genre="Fighting", platform="Web Browser", short_description="Quick browser fighting game.", publisher="Pixel Yard", developer="Pixel Yard", release_date="2025-06-01"),
        ]

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                captured["path"] = self.path
                captured["auth"] = self.headers.get("Authorization")
                captured["probe"] = self.headers.get("X-IE-Probe")
                captured["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                payload = json.dumps(rows).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = self._serve(Handler)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = pathlib.Path(tmp)
                out_path = tmp_path / "games.json"
                csv_path = tmp_path / "games.csv"
                state_path = tmp_path / "state.json"
                gh_path = tmp_path / "github-output.txt"
                env = {k: v for k, v in os.environ.items() if k not in ("APIFY_TOKEN", "FREETOGAME_APIFY_TOKEN")}
                args = [
                    sys.executable, str(RUNNER_PATH),
                    "--token", "test-token",
                    "--endpoint", f"http://127.0.0.1:{server.server_port}/run-sync-get-dataset-items",
                    "--max-results", "50",
                    "--platform", "pc",
                    "--category", "mmorpg",
                    "--genre-filter", "mmorpg",
                    "--keyword-filter", "aether",
                    "--release-after", "2026-01-01",
                    "--state-file", str(state_path),
                    "--output", str(out_path),
                    "--csv", str(csv_path),
                    "--probe",
                ]
                proc = subprocess.run(
                    args + ["--github-output", str(gh_path)],
                    cwd=ROOT,
                    text=True,
                    capture_output=True,
                    timeout=60,
                    env=env,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(captured["auth"], "Bearer test-token")
                self.assertEqual(captured["probe"], "1")
                self.assertIn("timeout=300", captured["path"])
                self.assertEqual(captured["body"], {"platform": "pc", "maxResults": 50, "category": "mmorpg"})
                written = json.loads(out_path.read_text(encoding="utf-8"))
                self.assertEqual(len(written), 1)
                self.assertEqual(written[0]["game_id"], 700)
                self.assertEqual(written[0]["change_type"], "new")
                self.assertIn("700,Aether Rift", csv_path.read_text(encoding="utf-8"))
                state = json.loads(state_path.read_text(encoding="utf-8"))
                scope_key = "platform:pc|category:mmorpg|genre:mmorpg|kw:aether|ex:|after:2026-01-01"
                self.assertIn("700", state["scopes"][scope_key])
                self.assertIn("701", state["scopes"][scope_key])
                gh_text = gh_path.read_text(encoding="utf-8")
                self.assertIn("count=1", gh_text)
                self.assertIn("new_count=1", gh_text)
                self.assertIn("output_path=", gh_text)
                self.assertIn("csv_path=", gh_text)
                self.assertIn("FREETOGAME_EOF", gh_text)

                # Second run with the same rows reports no changes.
                second_out = tmp_path / "games-2.json"
                second_args = [
                    arg if arg != str(out_path) else str(second_out)
                    for arg in args
                ]
                proc = subprocess.run(
                    second_args,
                    cwd=ROOT,
                    text=True,
                    capture_output=True,
                    timeout=60,
                    env=env,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(second_out.read_text(encoding="utf-8")), [])

                # A complete run that drops game 700 reports it as removed when changes are included.
                rows[:] = [rows[1]]
                third_out = tmp_path / "games-3.json"
                third_gh = tmp_path / "github-output-3.txt"
                third_args = [
                    arg if arg != str(out_path) else str(third_out)
                    for arg in args
                ] + ["--include-changes", "--github-output", str(third_gh)]
                proc = subprocess.run(
                    third_args,
                    cwd=ROOT,
                    text=True,
                    capture_output=True,
                    timeout=60,
                    env=env,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                third = json.loads(third_out.read_text(encoding="utf-8"))
                self.assertEqual(len(third), 1)
                self.assertEqual(third[0]["game_id"], 700)
                self.assertEqual(third[0]["change_type"], "removed")
                self.assertIn("removed_count=1", third_gh.read_text(encoding="utf-8"))
        finally:
            server.shutdown()
            server.server_close()

    def test_cli_reports_http_failure(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = b'{"error":{"message":"actor failed"}}'
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = self._serve(Handler)
        try:
            proc = subprocess.run(
                [
                    sys.executable, str(RUNNER_PATH),
                    "--token", "test-token",
                    "--endpoint", f"http://127.0.0.1:{server.server_port}/run-sync-get-dataset-items",
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("HTTP 500", proc.stderr)
        finally:
            server.shutdown()
            server.server_close()

    def test_cli_requires_token(self):
        env = {k: v for k, v in os.environ.items() if k not in ("APIFY_TOKEN", "FREETOGAME_APIFY_TOKEN")}
        proc = subprocess.run(
            [sys.executable, str(RUNNER_PATH)],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=60,
            env=env,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Set APIFY_TOKEN or pass --token", proc.stderr)

    def test_committed_real_run_and_snapshot(self):
        rows = json.loads((ROOT / "examples" / "real-run.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 5)
        required = {
            "game_id", "title", "thumbnail", "short_description", "game_url",
            "genre", "platform", "publisher", "developer", "release_date",
            "profile_url", "source", "scraped_at",
        }
        for row in rows:
            self.assertTrue(required.issubset(row), required - set(row))
            self.assertNotEqual(row.get("status"), "no_results")
        titles = {row["title"] for row in rows}
        self.assertIn("Overwatch", titles)
        self.assertIn("PUBG: BATTLEGROUNDS", titles)
        self.assertIn("Neverness to Everness", titles)
        input_data = json.loads((ROOT / "examples" / "input-real-run.json").read_text(encoding="utf-8"))
        self.assertEqual(input_data, {"platform": "all", "category": "", "maxResults": 5})
        snapshot = json.loads((ROOT / "data" / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot["actor"], "benthepythondev/freetogame-catalog-scraper")
        self.assertEqual(snapshot["actor_id"], "mT96Db7zbBYbc0FFK")
        self.assertEqual(snapshot["store_url"], ACTOR_URL)
        prices = {event["event"]: event["price_usd"] for event in snapshot["pricing_events"]}
        self.assertIn("apify-default-dataset-item", prices)
        self.assertEqual(prices["apify-default-dataset-item"], 0.0015)
        self.assertEqual(prices["apify-actor-start"], 5e-05)

    def test_docs_and_metadata(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("n8n", readme)
        self.assertIn(ACTOR_URL, readme)
        self.assertIn("Import from File", readme)
        self.assertIn("Authorization: Bearer", readme)
        self.assertIn("GitHub Action", readme)
        self.assertIn("CSV", readme)
        self.assertIn("FAQ", readme)
        self.assertIn("freetogame.com/api-doc", readme)
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("n8n", llms)
        self.assertIn(ACTOR_URL, llms)
        action = (ROOT / "action.yml").read_text(encoding="utf-8")
        for needle in (
            "using: composite", "apify_token", "github.action_path", "state_file",
            "output_path", "csv_path", "include_changes", "release_after",
        ):
            self.assertIn(needle, action)
        listing = (ROOT / "docs" / "listing-research.md").read_text(encoding="utf-8")
        for heading in (
            "# Listing research:", "## Search terms", "## Rivals", "## Applied",
            "## Feature baseline", "## AI search (GEO/AEO)",
        ):
            self.assertIn(heading, listing)
        launch = (ROOT / "docs" / "launch-plan.md").read_text(encoding="utf-8")
        for heading in ("# Launch week:", "## Day 1", "## Day 2-3", "## Day 4-7", "## Measure"):
            self.assertIn(heading, launch)

    def test_no_prohibited_links_or_credentials(self):
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "tests" in path.parts:
                continue
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for bad in PROHIBITED:
                self.assertNotIn(bad, text.lower(), f"{bad} in {path.relative_to(ROOT)}")
            if path.suffix != ".json":
                self.assertNotIn("\u2014", text, f"em dash in {path.relative_to(ROOT)}")
                self.assertNotIn("\u2013", text, f"en dash in {path.relative_to(ROOT)}")


def changed_rows_fixture(change_type: str, title: str, game_id: int) -> dict:
    return {
        "game_id": game_id,
        "title": title,
        "genre": "Shooter",
        "platform": "PC (Windows)",
        "publisher": "Example Studio",
        "developer": "Example Studio",
        "release_date": "2026-01-15",
        "short_description": "Example game row.",
        "thumbnail": f"https://www.freetogame.com/g/{game_id}/thumbnail.jpg",
        "game_url": f"https://www.freetogame.com/open/{game_id}",
        "profile_url": f"https://www.freetogame.com/game-{game_id}",
        "source": "FreeToGame",
        "scraped_at": "2026-12-17T00:00:00+00:00",
        "change_type": change_type,
        "changed_fields": "genre" if change_type == "updated" else "",
        "previous": {"genre": "Action"} if change_type == "updated" else {},
        "first_seen": "2026-12-16T00:00:00+00:00",
        "last_seen": "2026-12-17T00:00:00+00:00",
        "watch_key": "platform:all|category:|genre:|kw:|ex:|after:",
    }


if __name__ == "__main__":
    unittest.main()
