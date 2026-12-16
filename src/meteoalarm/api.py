"""Requests to the token-protected MeteoAlarm APIs (EDR and Metadata).

Both APIs share one daily request limit per token.
"""
from datetime import datetime, timedelta, timezone
import time
from typing import Dict, Optional

import requests

API_URL = "https://api.meteoalarm.org/"
# When the API asks to slow down, wait at most this many seconds; a longer
# wait means the daily quota is used up
MAX_RETRY_WAIT = 60
MAX_RETRIES = 3


class AuthenticationError(PermissionError):
    """The MeteoAlarm API rejected the token."""


class QueryError(ValueError):
    """The MeteoAlarm API rejected the query."""


class RateLimitError(RuntimeError):
    """The token has made too many requests."""

    def __init__(self, reset: Optional[datetime] = None):
        self.reset = reset
        when = f" until {reset:%Y-%m-%d %H:%M} UTC" if reset else ""
        super().__init__(f"The MeteoAlarm API request limit for this token is used up{when}")


def _reset_time(response: requests.Response) -> Optional[datetime]:
    """When the API accepts requests again, from the rate limit headers."""
    retry_after = response.headers.get("Retry-After", "")
    if retry_after.isdigit():
        return datetime.now(timezone.utc) + timedelta(seconds=int(retry_after))
    reset = response.headers.get("X-RateLimit-Reset", "")
    if reset.isdigit():
        return datetime.fromtimestamp(int(reset), timezone.utc)
    return None


def get(url: str, token: str, timeout: float, params: Optional[Dict[str, object]] = None,
        accept: str = "application/json") -> requests.Response:
    """Make an authenticated request and raise for errors.

    Waits briefly if the API asks to slow down. A 204 No Content response
    is returned, not raised.
    """
    for attempt in range(MAX_RETRIES + 1):
        response = requests.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": accept},
            timeout=timeout,
        )
        if response.status_code != 429:
            break

        reset = _reset_time(response)
        wait = (reset - datetime.now(timezone.utc)).total_seconds() if reset else 2 ** attempt
        if attempt == MAX_RETRIES or wait > MAX_RETRY_WAIT:
            raise RateLimitError(reset)
        time.sleep(max(wait, 0))

    if response.status_code == 401:
        raise AuthenticationError("The MeteoAlarm API rejected the token (401 Unauthorized)")
    if response.status_code == 400:
        # The API explains what is wrong with the query in the body
        raise QueryError(f"The MeteoAlarm API rejected the query: {response.text}")
    response.raise_for_status()
    return response
