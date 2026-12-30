"""Bounded retry delays, including HTTP Retry-After."""
from datetime import timezone
from email.utils import parsedate_to_datetime


def retry_delay(attempt: int, retry_after: str | None, *, now: float, jitter: float) -> float:
    delay = min(300.0, 2 ** min(max(attempt - 1, 0), 9) + max(0, jitter))
    if retry_after:
        try:
            seconds = float(retry_after)
        except ValueError:
            try:
                date = parsedate_to_datetime(retry_after)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                seconds = date.timestamp() - now
            except (ValueError, TypeError, OverflowError):
                return delay
        if seconds != seconds:
            return delay
        delay = max(delay, min(3600, seconds))
    return delay

