import json
from datetime import datetime, timezone

import pytest
import requests

from meteoalarm import AuthenticationError, MeteoAlarmMetadata, RateLimitError
from meteoalarm.metadata import METADATA_URL

# Shaped like the examples in https://api.meteoalarm.org/metadata/v1/docs/openapi.yaml
RESPONSES = {
    "types": {"types": [
        {"id": 1, "label": "Wind", "labelMulti": {"en": "Wind", "de": "Wind", "fr": "Vent"},
         "iconUrl": "https://cms-visualization.meteoalarm.org/content/assets/1.svg"},
        {"id": 2, "label": "Snow/Ice", "labelMulti": {"en": "Snow/Ice", "de": "Schnee/Eis"}},
    ]},
    "levels": {"levels": [
        {"id": 3, "color": "#ff9900", "name": "Severe", "label": "Severe", "labelMulti": {"de": "Schwer"}, "rank": 30},
        {"id": 2, "color": "#ffff00", "name": "Moderate", "label": "Moderate", "labelMulti": {"de": "Mäßig"}, "rank": 20},
    ]},
    "regions": {"regions": [
        {"code": "AT", "name": "Austria", "active": True,
         "bb": [[9.47, 46.37], [9.47, 49.02], [17.17, 49.02], [17.17, 46.37], [9.47, 46.37]]},
    ]},
    "logos": {"logos": [
        {"metServiceId": "2.49.0.3.0.AT", "logoUrl": "https://cms-visualization.meteoalarm.org/content/assets/geosphere_austria.svg"},
    ]},
    "storms": {"storms": [
        {"id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890", "name": "Example Storm",
         "warnings": ["f47ac10b-58cc-4372-a567-0e02b2c3d479"]},
    ]},
}

GEOCODE_PAGES = [
    {"geocodes": [{"uuid": "u1", "type": "NUTS", "code": "AT1", "name": "Ostösterreich",
                   "feature_url": "https://storage.example.com/geocodes/u1.geojson", "updated_at": "2024-01-15T10:30:00Z"}],
     "meta": {"page": 1, "page_size": 100, "total": 2, "total_pages": 2}},
    {"geocodes": [{"uuid": "u2", "type": "NUTS", "code": "AT2", "name": "Südösterreich",
                   "feature_url": None, "updated_at": "2024-01-15T10:30:00Z"}],
     "meta": {"page": 2, "page_size": 100, "total": 2, "total_pages": 2}},
]

ALIAS_PAGE = {"geocodeAliases": [{
    "uuid": "a1", "type": "NUTS", "code": "AT1X", "geocode_uuid": "u1", "geocode_type": "NUTS",
    "geocode_code": "AT1", "geocode_name": "Ostösterreich", "geocode_feature_url": None,
    "updated_at": "2024-01-15T10:30:00Z"}], "meta": {"page": 1, "total_pages": 1}}


class Response:
    def __init__(self, data=None, status_code=200, headers=None):
        self._data = data
        self.status_code = status_code
        self.headers = headers or {}
        self.text = json.dumps(data) if data is not None else ""

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def metadata_api(monkeypatch):
    state = {"calls": [], "status": 200, "headers": {}}

    def get(url, params=None, headers=None, timeout=None):
        state["calls"].append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if state["status"] != 200:
            return Response({"error": "nope"}, state["status"], state["headers"])
        path = url[len(METADATA_URL):]
        if path == "geocodes":
            return Response(GEOCODE_PAGES[params["page"] - 1])
        if path == "geocode-aliases":
            return Response(ALIAS_PAGE)
        return Response(RESPONSES[path])

    monkeypatch.setattr(requests, "get", get)
    return state


def test_token_required():
    with pytest.raises(ValueError):
        MeteoAlarmMetadata("")


def test_hazard_types(metadata_api):
    types = MeteoAlarmMetadata("secret", timeout=4).hazard_types()
    assert [t.label for t in types] == ["Wind", "Snow/Ice"]
    assert types[0].get_label("fr") == "Vent"
    assert types[1].get_label("fr") == "Snow/Ice"
    assert types[0].icon_url.endswith("/1.svg")

    call = metadata_api["calls"][0]
    assert call["url"] == METADATA_URL + "types"
    assert call["headers"]["Authorization"] == "Bearer secret"
    assert call["timeout"] == 4


def test_awareness_levels_sorted_by_rank(metadata_api):
    levels = MeteoAlarmMetadata("secret").awareness_levels()
    assert [(l.name, l.color) for l in levels] == [("Moderate", "#ffff00"), ("Severe", "#ff9900")]
    assert levels[0].get_label("de") == "Mäßig"


def test_lookup_by_alert_values(metadata_api):
    metadata = MeteoAlarmMetadata("secret")
    # Alert.awareness_level and awareness_type hold the leading number, the API values also have names
    assert metadata.awareness_level("3").name == "Severe"
    assert metadata.awareness_level("2; yellow; Moderate").color == "#ffff00"
    assert metadata.hazard_type("1; Wind").label == "Wind"
    assert metadata.hazard_type(99) is None


def test_regions(metadata_api):
    region = MeteoAlarmMetadata("secret").regions()[0]
    assert (region.code, region.name, region.active) == ("AT", "Austria", True)
    geometry = json.loads(region.geometry)
    assert geometry["type"] == "Polygon"
    assert geometry["coordinates"][0][0] == [9.47, 46.37]


def test_logos_and_storms(metadata_api):
    metadata = MeteoAlarmMetadata("secret")
    assert metadata.logos()[0].met_service_id == "2.49.0.3.0.AT"
    storm = metadata.storms()[0]
    assert storm.name == "Example Storm"
    assert storm.warnings == ["f47ac10b-58cc-4372-a567-0e02b2c3d479"]


def test_geocodes_read_every_page(metadata_api):
    geocodes = MeteoAlarmMetadata("secret").geocodes()
    assert [g.code for g in geocodes] == ["AT1", "AT2"]
    assert geocodes[0].updated_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
    assert geocodes[1].feature_url is None
    assert [c["params"]["page"] for c in metadata_api["calls"]] == [1, 2]


def test_geocode_aliases(metadata_api):
    alias = MeteoAlarmMetadata("secret").geocode_aliases()[0]
    assert (alias.code, alias.geocode_code, alias.geocode_name) == ("AT1X", "AT1", "Ostösterreich")


def test_results_are_kept(metadata_api):
    metadata = MeteoAlarmMetadata("secret")
    metadata.hazard_types().clear()
    assert len(metadata.hazard_types()) == 2
    metadata.hazard_type("1")
    assert len(metadata_api["calls"]) == 1


def test_invalid_token(metadata_api):
    metadata_api["status"] = 401
    with pytest.raises(AuthenticationError):
        MeteoAlarmMetadata("wrong").regions()


def test_daily_limit(metadata_api):
    metadata_api["status"] = 429
    metadata_api["headers"] = {"X-RateLimit-Reset": str(int(datetime.now(timezone.utc).timestamp()) + 86400)}
    with pytest.raises(RateLimitError, match="used up until"):
        MeteoAlarmMetadata("secret").regions()
