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


def is_plan_access_error(errors):
    """Return True when the provider explicitly denies data under the current plan."""
    message = str(errors or "").lower()
    return (
        "free plans do not have access to this season" in message
        or ("plan" in message and "does not have access" in message)
        or ("plan" in message and "not available for this season" in message)
    )


def _parse_utc(value):
    """Parse an ISO timestamp into an aware UTC datetime."""
    from datetime import datetime, timezone
    if not value:
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def should_refresh_fixture_cache(
    fetched_date, today, upcoming_count, fixtures, status,
    attempted_at, retry_after, now, empty_retry_hours=6
):
    """Avoid treating an empty/uninitialised same-day cache as a successful fetch.

    A valid non-empty cache is reused for the day. An empty cache with upcoming
    fixtures is retried when it was never successfully checked, or after a
    bounded interval when the provider genuinely returned no fixtures.
    Explicit retry-after windows always take precedence.
    """
    now_utc = _parse_utc(now)
    retry_utc = _parse_utc(retry_after)
    if retry_utc and now_utc and now_utc < retry_utc:
        return False

    if fetched_date != today:
        return True
    if not upcoming_count or (isinstance(fixtures, list) and fixtures):
        return False
    if not isinstance(fixtures, list):
        return True
    if status not in ("success", "success_empty"):
        return True

    last_attempt = _parse_utc(attempted_at)
    if not now_utc or not last_attempt:
        return True
    from datetime import timedelta
    return (now_utc - last_attempt) >= timedelta(hours=empty_retry_hours)
