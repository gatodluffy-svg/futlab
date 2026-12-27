"""Central API-Sports daily request budget shared by the sync workflows.

The scheduled live job runs every 30 minutes (48 possible polls/day).
External odds and prediction lookups are limited to the first 4 fixtures.
The resulting worst-case budget is 95 requests, leaving 5 requests of headroom
against the 100/day provider limit.
"""

PROVIDER_DAILY_LIMIT = 100
LIVE_FIXTURE_REQUESTS = 48
LIVE_STATS_REQUESTS = 18
EXTERNAL_BASE_REQUESTS = 18  # 6 leagues + 6 fixture feeds + 6 team feeds
EXTERNAL_INJURY_BATCH_REQUESTS = 3  # up to 60 fixture IDs, 20 per request
EXTERNAL_ODDS_PREDICTION_LIMIT = 4  # one odds + one prediction request per fixture
EXTERNAL_DAILY_REQUESTS = (
    EXTERNAL_BASE_REQUESTS
    + EXTERNAL_INJURY_BATCH_REQUESTS
    + 2 * EXTERNAL_ODDS_PREDICTION_LIMIT
)
MAX_DAILY_REQUESTS = (
    LIVE_FIXTURE_REQUESTS + LIVE_STATS_REQUESTS + EXTERNAL_DAILY_REQUESTS
)

if MAX_DAILY_REQUESTS > PROVIDER_DAILY_LIMIT:
    raise RuntimeError("API-Sports daily request budget exceeds provider limit.")
