"""Warnings from the MeteoAlarm EDR API, including historical warnings.

See https://api.meteoalarm.org/edr/v1 for the API documentation.
"""
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Iterator, List, Optional, Union

from . import api
from .countries import COUNTRY_NAMES

# Constants
EDR_URL = api.API_URL + "edr/v1/collections/warnings/locations/"
# The API answers at most 24 hours of sent warnings per query
MAX_WINDOW = timedelta(hours=24)
# How far back to look for warnings that are still in force, when no period is given
CURRENT_WARNINGS_LOOKBACK = timedelta(days=7)
# The active filter needs an end, so "in force now or later" ends this far ahead
ACTIVE_HORIZON = timedelta(days=365)
EARLIEST = datetime(2019, 1, 1, tzinfo=timezone.utc)

# Locations the EDR API accepts (Andorra and Norway are missing there)
EDR_COUNTRY_CODES = {
    "AT", "BA", "BE", "BG", "CH", "CY", "CZ", "DE", "DK", "EE", "ES", "FI",
    "FR", "GR", "HR", "HU", "IE", "IL", "IS", "IT", "LT", "LU", "LV", "MD",
    "ME", "MK", "MT", "NL", "PL", "PT", "RO", "RS", "SE", "SI", "SK", "UA",
    "UK",
}


def country_code(country: str) -> str:
    """Turn a country name or code into an EDR location ID."""
    code = COUNTRY_NAMES.get(country.lower(), country.upper())
    if code == "GB":
        code = "UK"
    if code not in EDR_COUNTRY_CODES:
        raise ValueError(f"The EDR API has no warnings for country: {country}")
    return code


def _to_utc(value: Union[datetime, str]) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    # Naive datetimes are taken as UTC
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _format(value: Optional[datetime]) -> str:
    return value.strftime('%Y-%m-%dT%H:%M:%SZ') if value else ""


def _windows(start: datetime, end: datetime) -> Iterator[str]:
    """Split a period into intervals the API accepts."""
    while start < end:
        window_end = min(start + MAX_WINDOW, end)
        yield f"{_format(start)}/{_format(window_end)}"
        start = window_end


def query_params(
    start: Optional[Union[datetime, str]] = None,
    end: Optional[Union[datetime, str]] = None,
    now: Optional[datetime] = None,
) -> List[Dict[str, str]]:
    """Build the time filters for the EDR queries, one per 24 hours.

    With start or end, selects the warnings sent in that period. Without
    either, selects the warnings in force now or later.
    """
    now = now or datetime.now(timezone.utc)
    if start is None and end is None:
        active = f"{_format(now)}/{_format(now + ACTIVE_HORIZON)}"
        return [
            {"datetime": window, "active": active}
            for window in _windows(now - CURRENT_WARNINGS_LOOKBACK, now)
        ]

    start = _to_utc(start) if start is not None else EARLIEST
    end = _to_utc(end) if end is not None else now
    if start >= end:
        raise ValueError("start must be before end")
    return [{"datetime": window} for window in _windows(start, end)]


def warning_features(code: str, params: Dict[str, str], token: str, timeout: float) -> Iterator[dict]:
    """Yield the GeoJSON features of every page of an EDR query."""
    page = 1
    while True:
        response = api.get(EDR_URL + code, token, timeout, {**params, "page": page}, accept="application/geo+json")
        # No warnings, or no more pages
        if response.status_code == 204:
            return

        data = response.json()
        yield from data.get("features", [])

        total_pages = (data.get("metadata") or {}).get("total_pages") or 1
        if page >= total_pages:
            return
        page += 1


def cap_urls(features: Iterable[dict], skip_superseded: bool = False) -> List[str]:
    """Return the CAP XML link of each warning once.

    A warning has one feature per language and area, often dozens. The
    links are signed, so warnings are told apart by alertId.
    """
    # A dict keeps the order the API returned them in
    urls: Dict[str, str] = {}
    for feature in features:
        properties = feature.get("properties") or {}
        if skip_superseded and properties.get("supersededByAlertId"):
            continue
        links = {link.get("rel"): link.get("href") for link in feature.get("links", [])}
        url = links.get("canonical") or links.get("xml") or properties.get("hubLink")
        if url:
            urls.setdefault(properties.get("alertId") or url, url)
    return list(urls.values())
