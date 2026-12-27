"""Safe parsing helpers for PitchAPI statistical values."""

import math


def parse_metric_number(item, side):
    """Parse a provider metric, returning None for absent or malformed values.

    API payloads sometimes include an empty string for a metric that is not
    available for a fixture/team. Such fields are unknown, not zero.
    """
    if not isinstance(item, dict):
        return None
    raw = item.get(side)
    if raw is None:
        return None
    parts = str(raw).strip().split()
    if not parts:
        return None
    token = parts[0].replace(",", ".")
    try:
        value = float(token)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None
