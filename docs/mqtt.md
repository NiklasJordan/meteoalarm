## Real-time notifications (MQTT)

`MeteoAlarm(...)` reads the current warnings once. To be notified as soon as a warning is issued, updated or cancelled, use `MeteoAlarmMQTT`. It connects to the [MeteoAlarm MQTT API](https://api.meteoalarm.org/mqtt).

### Installation

The MQTT client is optional and needs [paho-mqtt](https://pypi.org/project/paho-mqtt/):

```bash
pip install "meteoalarm[mqtt]"
```

You also need an API token from MeteoAlarm. Request one at <https://api.meteoalarm.org/register>.

### Receiving warnings

```python
from meteoalarm import MeteoAlarmMQTT

def on_warning(notification):
    print(f"New warning {notification.alert_id} for {notification.country_code}")

# Country names (as in MeteoAlarm(...)) or ISO codes; leave out for all countries
client = MeteoAlarmMQTT("<token>", ["austria", "DE"], on_warning=on_warning)
client.loop_forever()  # blocks; reconnects automatically
```

To keep your program running while notifications arrive, use `client.start()` and `client.stop()`, or a `with` block:

```python
with MeteoAlarmMQTT("<token>", on_warning=on_warning):
    ...  # notifications are handled in a background thread
```

You can also iterate over the notifications:

```python
for notification in MeteoAlarmMQTT("<token>", ["netherlands"]).listen():
    print(notification.alert_id)
```

`listen(timeout=60)` stops after 60 seconds without a new notification.

### Notification attributes

The broker sends a short notification per warning, not the full warning:

- id: Notification ID
- alert_id: ID of the warning
- country_code: Country code, e.g. `NL`
- datetime: Time the warning was issued (datetime object)
- pubtime: Time the notification was published (datetime object)
- referenced_alert_ids: Earlier warnings that this one updates or cancels
- geometry: GeoJSON bounding box of the warning area
- geometry_url: URL of a GeoJSON file with the exact warning area
- cap_url: URL of the full warning in CAP XML format
- links: All links of the notification, by `rel`
- properties: All properties as sent by the broker

To get the full warning as an `Alert`, the same object `MeteoAlarm(...)` returns, call `fetch_alert()`:

```python
def on_warning(notification):
    alert = notification.fetch_alert()
    print(alert.get_headline("en-EN"), alert.severity)
```

### Example

The notebook [Real-time warning notifications](examples/mqtt_notifications) shows a complete example: filtering notifications, fetching the full warnings and a web map that shows new warnings live.

### Advanced configuration

For other options, such as proxies or custom TLS settings, configure the underlying paho-mqtt client through `client.client` before connecting.
