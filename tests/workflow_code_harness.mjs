import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const workflow = JSON.parse(
  fs.readFileSync(path.join(root, 'workflows', 'freetogame-catalog-watch.json'), 'utf8')
);
const node = workflow.nodes.find((item) => item.name === 'Filter games, detect changes and build digest');
assert.ok(node, 'workflow must contain the Code node');
const code = node.parameters.jsCode;

const baseSettings = {
  platform: 'all',
  category: '',
  maxResults: 500,
  genreFilter: '',
  keywordFilter: '',
  excludeKeyword: '',
  releaseAfter: '',
  includeChanges: false,
  slackWebhookUrl: 'https://hooks.slack.com/services/REPLACE/WITH/YOUR/WEBHOOK',
};

function runCode(input, staticData, config = baseSettings) {
  const $input = { all: () => input.map((json) => ({ json })) };
  const $getWorkflowStaticData = (scope) => {
    assert.equal(scope, 'global');
    return staticData;
  };
  const $ = (name) => {
    assert.equal(name, 'Set watch settings');
    return { first: () => ({ json: config }) };
  };
  const fn = new Function('$input', '$getWorkflowStaticData', '$', code);
  return fn($input, $getWorkflowStaticData, $);
}

const gameA = {
  game_id: 700,
  title: 'Aether Rift',
  thumbnail: 'https://www.freetogame.com/g/700/thumbnail.jpg',
  short_description: 'A fantasy MMORPG from Lumen Forge.',
  game_url: 'https://www.freetogame.com/open/aether-rift',
  genre: ' MMORPG',
  platform: 'PC (Windows)',
  publisher: 'Lumen Forge',
  developer: 'Lumen Forge',
  release_date: '2026-11-20',
  profile_url: 'https://www.freetogame.com/aether-rift',
  source: 'FreeToGame',
  scraped_at: '2026-12-17T20:53:05.524089+00:00',
};
const gameB = {
  game_id: 701,
  title: 'Browser Brawl',
  thumbnail: 'https://www.freetogame.com/g/701/thumbnail.jpg',
  short_description: 'A quick browser fighting game.',
  game_url: 'https://www.freetogame.com/open/browser-brawl',
  genre: 'Fighting',
  platform: 'Web Browser',
  publisher: 'Pixel Yard',
  developer: 'Pixel Yard',
  release_date: '2025-06-01',
  profile_url: 'https://www.freetogame.com/browser-brawl',
  source: 'FreeToGame',
  scraped_at: '2026-12-17T20:53:05.524089+00:00',
};
const gameC = {
  game_id: 702,
  title: 'Cobalt Siege',
  thumbnail: 'https://www.freetogame.com/g/702/thumbnail.jpg',
  short_description: 'A tank strategy game from Iron Harbor.',
  game_url: 'https://www.freetogame.com/open/cobalt-siege',
  genre: 'Strategy',
  platform: 'PC (Windows)',
  publisher: 'Iron Harbor',
  developer: 'Iron Harbor',
  release_date: '2026-12-01',
  profile_url: 'https://www.freetogame.com/cobalt-siege',
  source: 'FreeToGame',
  scraped_at: '2026-12-17T20:53:05.524089+00:00',
};

// First run reports new games, drops no_results and duplicate IDs, trims genre and records the snapshot.
const state = {};
let out = runCode([gameB, gameA, { status: 'no_results' }, { ...gameA }], state);
assert.equal(out.length, 1);
assert.equal(out[0].json.count, 2);
assert.equal(out[0].json.new_count, 2);
assert.equal(out[0].json.updated_count, 0);
assert.equal(out[0].json.removed_count, 0);
assert.equal(
  out[0].json.subject,
  'FreeToGame catalog watch: 2 new, 0 updated, 0 removed games'
);
const firstRows = out[0].json.games;
assert.deepEqual(firstRows.map((row) => row.game_id), [700, 701]);
assert.equal(firstRows[0].change_type, 'new');
assert.equal(firstRows[0].genre, 'MMORPG');
assert.equal(firstRows[0].platform, 'PC (Windows)');
assert.equal(
  firstRows[0].watch_key,
  'platform:all|category:|genre:|kw:|ex:|after:'
);
assert.ok(state.freeToGameCatalog[firstRows[0].watch_key]['700'].first_seen);
assert.ok(state.freeToGameCatalog[firstRows[0].watch_key]['701'].first_seen);
assert.ok(out[0].json.digest.includes('FreeToGame catalog watch: 2 new, 0 updated, 0 removed games'));
assert.ok(out[0].json.digest.includes('Scope: platform all'));
assert.ok(out[0].json.digest.includes('1. Aether Rift\nMMORPG | PC (Windows) | 2026-11-20\nhttps://www.freetogame.com/aether-rift'));
assert.ok(out[0].json.digest.includes('2. Browser Brawl\nFighting | Web Browser | 2025-06-01'));
assert.ok(out[0].json.digest.includes('Source: FreeToGame (https://www.freetogame.com/) | Powered by https://apify.com/benthepythondev/freetogame-catalog-scraper'));

// The same rows on the next run return no items, so Slack and Sheets are skipped.
assert.deepEqual(runCode([gameA, gameB], state), []);

// New games are still reported; updates are ignored while includeChanges is false.
out = runCode([{ ...gameA, short_description: 'Updated description.' }, gameB, gameC], state);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.new_count, 1);
assert.equal(out[0].json.games[0].game_id, 702);
assert.ok(state.freeToGameCatalog['platform:all|category:|genre:|kw:|ex:|after:']['700'].short_description === 'Updated description.');

