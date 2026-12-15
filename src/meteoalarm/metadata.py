"""Reference data from the MeteoAlarm Metadata API.

Hazard types, awareness levels, regions, logos of the meteorological
services, geocodes and named storms. See https://api.meteoalarm.org/metadata/v1
for the API documentation.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
import json

from . import api
from .meteoalarm import DEFAULT_TIMEOUT

# Constants
METADATA_URL = api.API_URL + "metadata/v1/"


def _parse_datetime(dt_str: Optional[str]) -> Optional[datetime]:
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
    except ValueError:
        return None


@dataclass
class HazardType:
    """A type of hazard, e.g. Wind. Matches Alert.awareness_type."""
    id: int
    label: str
    labels: Dict[str, str]
    icon_url: Optional[str] = None

    def get_label(self, lang: str = "en") -> str:
        """Label in the given language, falling back to English."""
        return self.labels.get(lang) or self.label


@dataclass
class AwarenessLevel:
    """A warning level, e.g. Moderate (yellow). Matches Alert.awareness_level."""
    id: int
    name: str
    label: str
    labels: Dict[str, str]
    color: str
    # Higher is more severe
    rank: int

    def get_label(self, lang: str = "en") -> str:
        """Label in the given language, falling back to English."""
        return self.labels.get(lang) or self.label


@dataclass
class Region:
    """A country covered by MeteoAlarm."""
    code: str
    name: str
    active: bool
    # Bounding box as a closed ring of [longitude, latitude] points
    bbox: List[List[float]] = field(default_factory=list)

    @property
    def geometry(self) -> Optional[str]:
        """The bounding box as a GeoJSON polygon, like Alert.geometry."""
        return json.dumps({"type": "Polygon", "coordinates": [self.bbox]}) if self.bbox else None


@dataclass
class Logo:
    """The logo of a national meteorological service."""
    met_service_id: str
    logo_url: str


@dataclass
class Geocode:
    """A geographical area that warnings refer to, e.g. an EMMA_ID or NUTS region."""
    uuid: str
    type: str
    code: str
    name: str
    feature_url: Optional[str]
    updated_at: Optional[datetime]


@dataclass
class GeocodeAlias:
    """An alternative code for a geocode."""
    uuid: str
    type: str
    code: str
    geocode_uuid: str
    geocode_type: str
    geocode_code: str
    geocode_name: str
    geocode_feature_url: Optional[str]
    updated_at: Optional[datetime]


@dataclass
class Storm:
    """A named storm and the IDs of the warnings issued for it."""
    id: str
    name: str
    warnings: List[str]


class MeteoAlarmMetadata:
    def __init__(self, token: str, *, timeout: float = DEFAULT_TIMEOUT):
        """Access the MeteoAlarm Metadata API.

        token is the API token issued by MeteoAlarm (https://api.meteoalarm.org/register).
        Each list is requested once and then kept, since every request
        counts against the token's daily limit. Create a new object to
        request fresh data.
        """
        if not token:
            raise ValueError("An API token is required for the MeteoAlarm Metadata API")
        self.token = token
        self.timeout = timeout
        self._cache: Dict[str, list] = {}

    def _get(self, path: str, key: str) -> List[Dict[str, Any]]:
        response = api.get(METADATA_URL + path, self.token, self.timeout)
        return response.json().get(key, []) if response.status_code != 204 else []

    def _get_all_pages(self, path: str, key: str) -> List[Dict[str, Any]]:
        items = []
        page = 1
        while True:
            response = api.get(METADATA_URL + path, self.token, self.timeout, {"page": page})
            if response.status_code == 204:
                return items
            data = response.json()
            items.extend(data.get(key, []))
            if page >= ((data.get("meta") or {}).get("total_pages") or 1):
                return items
            page += 1

    def _cached(self, name: str, load: Callable[[], list]) -> list:
        if name not in self._cache:
            self._cache[name] = load()
        # A copy, so changing the returned list doesn't change the cache
        return list(self._cache[name])

    def hazard_types(self) -> List[HazardType]:
        """All hazard types, e.g. Wind or Thunderstorm."""
        return self._cached("types", lambda: [
            HazardType(
                id=item["id"],
                label=item.get("label", ""),
                labels=item.get("labelMulti") or {},
                icon_url=item.get("iconUrl"),
            )
            for item in self._get("types", "types")
        ])

    def awareness_levels(self) -> List[AwarenessLevel]:
        """All awareness levels, from least to most severe."""
        levels = self._cached("levels", lambda: [
            AwarenessLevel(
                id=item["id"],
                name=item.get("name", ""),
                label=item.get("label", ""),
                labels=item.get("labelMulti") or {},
                color=item.get("color", ""),
                rank=item.get("rank", 0),
            )
            for item in self._get("levels", "levels")
        ])
        return sorted(levels, key=lambda level: level.rank)

    def regions(self) -> List[Region]:
        """All countries covered by MeteoAlarm."""
        return self._cached("regions", lambda: [
            Region(
                code=item["code"],
                name=item.get("name", ""),
                active=bool(item.get("active")),
                bbox=item.get("bb") or [],
            )
            for item in self._get("regions", "regions")
        ])

    def logos(self) -> List[Logo]:
        """Logos of the national meteorological services."""
        return self._cached("logos", lambda: [
            Logo(met_service_id=item["metServiceId"], logo_url=item.get("logoUrl", ""))
            for item in self._get("logos", "logos")
        ])

    def geocodes(self) -> List[Geocode]:
        """All geocodes. Takes one request per 100 geocodes."""
        return self._cached("geocodes", lambda: [
            Geocode(
                uuid=item["uuid"],
                type=item.get("type", ""),
                code=item.get("code", ""),
                name=item.get("name", ""),
                feature_url=item.get("feature_url"),
                updated_at=_parse_datetime(item.get("updated_at")),
            )
            for item in self._get_all_pages("geocodes", "geocodes")
        ])

    def geocode_aliases(self) -> List[GeocodeAlias]:
        """All geocode aliases. Takes one request per 100 aliases."""
        return self._cached("geocode-aliases", lambda: [
            GeocodeAlias(
                uuid=item["uuid"],
                type=item.get("type", ""),
                code=item.get("code", ""),
                geocode_uuid=item.get("geocode_uuid", ""),
                geocode_type=item.get("geocode_type", ""),
                geocode_code=item.get("geocode_code", ""),
                geocode_name=item.get("geocode_name", ""),
                geocode_feature_url=item.get("geocode_feature_url"),
                updated_at=_parse_datetime(item.get("updated_at")),
            )
            for item in self._get_all_pages("geocode-aliases", "geocodeAliases")
        ])

    def storms(self) -> List[Storm]:
        """Named storms and the warnings issued for them."""
        return self._cached("storms", lambda: [
            Storm(id=item["id"], name=item.get("name", ""), warnings=item.get("warnings") or [])
            for item in self._get("storms", "storms")
        ])

    def hazard_type(self, id: Any) -> Optional[HazardType]:
        """The hazard type with this ID, e.g. Alert.awareness_type."""
        return next((t for t in self.hazard_types() if str(t.id) == str(id).split(';')[0].strip()), None)

    def awareness_level(self, id: Any) -> Optional[AwarenessLevel]:
        """The awareness level with this ID, e.g. Alert.awareness_level."""
        return next((l for l in self.awareness_levels() if str(l.id) == str(id).split(';')[0].strip()), None)
