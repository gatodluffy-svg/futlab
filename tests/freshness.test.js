const assert = require("node:assert/strict");
const { summarize } = require("../freshness.js");

const now = Date.parse("2026-12-27T19:34:00Z");
const recent = minutes => new Date(now - minutes * 60 * 1000).toISOString();

function fixture(overrides = {}) {
  return {
    updatedAt: recent(1),
    liveUpdatedAt: recent(65),
    liveSource: "API-Sports",
    matches: [
      { id: "1", league: "PL", status: "IN_PLAY", home: "Crystal Palace", away: "Arsenal" }
    ],
    ...overrides
  };
}
function lineups(overrides = {}) {
  return {
    updatedAt: recent(80),
    lastCheckedAt: recent(12),
    matches: {},
    history: { team1: { games: [{ id: "m1" }] }, team2: { games: [] } },
    ...overrides
  };
}
function pitch(overrides = {}) {
  return {
    source: "PitchAPI",
    updatedAt: recent(53),
    teams: { home: {}, away: {} },
    playerProfiles: { player1: {} },
    matches: { fixture1: {} },
    ...overrides
  };
}

{
  const result = summarize(fixture(), lineups(), pitch(), now);
  assert.equal(result.stale.data, false);
  assert.equal(result.stale.pitch, false);
  assert.equal(result.stale.live, true,
    "an in-play calendar match without a recent live feed must be reported stale");
  assert.equal(result.counts.calendarLive, 1);
  assert.equal(result.counts.missingLiveFeed, 1);
  assert.match(result.labels.live, /sem feed em 1/);
  assert.match(result.state, /jogos em curso/);
  assert.doesNotMatch(Object.values(result.labels).join(" "),
    /odds|lesões|meteorologia|API-Football|Open-Meteo/i);
}
{
  const data = fixture({
    liveUpdatedAt: recent(5),
    matches: [{
      id: "1", league: "PL", status: "IN_PLAY", home: "A", away: "B",
      live: { status: "1H", statsUpdatedAt: recent(70) }
    }]
  });
  const result = summarize(data, lineups(), pitch(), now);
  assert.equal(result.stale.live, false);
  assert.equal(result.stale.liveStats, true,
    "live statistics older than the allowed window must be reported stale");
}
{
  const result = summarize(
    fixture({ liveUpdatedAt: recent(180), matches: [{ id: "2", status: "SCHEDULED", league: "PL" }] }),
    lineups(),
    pitch(),
    now
  );
  assert.equal(result.stale.live, false,
    "old live timestamps should not warn when the calendar has no match in progress");
}
{
  const result = summarize(
    fixture({ liveUpdatedAt: recent(5), matches: [{
      id: "1", league: "PL", status: "IN_PLAY", live: { status: "1H", statsUpdatedAt: recent(2) }
    }] }),
    lineups({ lastCheckedAt: recent(240) }),
    pitch(),
    now
  );
  assert.equal(result.stale.live, false);
  assert.equal(result.stale.liveStats, false);
  assert.equal(result.stale.lineups, true);
}

{
  const until = new Date(now + 3 * 60 * 60 * 1000).toISOString();
  const result = summarize(fixture(), lineups(), pitch({ quotaPauseUntil: until }), now);
  assert.equal(result.stale.pitch, true,
    "a provider quota pause must be visible even when the cached snapshot is recent");
  assert.equal(result.counts.pitchQuotaPaused, true);
  assert.match(result.labels.pitch, /pausa por quota até/);
  assert.match(result.state, /suspensa por limite de quota/);
}
{
  const result = summarize(fixture(), lineups(), pitch({ quotaPauseUntil: recent(15) }), now);
  assert.equal(result.stale.pitch, false,
    "an expired quota pause must not keep the PitchAPI marked as paused");
  assert.equal(result.counts.pitchQuotaPaused, false);
}

{
  const result = summarize(
    fixture(),
    lineups({
      lastCheckedAt: recent(12),
      matches: {
        oldPrediction: {
          checkedAt: recent(240),
          home: { confirmed: false },
          away: { confirmed: false }
        }
      }
    }),
    pitch(),
    now
  );
  assert.equal(result.stale.lineups, true,
    "a fresh file heartbeat must not hide an old predicted lineup");
  assert.equal(result.counts.staleLineupEntries, 1);
  assert.match(result.labels.lineups, /1 previsões antigas/);
}
{
  const result = summarize(
    fixture(),
    lineups({
      lastCheckedAt: recent(12),
      matches: {
        official: {
          checkedAt: recent(240),
          home: { confirmed: true },
          away: { confirmed: true }
        }
      }
    }),
    pitch(),
    now
  );
  assert.equal(result.stale.lineups, false,
    "an old timestamp does not make fully confirmed lineups stale");
  assert.equal(result.counts.staleLineupEntries, 0);
}

console.log("Freshness/status regression tests: PASS");
