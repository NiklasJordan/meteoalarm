"""Real-time warning notifications from the MeteoAlarm MQTT API.

See https://api.meteoalarm.org/mqtt for the API documentation. This module
needs the optional paho-mqtt dependency: pip install "meteoalarm[mqtt]"
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, List, Optional, Union
import json
import logging
import queue
import ssl

import requests

from .countries import COUNTRY_NAMES
from .meteoalarm import DEFAULT_TIMEOUT, Alert, MeteoAlarm

try:
    import paho.mqtt.client as paho
except ImportError:  # pragma: no cover - exercised only without the extra
    paho = None

logger = logging.getLogger(__name__)

# Constants
MQTT_HOST = "api.meteoalarm.org"
MQTT_PORT = 8883
MQTT_USERNAME = "api"
TOPIC_PREFIX = "warnings-"
ALL_COUNTRIES = "ALL"

# Country codes with their own topic on the broker
COUNTRY_CODES = {
    "AD", "AT", "BA", "BE", "BG", "CH", "CY", "CZ", "DE", "DK", "EE", "ES",
    "FI", "FR", "GR", "HR", "HU", "IE", "IL", "IS", "IT", "LT", "LU", "LV",
    "MD", "ME", "MK", "MT", "NL", "NO", "PL", "PT", "RO", "RS", "SE", "SI",
    "SK", "UA", "UK",
}


def _parse_datetime(dt_str: Optional[str]) -> Optional[datetime]:
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
    except ValueError:
        return None


@dataclass
class Notification:
    """A single warning notification received over MQTT.

    The broker sends a GeoJSON Feature per warning. Its geometry is only the
    bounding box of the warning area; the full warning (CAP XML) and the exact
    shape are linked from links.
    """
    id: str
    alert_id: str
    country_code: str
    datetime: Optional[datetime]
    pubtime: Optional[datetime]
    referenced_alert_ids: List[str]
    geometry: Optional[str]
    links: Dict[str, str]
    properties: Dict[str, Any]
    topic: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_payload(cls, payload: Union[str, bytes, Dict[str, Any]], topic: Optional[str] = None) -> "Notification":
        """Create a Notification from an MQTT message payload."""
        feature = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
        if feature.get("type") != "Feature":
            raise ValueError("MQTT payload is not a GeoJSON Feature")

        properties = feature.get("properties") or {}
        geometry = feature.get("geometry")
        return cls(
            id=feature.get("id", ""),
            alert_id=properties.get("alertId", ""),
            country_code=properties.get("countryCode", ""),
            datetime=_parse_datetime(properties.get("datetime")),
            pubtime=_parse_datetime(properties.get("pubtime")),
            referenced_alert_ids=properties.get("referencedAlertIds") or [],
            geometry=json.dumps(geometry) if geometry else None,
            links={link["rel"]: link["href"] for link in feature.get("links", []) if "rel" in link and "href" in link},
            properties=properties,
            topic=topic,
            raw=feature,
        )

    @property
    def cap_url(self) -> Optional[str]:
        """URL of the full warning in CAP XML format."""
        return self.links.get("canonical") or self.links.get("xml")

    @property
    def geometry_url(self) -> Optional[str]:
        """URL of a GeoJSON file with the exact shape of the warning area."""
        return self.links.get("geometry")

    def fetch_alert(self, *, timeout: float = DEFAULT_TIMEOUT) -> Optional[Alert]:
        """Download the full warning and return it as an Alert.

        Returns None if the warning can't be parsed.
        """
        if not self.cap_url:
            raise ValueError(f"Notification {self.id} has no link to the CAP warning")
        response = requests.get(self.cap_url, timeout=timeout)
        response.raise_for_status()
        return _cap_parser().parse(response.content, self.country_code)


class _CapParser(MeteoAlarm):
    """Reuses MeteoAlarm's CAP parsing without fetching the Atom feeds."""

    def __init__(self):
        self.geocodes = self._load_geocodes()

    def parse(self, xml_content: Union[str, bytes], country: str) -> Optional[Alert]:
        return self._parse_warning_xml(xml_content, country)


_parser: Optional[_CapParser] = None


def _cap_parser() -> _CapParser:
    # Loading the geocodes is slow, so only do it once
    global _parser
    if _parser is None:
        _parser = _CapParser()
    return _parser


