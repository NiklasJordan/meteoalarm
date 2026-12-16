import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from meteoalarm import MeteoAlarmMQTT, Notification
from meteoalarm import mqtt
from test_meteoalarm import SAMPLE_CAP_XML

# Shortened from the sample message in https://api.meteoalarm.org/mqtt
SAMPLE_PAYLOAD = {
    "conformsTo": ["http://wis.wmo.int/spec/wnm/1/conf/core"],
    "geometry": {
        "coordinates": [[[5.3808, 53.424], [5.3808, 54.1644], [6.657, 54.1644], [6.657, 53.424], [5.3808, 53.424]]],
        "type": "Polygon",
    },
    "id": "550f08a8-c477-48e1-8821-557ceb8a62ab",
    "links": [
        {"href": "https://example.org/warnings/0231ef3c.xml", "rel": "canonical", "type": "application/xml"},
        {"href": "https://example.org/warnings/0231ef3c.json", "rel": "json", "type": "application/json"},
        {"href": "https://example.org/features/d96e68b3.geojson", "rel": "geometry", "type": "application/geo+json"},
    ],
    "properties": {
        "alertId": "0231ef3c-28bc-464b-aa85-f76069c48adc",
        "countryCode": "NL",
        "datetime": "2026-09-23T15:33:46Z",
        "pubtime": "2026-09-23T15:34:15.008852Z",
        "referencedAlertIds": ["d4ca9bd4-e8df-43fe-906a-7719ce0dc871"],
        "geometryType": "bbox",
    },
    "type": "Feature",
}


@pytest.fixture
def mock_paho():
    with patch.object(mqtt.paho, "Client") as client_cls:
        yield client_cls.return_value


def make_message(payload, topic="warnings-NL"):
    if not isinstance(payload, bytes):
        payload = json.dumps(payload).encode()
    return SimpleNamespace(topic=topic, payload=payload)


def test_notification_from_payload():
    n = Notification.from_payload(json.dumps(SAMPLE_PAYLOAD).encode(), topic="warnings-ALL")
    assert n.id == "550f08a8-c477-48e1-8821-557ceb8a62ab"
    assert n.alert_id == "0231ef3c-28bc-464b-aa85-f76069c48adc"
    assert n.country_code == "NL"
    assert n.datetime == datetime(2026, 9, 23, 15, 33, 46, tzinfo=timezone.utc)
    assert n.pubtime.tzinfo is not None
    assert n.referenced_alert_ids == ["d4ca9bd4-e8df-43fe-906a-7719ce0dc871"]
    assert json.loads(n.geometry)["type"] == "Polygon"
    assert n.cap_url == "https://example.org/warnings/0231ef3c.xml"
    assert n.geometry_url == "https://example.org/features/d96e68b3.geojson"
    assert n.topic == "warnings-ALL"


def test_notification_rejects_non_feature():
    with pytest.raises(ValueError):
        Notification.from_payload({"type": "FeatureCollection", "features": []})


def test_fetch_alert_parses_cap(monkeypatch):
    response = MagicMock(content=SAMPLE_CAP_XML.encode())
    get = MagicMock(return_value=response)
    monkeypatch.setattr(mqtt.requests, "get", get)

    alert = Notification.from_payload(SAMPLE_PAYLOAD).fetch_alert(timeout=3)

    get.assert_called_once_with("https://example.org/warnings/0231ef3c.xml", timeout=3)
    assert alert.identifier == "2.49.0.0.233.0.EE2025020412450132"
    assert alert.msg_type == "Alert"
    assert alert.country == "NL"
    assert alert.get_headline("en-EN") == "Strong Wind Warning"


def test_default_subscribes_to_all(mock_paho):
    client = MeteoAlarmMQTT("secret")
    assert client.topics == ["warnings-ALL"]
    mock_paho.username_pw_set.assert_called_once_with("api", "secret")
    mock_paho.tls_set.assert_called_once()


def test_country_names_and_codes(mock_paho):
    client = MeteoAlarmMQTT("secret", ["Austria", "de", "united_kingdom", "AT"])
    assert client.topics == ["warnings-AT", "warnings-DE", "warnings-UK"]


def test_all_replaces_other_topics(mock_paho):
    client = MeteoAlarmMQTT("secret", ["austria", "ALL"])
    assert client.topics == ["warnings-ALL"]


@pytest.mark.parametrize("countries", [["atlantis"], [], "austria"])
def test_invalid_countries(mock_paho, countries):
    with pytest.raises(ValueError):
        MeteoAlarmMQTT("secret", countries)


def test_token_required(mock_paho):
    with pytest.raises(ValueError):
        MeteoAlarmMQTT("")


def test_subscribes_on_connect(mock_paho):
    client = MeteoAlarmMQTT("secret", ["austria", "germany"])
    reason = SimpleNamespace(is_failure=False)
    client._on_connect(mock_paho, None, None, reason, None)
    mock_paho.subscribe.assert_called_once_with([("warnings-AT", 0), ("warnings-DE", 0)])


def test_no_subscribe_on_failed_connect(mock_paho):
    client = MeteoAlarmMQTT("secret")
    client._on_connect(mock_paho, None, None, SimpleNamespace(is_failure=True), None)
    mock_paho.subscribe.assert_not_called()


def test_on_warning_callback(mock_paho):
    received = []
    client = MeteoAlarmMQTT("secret", on_warning=received.append)
    client._on_message(mock_paho, None, make_message(SAMPLE_PAYLOAD))
    assert len(received) == 1
    assert received[0].topic == "warnings-NL"


def test_invalid_message_is_skipped(mock_paho):
    received = []
    client = MeteoAlarmMQTT("secret", on_warning=received.append)
    client._on_message(mock_paho, None, make_message(b"not json"))
    assert received == []


def test_callback_error_does_not_propagate(mock_paho):
    client = MeteoAlarmMQTT("secret", on_warning=MagicMock(side_effect=RuntimeError("boom")))
    client._on_message(mock_paho, None, make_message(SAMPLE_PAYLOAD))


def test_listen_yields_notifications(mock_paho):
    client = MeteoAlarmMQTT("secret")
    # Deliver a message as soon as the network loop starts
    mock_paho.loop_start.side_effect = lambda: client._on_message(mock_paho, None, make_message(SAMPLE_PAYLOAD))

    notifications = list(client.listen(timeout=0.01))

    assert [n.id for n in notifications] == [SAMPLE_PAYLOAD["id"]]
    mock_paho.connect.assert_called_once_with("api.meteoalarm.org", 8883, 60)
    mock_paho.disconnect.assert_called_once()
    mock_paho.loop_stop.assert_called_once()
