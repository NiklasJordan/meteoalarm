from datetime import datetime, timezone

import pytest
import requests

from meteoalarm import AuthenticationError, MeteoAlarm, QueryError, RateLimitError
from meteoalarm import api, edr
from test_meteoalarm import SAMPLE_CAP_XML

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def feature(cap, superseded_by=None, signature=""):
    """A warning feature shaped like a real EDR response."""
    url = f"https://storage.meteoalarm.org/api/warnings/{cap}.xml{signature}"
    return {
        "type": "Feature",
        "id": f"feature-{cap}",
        "geometry": {"type": "Polygon", "coordinates": [[[16.2, 48.1], [16.6, 48.1], [16.6, 48.3], [16.2, 48.1]]]},
        "links": [
            {"href": url, "rel": "canonical", "type": "application/xml"},
            {"href": f"https://storage.meteoalarm.org/api/warnings/{cap}.json", "rel": "json"},
        ],
        "properties": {"alertId": cap, "countryCode": "AT", "hubLink": url, "supersededByAlertId": superseded_by},
    }


def page(features, number=1, total=1):
    return {
        "type": "FeatureCollection",
        "features": features,
        "metadata": {"page": number, "page_size": 100, "total_count": len(features), "total_pages": total},
    }


class Response:
    def __init__(self, json_data=None, text="", status_code=200, headers=None):
        self._json = json_data
        self.headers = headers or {}
        self.text = text
        self.content = text.encode("utf-8")
        self.status_code = status_code

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def edr_api(monkeypatch):
    """Serve EDR pages and CAP warnings; records every request."""
    state = {"pages": [page([])], "caps": {}, "calls": [], "status": 200}

    def get(url, params=None, headers=None, timeout=None):
        state["calls"].append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if url.startswith(edr.EDR_URL):
            if state.get("limited"):
                state["limited"] -= 1
                return Response(status_code=429, headers=state["limit_headers"])
            if state["status"] != 200:
                return Response(text=state.get("body", ""), status_code=state["status"])
            pages = state["pages"]
            if params["page"] > len(pages) or not pages[params["page"] - 1]["features"]:
                return Response(status_code=204)
            return Response(pages[params["page"] - 1])
        if url.endswith(".xml"):
            return Response(text=state["caps"].get(url, SAMPLE_CAP_XML))
        return Response(status_code=404)

    monkeypatch.setattr(requests, "get", get)
    return state


def edr_calls(state):
    return [c for c in state["calls"] if c["url"].startswith(edr.EDR_URL)]


def test_feeds_is_default(edr_api):
    alarm = MeteoAlarm(["austria"])
    assert alarm.source == "feeds"
    assert edr_calls(edr_api) == []


def test_edr_returns_alerts(edr_api):
    edr_api["pages"] = [page([feature("a"), feature("b")])]
    alarm = MeteoAlarm(["austria"], source="edr", token="secret", timeout=5)

    assert len(alarm) == 2
    assert alarm[0].headline["en-EN"] == "Strong Wind Warning"
    # Same country value as with the feeds: what the caller passed in
    assert alarm[0].country == "austria"

    call = edr_calls(edr_api)[0]
    assert call["url"] == edr.EDR_URL + "AT"
    assert call["headers"]["Authorization"] == "Bearer secret"
    assert call["timeout"] == 5


def test_one_alert_per_warning(edr_api):
    # One feature per language and area, with differently signed links to the same CAP XML
    edr_api["pages"] = [page([feature("a"), feature("a", signature="?Signature=2"), feature("b")])]
    alarm = MeteoAlarm(["austria"], source="edr", token="secret")
    cap_calls = [c["url"] for c in edr_api["calls"] if c["url"].endswith(".xml")]
    assert len(alarm) == 2
    assert cap_calls == [
        "https://storage.meteoalarm.org/api/warnings/a.xml",
        "https://storage.meteoalarm.org/api/warnings/b.xml",
    ]


def test_reads_every_page(edr_api):
    edr_api["pages"] = [page([feature("a")], 1, 2), page([feature("b")], 2, 2)]
    alarm = MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")
    assert [c["params"]["page"] for c in edr_calls(edr_api)] == [1, 2]
    assert len(alarm) == 2


