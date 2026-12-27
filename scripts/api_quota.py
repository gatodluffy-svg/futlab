"""Daily API-Sports request budget for the live-score workflow.

The live feed is polled every 15 minutes, only around match times, capped at 48 calls/day.
Statistics requests are capped separately to preserve quota headroom.
"""
PROVIDER_DAILY_LIMIT = 100
LIVE_FIXTURE_REQUESTS = 48
LIVE_STATS_REQUESTS = 34
MAX_DAILY_REQUESTS = LIVE_FIXTURE_REQUESTS + LIVE_STATS_REQUESTS
REQUESTS_HEADROOM = PROVIDER_DAILY_LIMIT - MAX_DAILY_REQUESTS

if MAX_DAILY_REQUESTS > PROVIDER_DAILY_LIMIT:
    raise RuntimeError("API-Sports daily request budget exceeds provider limit.")
