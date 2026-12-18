#!/usr/bin/env python3
"""Run the FreeToGame Catalog Scraper Apify Actor and save new, changed or removed games.

Standard library only. Used by the GitHub Action and usable as a CLI.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

DEFAULT_ENDPOINT = (
    "https://api.apify.com/v2/acts/"
    "benthepythondev~freetogame-catalog-scraper/run-sync-get-dataset-items"
)
ACTOR_URL = "https://apify.com/benthepythondev/freetogame-catalog-scraper"
FREETOGAME_URL = "https://www.freetogame.com/"
DEFAULT_PLATFORM = "all"
DEFAULT_MAX_RESULTS = 500
PLATFORMS = ("all", "pc", "browser")
TRACKED_FIELDS = (
    "title",
    "genre",
    "platform",
    "publisher",
    "developer",
    "release_date",
    "short_description",
    "thumbnail",
    "game_url",
    "profile_url",
)
GAME_FIELDS = ("game_id",) + TRACKED_FIELDS
CSV_FIELDS = (
    "game_id",
    "title",
    "genre",
    "platform",
    "publisher",
    "developer",
    "release_date",
    "game_url",
    "profile_url",
    "change_type",
    "first_seen",
    "last_seen",
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CATEGORY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$")
CHANGE_ORDER = {"new": 0, "updated": 1, "removed": 2}


def clean(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f"{name} must be an integer, got {raw!r}") from exc


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def parse_int(value: object, *, label: str, low: int, high: int, default: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError(f"{label} must be an integer between {low} and {high}")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be an integer between {low} and {high}") from exc
    if not low <= number <= high:
        raise ValueError(f"{label} must be between {low} and {high}")
    return number


def split_terms(value: object, *, label: str, limit: int = 20, item_limit: int = 80) -> list[str]:
    if isinstance(value, (list, tuple)):
        parts = [clean(item) for item in value]
    else:
        parts = [part.strip() for part in re.split(r"[,\n;]+", str(value or ""))]
    items: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if not part:
            continue
        if len(part) > item_limit:
            raise ValueError(f"each {label} entry must be {item_limit} characters or fewer")
        key = part.lower()
        if key not in seen:
            seen.add(key)
            items.append(part)
    if len(items) > limit:
        raise ValueError(f"{label} accepts at most {limit} entries per run")
    return items


def build_input(
    *,
    max_results: object = DEFAULT_MAX_RESULTS,
    platform: object = DEFAULT_PLATFORM,
    category: object = "",
) -> dict:
    limit = parse_int(
        max_results,
        label="max_results",
        low=1,
        high=1000,
        default=DEFAULT_MAX_RESULTS,
    )
    platform_text = clean(platform).lower() or DEFAULT_PLATFORM
    if platform_text not in PLATFORMS:
        raise ValueError(f"platform must be one of {', '.join(PLATFORMS)}")
    category_text = clean(category)
    if len(category_text) > 80:
        raise ValueError("category must be 80 characters or fewer")
    if category_text and not CATEGORY_RE.match(category_text):
        raise ValueError("category must be a tag such as mmorpg or battle-royale")
    payload: dict = {"platform": platform_text, "maxResults": limit}
    if category_text:
        payload["category"] = category_text
    return payload


def build_filters(
    *,
    genre_filter: object = "",
    keyword_filter: object = "",
    exclude_keyword: object = "",
    release_after: object = "",
) -> dict:
    genres = split_terms(genre_filter, label="genre_filter")
    keywords = split_terms(keyword_filter, label="keyword_filter")
    excludes = split_terms(exclude_keyword, label="exclude_keyword")
    after = clean(release_after)
    if after:
        if not DATE_RE.match(after):
            raise ValueError("release_after must use YYYY-MM-DD")
        try:
            date.fromisoformat(after)
        except ValueError as exc:
            raise ValueError("release_after must be a real calendar date in YYYY-MM-DD") from exc
    return {
        "genre_filter": ", ".join(genres),
        "keyword_filter": ", ".join(keywords),
        "exclude_keyword": ", ".join(excludes),
        "release_after": after,
    }


def _sorted_lower(value: object, label: str) -> list[str]:
    return sorted({term.lower() for term in split_terms(value, label=label)})


def watch_key(payload: dict, filters: dict) -> str:
    genres = _sorted_lower(filters.get("genre_filter", ""), "genre_filter")
    keywords = _sorted_lower(filters.get("keyword_filter", ""), "keyword_filter")
    excludes = _sorted_lower(filters.get("exclude_keyword", ""), "exclude_keyword")
    return (
        f"platform:{clean(payload.get('platform')).lower() or DEFAULT_PLATFORM}"
        f"|category:{clean(payload.get('category')).lower()}"
        f"|genre:{','.join(genres)}"
        f"|kw:{','.join(keywords)}"
        f"|ex:{','.join(excludes)}"
        f"|after:{clean(filters.get('release_after'))}"
    )


def build_scope(payload: dict, filters: dict, include_changes: bool = False) -> str:
    parts = [f"platform {clean(payload.get('platform')).lower() or DEFAULT_PLATFORM}"]
    category = clean(payload.get("category"))
    if category:
        parts.append(f"category {category}")
    genres = split_terms(filters.get("genre_filter", ""), label="genre_filter")
    if genres:
        parts.append("genre " + ", ".join(genres))
    keywords = split_terms(filters.get("keyword_filter", ""), label="keyword_filter")
    if keywords:
        parts.append("keywords " + ", ".join(keywords))
    excludes = split_terms(filters.get("exclude_keyword", ""), label="exclude_keyword")
    if excludes:
        parts.append("exclude " + ", ".join(excludes))
    after = clean(filters.get("release_after"))
    if after:
        parts.append(f"released on or after {after}")
    if include_changes:
        parts.append("updates and removals included")
    return " | ".join(parts)


def extract_rows(response: object) -> list[object]:
    rows: object = response
    if isinstance(response, dict) and isinstance(response.get("data"), list):
        rows = response["data"]
    if isinstance(response, dict) and isinstance(response.get("items"), list):
        rows = response["items"]
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return []
    flat: list[object] = []
    for row in rows:
        if isinstance(row, list):
            flat.extend(row)
        else:
            flat.append(row)
    return flat


def normalize_rows(response: object) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for row in extract_rows(response):
        if not isinstance(row, dict) or row.get("status") == "no_results":
            continue
        game_id = row.get("game_id")
        if isinstance(game_id, str) and game_id.strip().isdigit():
            game_id = int(game_id.strip())
        if game_id is None or game_id == "" or isinstance(game_id, bool):
            continue
        title = clean(row.get("title"))
        if not title:
            continue
        key = str(game_id)
        if key in seen:
            continue
        seen.add(key)
        item: dict = {"game_id": game_id}
        for field in TRACKED_FIELDS:
            item[field] = clean(row.get(field))
        item["source"] = clean(row.get("source")) or "FreeToGame"
        item["scraped_at"] = clean(row.get("scraped_at"))
        out.append(item)
    return out


def matches_filters(row: dict, filters: dict) -> bool:
    genres = [term.lower() for term in split_terms(filters.get("genre_filter", ""), label="genre_filter")]
    keywords = [term.lower() for term in split_terms(filters.get("keyword_filter", ""), label="keyword_filter")]
    excludes = [term.lower() for term in split_terms(filters.get("exclude_keyword", ""), label="exclude_keyword")]
    genre = clean(row.get("genre")).lower()
    if genres and not any(term in genre for term in genres):
        return False
    haystack = " ".join(
        clean(row.get(field))
        for field in ("title", "short_description", "publisher", "developer", "genre")
    ).lower()
    if keywords and not any(term in haystack for term in keywords):
        return False
    if excludes and any(term in haystack for term in excludes):
        return False
    release_after = clean(filters.get("release_after"))
    if release_after:
        released = clean(row.get("release_date"))[:10]
        if not DATE_RE.match(released) or released < release_after:
            return False
    return True


def _output_row(entry: dict, change_type: str, watch: str, changed_fields: str = "", previous: dict | None = None) -> dict:
    row = {field: entry.get(field) for field in GAME_FIELDS}
    row["source"] = entry.get("source") or "FreeToGame"
    row["scraped_at"] = entry.get("scraped_at") or ""
    row["change_type"] = change_type
    row["changed_fields"] = changed_fields
    row["previous"] = previous or {}
    row["first_seen"] = entry.get("first_seen") or ""
    row["last_seen"] = entry.get("last_seen") or ""
    row["watch_key"] = watch
    return row


def apply_snapshot(
    rows: list[dict],
    snapshot: dict,
    *,
    include_changes: bool = False,
    complete: bool = True,
    watch: str = "",
    now_iso: str | None = None,
) -> tuple[list[dict], dict]:
    """Compare normalized game rows with the previous scope snapshot."""
    now = now_iso or datetime.now(timezone.utc).isoformat()
    existing = snapshot if isinstance(snapshot, dict) else {}
    next_snapshot: dict = {}
    changed: list[dict] = []
    for row in rows:
        key = str(row["game_id"])
        previous = existing.get(key)
        entry = {field: row.get(field) for field in GAME_FIELDS}
        entry["source"] = row.get("source") or "FreeToGame"
        entry["scraped_at"] = row.get("scraped_at") or ""
        if isinstance(previous, dict):
            entry["first_seen"] = previous.get("first_seen") or now
            entry["last_seen"] = now
            changed_fields = [
                field for field in TRACKED_FIELDS
                if clean(previous.get(field)) != clean(row.get(field))
            ]
            if changed_fields and include_changes:
                old_values = {field: previous.get(field) for field in changed_fields}
                changed.append(
                    _output_row(entry, "updated", watch, ",".join(changed_fields), old_values)
                )
        else:
            entry["first_seen"] = now
            entry["last_seen"] = now
            changed.append(_output_row(entry, "new", watch))
        next_snapshot[key] = entry
    if complete:
        for key, previous in existing.items():
            if key not in next_snapshot and isinstance(previous, dict) and include_changes:
                changed.append(_output_row(previous, "removed", watch))
    else:
        for key, previous in existing.items():
            if key not in next_snapshot:
                next_snapshot[key] = previous
    return changed, next_snapshot


def sort_rows(rows: list[dict]) -> list[dict]:
    return sorted(
        rows,
        key=lambda row: (
            CHANGE_ORDER.get(clean(row.get("change_type")), 9),
            clean(row.get("title")).lower(),
            str(row.get("game_id")),
        ),
    )


def format_digest(rows: list[dict], scope: str = "") -> str:
    new_rows = [row for row in rows if row.get("change_type") == "new"]
    updated_rows = [row for row in rows if row.get("change_type") == "updated"]
    removed_rows = [row for row in rows if row.get("change_type") == "removed"]
    header = (
        f"FreeToGame catalog watch: {len(new_rows)} new, {len(updated_rows)} updated, "
        f"{len(removed_rows)} removed games"
    )
    if scope:
        header += f"\nScope: {scope}"
    footer = f"Source: FreeToGame ({FREETOGAME_URL}) | Powered by {ACTOR_URL}"
    if not rows:
        return f"{header}\n\nNo new or changed games matched this run.\n\n{footer}"
    sections: list[str] = []
    if new_rows:
        lines = ["New games:"]
        for index, row in enumerate(new_rows, start=1):
            meta = " | ".join(
                part for part in (
                    clean(row.get("genre")),
                    clean(row.get("platform")),
                    clean(row.get("release_date")),
                ) if part
            )
            link = clean(row.get("profile_url")) or clean(row.get("game_url"))
            block = f"{index}. {clean(row.get('title')) or 'Untitled game'}"
            if meta:
                block += f"\n{meta}"
            if link:
                block += f"\n{link}"
            lines.append(block)
        sections.append("\n".join(lines))
    if updated_rows:
        lines = ["Updated games:"]
        for row in updated_rows:
            link = clean(row.get("profile_url")) or clean(row.get("game_url"))
            changes = []
            previous = row.get("previous") if isinstance(row.get("previous"), dict) else {}
            for field in clean(row.get("changed_fields")).split(","):
                field = field.strip()
                if not field:
                    continue
                changes.append(
                    f"{field}: {clean(previous.get(field)) or '(empty)'} -> "
                    f"{clean(row.get(field)) or '(empty)'}"
                )
            block = f"- {clean(row.get('title')) or 'Untitled game'}: " + "; ".join(changes)
            if link:
                block += f"\n{link}"
            lines.append(block)
        sections.append("\n".join(lines))
    if removed_rows:
        lines = ["Removed games:"]
        for row in removed_rows:
            meta = " | ".join(
                part for part in (
                    clean(row.get("genre")),
                    clean(row.get("platform")),
                    clean(row.get("release_date")),
                ) if part
            )
            link = clean(row.get("profile_url")) or clean(row.get("game_url"))
            block = f"- {clean(row.get('title')) or 'Untitled game'}"
            if meta:
                block += f" ({meta})"
            if link:
                block += f"\n{link}"
            lines.append(block)
        sections.append("\n".join(lines))
    return header + "\n\n" + "\n\n".join(sections) + f"\n\n{footer}"


def write_csv(path: str, rows: list[dict]) -> None:
    out_path = pathlib.Path(path)
    if out_path.parent and not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_FIELDS), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: clean(row.get(field)) for field in CSV_FIELDS})


def request_actor(endpoint: str, payload: dict, token: str, *, probe: bool = False, timeout: int = 300) -> object:
    url = f"{endpoint}?timeout={timeout}&format=json&clean=true"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "freetogame-catalog-scraper-n8n-workflow/1.0",
    }
    if probe:
        headers["X-IE-Probe"] = "1"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout + 30) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Apify Actor request failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Apify Actor request failed: {exc.reason}") from exc
    try:
        return json.loads(body) if body.strip() else []
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Apify Actor returned non-JSON output: {body[:200]}") from exc


def load_state(path: pathlib.Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if isinstance(data, dict) and isinstance(data.get("scopes"), dict):
        return data["scopes"]
    return {}


def save_state(path: pathlib.Path, scopes: dict) -> None:
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"scopes": scopes}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_github_output(path: str, outputs: dict[str, str]) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        for key, value in outputs.items():
            if "\n" in value:
                handle.write(f"{key}<<FREETOGAME_EOF\n{value}\nFREETOGAME_EOF\n")
            else:
                handle.write(f"{key}={value}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the FreeToGame Catalog Scraper Actor and save new, changed or removed games."
    )
    parser.add_argument("--token", default=os.environ.get("APIFY_TOKEN") or os.environ.get("FREETOGAME_APIFY_TOKEN"))
    parser.add_argument("--max-results", type=int, default=env_int("FREETOGAME_MAX_RESULTS", DEFAULT_MAX_RESULTS))
    parser.add_argument("--platform", default=os.environ.get("FREETOGAME_PLATFORM", DEFAULT_PLATFORM))
    parser.add_argument("--category", default=os.environ.get("FREETOGAME_CATEGORY", ""))
    parser.add_argument("--genre-filter", default=os.environ.get("FREETOGAME_GENRE_FILTER", ""))
    parser.add_argument("--keyword-filter", default=os.environ.get("FREETOGAME_KEYWORD_FILTER", ""))
    parser.add_argument("--exclude-keyword", default=os.environ.get("FREETOGAME_EXCLUDE_KEYWORD", ""))
    parser.add_argument("--release-after", default=os.environ.get("FREETOGAME_RELEASE_AFTER", ""))
    parser.add_argument(
        "--include-changes",
        action="store_true",
        default=env_bool("FREETOGAME_INCLUDE_CHANGES", False),
        help="Also report updated and removed games; off reports new games only",
    )
    parser.add_argument(
        "--state-file",
        default=os.environ.get("FREETOGAME_STATE_FILE", ""),
        help="Optional JSON file storing per-scope game snapshots",
    )
    parser.add_argument("--output", default=os.environ.get("FREETOGAME_OUTPUT_PATH", "freetogame-catalog.json"))
    parser.add_argument("--csv", default=os.environ.get("FREETOGAME_CSV_PATH", ""))
    parser.add_argument("--github-output", default="")
    parser.add_argument("--endpoint", default=os.environ.get("FREETOGAME_ENDPOINT", DEFAULT_ENDPOINT))
    parser.add_argument("--probe", action="store_true", help="Add the X-IE-Probe header for live QA checks")
    parser.add_argument("--dry-run", action="store_true", help="Print the Actor input and exit without a request")
    args = parser.parse_args(argv)

    try:
        payload = build_input(
            max_results=args.max_results,
            platform=args.platform,
            category=args.category,
        )
        filters = build_filters(
            genre_filter=args.genre_filter,
            keyword_filter=args.keyword_filter,
            exclude_keyword=args.exclude_keyword,
            release_after=args.release_after,
        )
        scope_key = watch_key(payload, filters)
    except ValueError as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(
            json.dumps(
                {
                    "endpoint": args.endpoint,
                    "input": payload,
                    "filters": {**filters, "include_changes": bool(args.include_changes)},
                    "watch_key": scope_key,
                },
                indent=2,
            )
        )
        return 0

    if not args.token:
        print("Set APIFY_TOKEN or pass --token", file=sys.stderr)
        return 2

    try:
        response = request_actor(args.endpoint, payload, args.token, probe=args.probe)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    rows = normalize_rows(response)
    complete = bool(rows) and len(rows) < payload["maxResults"]
    state_path = pathlib.Path(args.state_file) if args.state_file else None
    scopes = load_state(state_path) if state_path else {}
    previous = scopes.get(scope_key) if isinstance(scopes.get(scope_key), dict) else {}
    changed_all, next_snapshot = apply_snapshot(
        rows,
        previous,
        include_changes=bool(args.include_changes),
        complete=complete,
        watch=scope_key,
    )
    changed = sort_rows([row for row in changed_all if matches_filters(row, filters)])
    if state_path is not None:
        scopes[scope_key] = next_snapshot
        save_state(state_path, scopes)

    scope = build_scope(payload, filters, bool(args.include_changes))
    digest = format_digest(changed, scope)
    output_path = pathlib.Path(args.output)
    if output_path.parent and not output_path.parent.exists():
        output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(changed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    counts = {
        "new": sum(1 for row in changed if row["change_type"] == "new"),
        "updated": sum(1 for row in changed if row["change_type"] == "updated"),
        "removed": sum(1 for row in changed if row["change_type"] == "removed"),
    }
    outputs = {
        "count": str(len(changed)),
        "new_count": str(counts["new"]),
        "updated_count": str(counts["updated"]),
        "removed_count": str(counts["removed"]),
        "digest": digest,
        "output_path": str(output_path),
    }
    if args.csv:
        write_csv(args.csv, changed)
        outputs["csv_path"] = args.csv
        print(f"Saved {len(changed)} changed game rows to {output_path} and {args.csv}")
    else:
        print(f"Saved {len(changed)} changed game rows to {output_path}")

    print(digest)
    if args.github_output:
        write_github_output(args.github_output, outputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