def test_no_warnings(edr_api):
    # The API answers 204 No Content when nothing matches
    edr_api["pages"] = []
    assert len(MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")) == 0


def test_long_period_is_split_into_days(edr_api):
    edr_api["pages"] = [page([feature("a")])]
    # The same warning in every window counts once
    alarm = MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-03T12:00:00Z")
    assert [c["params"]["datetime"] for c in edr_calls(edr_api)] == [
        "2025-01-01T00:00:00Z/2025-01-02T00:00:00Z",
        "2025-01-02T00:00:00Z/2025-01-03T00:00:00Z",
        "2025-01-03T00:00:00Z/2025-01-03T12:00:00Z",
    ]
    assert len(alarm) == 1


def test_rejected_query_raises_with_reason(edr_api):
    edr_api["status"] = 400
    edr_api["body"] = '{"error":{"detail":"invalid sent_range: daterange must be less than 24 hours"}}'
    with pytest.raises(QueryError, match="less than 24 hours"):
        MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")


def test_current_warnings_skip_superseded_and_cancelled(edr_api):
    cancel = SAMPLE_CAP_XML.replace("<msgType>Alert", "<msgType>Cancel")
    edr_api["pages"] = [page([feature("old", superseded_by="new"), feature("new"), feature("cancel")])]
    edr_api["caps"]["https://storage.meteoalarm.org/api/warnings/cancel.xml"] = cancel

    alarm = MeteoAlarm(["austria"], source="edr", token="secret")

    assert len(alarm) == 1
    assert all("active" in c["params"] for c in edr_calls(edr_api))


def test_historical_warnings_keep_everything(edr_api):
    cancel = SAMPLE_CAP_XML.replace("<msgType>Alert", "<msgType>Cancel")
    edr_api["pages"] = [page([feature("old", superseded_by="new"), feature("new"), feature("cancel")])]
    edr_api["caps"]["https://storage.meteoalarm.org/api/warnings/cancel.xml"] = cancel

    alarm = MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")

    assert [w.msg_type for w in alarm] == ["Alert", "Alert", "Cancel"]
    params = edr_calls(edr_api)[0]["params"]
    assert params["datetime"] == "2025-01-01T00:00:00Z/2025-01-02T00:00:00Z"
    assert "active" not in params


def test_invalid_token_raises(edr_api):
    edr_api["status"] = 401
    with pytest.raises(AuthenticationError):
        MeteoAlarm(["austria"], source="edr", token="wrong")


def test_server_error_is_reported_not_raised(edr_api, capsys):
    edr_api["status"] = 500
    assert len(MeteoAlarm(["austria"], source="edr", token="secret")) == 0
    assert "Error fetching warnings for austria" in capsys.readouterr().out


@pytest.mark.parametrize("kwargs, message", [
    ({"source": "edr"}, "needs an API token"),
    ({"source": "api", "token": "secret"}, "Unknown source"),
    ({"start": "2025-01-01"}, "need source='edr'"),
    ({"source": "edr", "token": "secret", "start": "2025-02-01", "end": "2025-01-01"}, "start must be before end"),
    ({"source": "edr", "token": "secret", "start": "2025-01-01", "end": "2025-01-01"}, "start must be before end"),
])
def test_invalid_options(edr_api, kwargs, message):
    with pytest.raises(ValueError, match=message):
        MeteoAlarm(["austria"], **kwargs)


@pytest.mark.parametrize("country", ["andorra", "norway", "atlantis"])
def test_countries_without_edr_data(edr_api, country):
    with pytest.raises(ValueError, match="no warnings for country"):
        MeteoAlarm([country], source="edr", token="secret")


@pytest.mark.parametrize("country, code", [("Austria", "AT"), ("de", "DE"), ("united_kingdom", "UK"), ("GB", "UK")])
def test_country_codes(country, code):
    assert edr.country_code(country) == code


def test_current_warnings_query():
    queries = edr.query_params(now=NOW)
    # The last 7 days, one query per day, each limited to warnings in force from now on
    assert [q["datetime"] for q in queries] == [
        f"2026-12-{day:02d}T12:00:00Z/2026-12-{day + 1:02d}T12:00:00Z" for day in range(8, 15)
    ]
    assert {q["active"] for q in queries} == {"2026-12-15T12:00:00Z/2027-12-15T12:00:00Z"}


def test_period_query_defaults_and_timezones():
    # Without end: until now. Naive datetimes are UTC, others are converted
    queries = edr.query_params(start=datetime(2026, 12, 14), now=NOW)
    assert queries == [
        {"datetime": "2026-12-14T00:00:00Z/2026-12-15T00:00:00Z"},
        {"datetime": "2026-12-15T00:00:00Z/2026-12-15T12:00:00Z"},
    ]
    queries = edr.query_params(end="2019-01-01T14:00:00+02:00", now=NOW)
    assert queries == [{"datetime": "2019-01-01T00:00:00Z/2019-01-01T12:00:00Z"}]


def test_short_rate_limit_is_waited_out(edr_api, monkeypatch):
    sleeps = []
    monkeypatch.setattr(api.time, "sleep", sleeps.append)
    edr_api["pages"] = [page([feature("a")])]
    edr_api["limited"] = 2
    edr_api["limit_headers"] = {"Retry-After": "5"}

    alarm = MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")

    assert len(alarm) == 1
    assert sleeps == [pytest.approx(5, abs=1)] * 2


def test_used_up_quota_raises_with_reset_time(edr_api, monkeypatch):
    monkeypatch.setattr(api.time, "sleep", lambda s: pytest.fail("should not wait for a daily reset"))
    reset = int(datetime.now(timezone.utc).timestamp()) + 86400
    edr_api["limited"] = 1
    edr_api["limit_headers"] = {"X-RateLimit-Reset": str(reset)}

    with pytest.raises(RateLimitError) as error:
        MeteoAlarm(["austria"], source="edr", token="secret", start="2025-01-01", end="2025-01-02")
    assert error.value.reset == datetime.fromtimestamp(reset, timezone.utc)
    assert "used up until" in str(error.value)
