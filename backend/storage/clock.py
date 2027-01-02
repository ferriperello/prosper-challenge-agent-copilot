#
# The time stamp every stored record uses: the current time in ISO 8601, in UTC, to
# the second, such as "2026-12-27T16:30:05+00:00".
#

from datetime import datetime, timezone


def now() -> str:
    """The current time as a stored record writes it."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