def _resolve_topic(country: str) -> str:
    """Turn a country name or code into an MQTT topic."""
    code = COUNTRY_NAMES.get(country.lower(), country.upper())
    if code == "GB":
        code = "UK"
    if code != ALL_COUNTRIES and code not in COUNTRY_CODES:
        raise ValueError(f"No MQTT topic for country: {country}")
    return TOPIC_PREFIX + code


class MeteoAlarmMQTT:
    def __init__(
        self,
        token: str,
        countries: Optional[List[str]] = None,
        *,
        on_warning: Optional[Callable[[Notification], None]] = None,
        host: str = MQTT_HOST,
        port: int = MQTT_PORT,
        client_id: str = "",
        keepalive: int = 60,
    ):
        """Subscribe to real-time warning notifications.

        token is the API token issued by MeteoAlarm (https://api.meteoalarm.org/register).
        countries takes the same country names as MeteoAlarm(...) or ISO codes
        such as "AT"; leave it out to receive warnings for all countries.
        on_warning is called with a Notification for every new warning.
        """
        if paho is None:
            raise ImportError(
                "MeteoAlarmMQTT needs paho-mqtt. Install it with: pip install \"meteoalarm[mqtt]\""
            )
        if not token:
            raise ValueError("An API token is required for the MeteoAlarm MQTT API")
        if countries is not None and not isinstance(countries, list):
            raise ValueError("Countries must be provided as a list")
        if countries is not None and not countries:
            raise ValueError("No countries provided")

        self.topics = sorted({_resolve_topic(c) for c in countries or [ALL_COUNTRIES]})
        # warnings-ALL already carries every country, so the others would only add duplicates
        if TOPIC_PREFIX + ALL_COUNTRIES in self.topics:
            self.topics = [TOPIC_PREFIX + ALL_COUNTRIES]

        self.on_warning = on_warning
        self.host = host
        self.port = port
        self.keepalive = keepalive
        self._queue: Optional["queue.Queue[Notification]"] = None

        self._client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=client_id)
        self._client.username_pw_set(MQTT_USERNAME, token)
        self._client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message
        self._client.on_disconnect = self._on_disconnect

    @property
    def client(self) -> "paho.Client":
        """The underlying paho-mqtt client, for advanced configuration."""
        return self._client

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logger.error("Connecting to the MeteoAlarm MQTT API failed: %s", reason_code)
            return
        # Subscribe here so the subscriptions come back after a reconnect
        client.subscribe([(topic, 0) for topic in self.topics])

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            logger.warning("Disconnected from the MeteoAlarm MQTT API: %s", reason_code)

    def _on_message(self, client, userdata, message):
        try:
            notification = Notification.from_payload(message.payload, topic=message.topic)
        except (ValueError, TypeError, KeyError) as e:
            logger.warning("Skipping invalid MQTT message on %s: %s", message.topic, e)
            return

        if self._queue is not None:
            self._queue.put(notification)
        if self.on_warning is not None:
            try:
                self.on_warning(notification)
            except Exception:
                # Keep the network loop alive if the user's callback fails
                logger.exception("on_warning raised an exception")

    def connect(self) -> None:
        """Connect to the broker. Subscribing happens once connected."""
        self._client.connect(self.host, self.port, self.keepalive)

    def loop_forever(self) -> None:
        """Connect and process notifications until disconnect() is called.

        Blocks the calling thread and reconnects automatically.
        """
        self.connect()
        self._client.loop_forever()

    def start(self) -> None:
        """Connect and process notifications in a background thread."""
        self.connect()
        self._client.loop_start()

    def stop(self) -> None:
        """Disconnect and stop the background thread started by start()."""
        self._client.disconnect()
        self._client.loop_stop()

    def disconnect(self) -> None:
        """Disconnect from the broker. Ends loop_forever()."""
        self._client.disconnect()

    def listen(self, timeout: Optional[float] = None) -> Iterator[Notification]:
        """Connect and yield notifications as they arrive.

        If timeout is set, stops after that many seconds without a new
        notification. Disconnects when the loop ends.
        """
        self._queue = queue.Queue()
        self.start()
        try:
            while True:
                try:
                    yield self._queue.get(timeout=timeout)
                except queue.Empty:
                    return
        finally:
            self.stop()
            self._queue = None

    def __enter__(self) -> "MeteoAlarmMQTT":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