// includeChanges true reports updated fields with previous values and a digest line.
out = runCode(
  [
    { ...gameA, short_description: 'Second description.', genre: 'ARPG' },
    gameB,
    gameC,
  ],
  state,
  { ...baseSettings, includeChanges: true }
);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.updated_count, 1);
assert.equal(out[0].json.games[0].change_type, 'updated');
assert.equal(out[0].json.games[0].changed_fields, 'genre,short_description');
assert.equal(out[0].json.games[0].previous.genre, 'MMORPG');
assert.equal(out[0].json.games[0].previous.short_description, 'Updated description.');
assert.ok(out[0].json.digest.includes('Updated games:'));
assert.ok(out[0].json.digest.includes('genre: MMORPG -> ARPG'));
assert.ok(out[0].json.digest.includes('updates and removals included'));

// A complete result that omits a known game reports it as removed and drops it from the snapshot.
out = runCode(
  [
    { ...gameA, short_description: 'Second description.', genre: 'ARPG' },
    gameC,
  ],
  state,
  { ...baseSettings, includeChanges: true }
);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.removed_count, 1);
assert.equal(out[0].json.games[0].game_id, 701);
assert.equal(out[0].json.games[0].change_type, 'removed');
assert.ok(out[0].json.digest.includes('Removed games:'));
assert.ok(out[0].json.digest.includes('- Browser Brawl (Fighting | Web Browser | 2025-06-01)'));
assert.ok(!('701' in state.freeToGameCatalog['platform:all|category:|genre:|kw:|ex:|after:']));
assert.deepEqual(runCode([{ ...gameA, short_description: 'Second description.', genre: 'ARPG' }, gameC], state, { ...baseSettings, includeChanges: true }), []);

// A capped run (rows equal maxResults) never reports removals and keeps missing games in the snapshot.
const cappedState = {};
runCode([gameA, gameB], cappedState);
out = runCode([gameA], cappedState, { ...baseSettings, maxResults: 1, includeChanges: true });
assert.deepEqual(out, []);
assert.ok('701' in cappedState.freeToGameCatalog['platform:all|category:|genre:|kw:|ex:|after:']);

// Empty responses and the no_results marker keep the snapshot and return no items.
out = runCode([{ status: 'no_results' }], cappedState, { ...baseSettings, includeChanges: true });
assert.deepEqual(out, []);
assert.deepEqual(runCode([], cappedState, { ...baseSettings, includeChanges: true }), []);
assert.ok('700' in cappedState.freeToGameCatalog['platform:all|category:|genre:|kw:|ex:|after:']);

// Nested arrays from the HTTP Request node are unwrapped.
out = runCode([[gameA]], {}, baseSettings);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.games[0].game_id, 700);

// Malformed rows are skipped without crashing.
out = runCode(
  [
    { game_id: 900, status: 'no_results' },
    { title: 'Missing ID', genre: 'Shooter' },
    { game_id: 901 },
    { game_id: 902, title: 'Valid', genre: 'Shooter', platform: 'PC (Windows)', release_date: '2026-01-01' },
  ],
  {}
);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.games[0].title, 'Valid');

// Genre, keyword, exclude and release date filters apply locally without removing games from the snapshot.
const filterState = {};
out = runCode(
  [gameA, gameB, gameC],
  filterState,
  {
    ...baseSettings,
    platform: 'all',
    genreFilter: 'mmorpg, strategy',
    keywordFilter: 'lumen, harbor',
    excludeKeyword: 'iron',
    releaseAfter: '2026-01-01',
  }
);
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.games[0].game_id, 700);
assert.ok(filterState.freeToGameCatalog['platform:all|category:|genre:mmorpg,strategy|kw:harbor,lumen|ex:iron|after:2026-01-01']['701']);
assert.ok(out[0].json.digest.includes('Scope: platform all | genre mmorpg, strategy | keywords lumen, harbor | exclude iron | released on or after 2026-01-01'));

// Keyword matching is case-insensitive and covers title, description, publisher, developer and genre.
const keywordState = {};
out = runCode([gameA, gameB, gameC], keywordState, { ...baseSettings, keywordFilter: 'PIXEL YARD' });
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.games[0].game_id, 701);

// Changing a filter starts a new snapshot scope instead of reporting false removals.
const scopeState = {};
runCode([gameA, gameB], scopeState);
out = runCode([gameA], scopeState, { ...baseSettings, includeChanges: true, genreFilter: 'mmorpg' });
assert.equal(out[0].json.count, 1);
assert.equal(out[0].json.removed_count, 0);
assert.equal(out[0].json.games[0].change_type, 'new');
assert.ok(Object.keys(scopeState.freeToGameCatalog).length === 2);

// Category and platform are reflected in the watch key and scope.
const categoryState = {};
out = runCode([gameA], categoryState, { ...baseSettings, platform: 'PC', category: ' mmorpg ' });
assert.equal(out[0].json.platform, 'pc');
assert.equal(out[0].json.category, 'mmorpg');
assert.equal(
  out[0].json.games[0].watch_key,
  'platform:pc|category:mmorpg|genre:|kw:|ex:|after:'
);
assert.ok(out[0].json.digest.includes('Scope: platform pc | category mmorpg'));

// Invalid platform falls back to all; invalid releaseAfter raises a clear error.
out = runCode([gameA], {}, { ...baseSettings, platform: 'console' });
assert.equal(out[0].json.platform, 'all');
assert.throws(
  () => runCode([gameA], {}, { ...baseSettings, releaseAfter: '2026/01/01' }),
  /releaseAfter must be YYYY-MM-DD/
);

console.log('workflow code harness: all checks passed');
