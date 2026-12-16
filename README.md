![MeteoAlarm Python package](https://github.com/NiklasJordan/meteoalarm/blob/main/docs/_static/meteoalarm-header.png)
---

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.14885078.svg)](https://doi.org/10.5281/zenodo.14885078) ![PyPI - Downloads](https://img.shields.io/pypi/dm/meteoalarm?label=PyPI%20Downloads&labelColor=blue&color=black&link=https%3A%2F%2Fpypi.org%2Fproject%2Fmeteoalarm%2F)

A Python package for accessing and filtering weather warnings from MeteoAlarm's CAP (Common Alerting Protocol) feeds. This package provides easy access to weather warnings across European countries through MeteoAlarm's official feeds.

## Features

- Access weather warnings for multiple European countries
- Past warnings back to 2019 via the MeteoAlarm EDR API (optional)
- Hazard types, awareness level colors, regions, geocodes and named storms via the MeteoAlarm Metadata API (optional)
- Filter warnings based on various attributes (severity, type, description, etc.)
- Support for multiple languages per warning
- Automatic parsing of CAP format warnings
- GeoJSON geometry support for warning areas
- Timezone-aware datetime handling
- Real-time notifications for new warnings via the MeteoAlarm MQTT API (optional)

## Installation

Install the package using pip:

```bash
pip install meteoalarm
```

## Quickstart

```python
from meteoalarm import MeteoAlarm

# Initialize with one or more countries
warnings = MeteoAlarm(["estonia", "denmark"])

# Print all warnings
for warning in warnings:
    print(f"""\nWarning for {warning.area["areaDesc"]} ({warning.country}):""")
    print(f"""Headline: {warning.get_headline("en-EN")}""")
    print(f"Severity: {warning.severity}")
    print(f"Valid until: {warning.expires}")
```

### Sources: Feeds or EDR API

By default, warnings come from MeteoAlarm's public [Atom feeds](https://feeds.meteoalarm.org/), which have the current warnings and need no registration.

Alternatively, they can come from the [MeteoAlarm EDR API](https://api.meteoalarm.org/edr/v1), which also has past warnings, back to 2019. It needs an API token, which you can request at [api.meteoalarm.org/register](https://api.meteoalarm.org/register). Both sources return the same `Alert` objects, so filtering works the same way.

```python
from datetime import datetime

# Current warnings from the EDR API
warnings = MeteoAlarm(["austria"], source="edr", token="<token>")

# Warnings sent in January 2025
warnings = MeteoAlarm(
    ["austria", "germany"],
    source="edr",
    token="<token>",
    start=datetime(2025, 1, 1),
    end=datetime(2025, 2, 1),
)
```

- `start` and `end` take `datetime` objects or ISO 8601 strings. Times without a time zone are taken as UTC. Leave out `end` for "until now".
- Without `start` and `end`, you get the warnings sent in the last 7 days that are in force now or later, in their latest version. The feeds can also contain warnings that have already expired; `active_warnings()` filters those out.
- A period contains every warning sent in it, including updates and cancellations; `msg_type` tells them apart (`Alert`, `Update` or `Cancel`).
- The EDR API has no data for Andorra and Norway.
- An invalid token raises `meteoalarm.AuthenticationError`.

The EDR API limits how many requests a token can make per day. The API answers at most 24 hours per query, in pages of 100 results, and each warning appears in dozens of results (one per language and area). A single day for a large country like Germany can take 30 requests or more, a busy summer day over 250. Start with short periods and few countries. When the limit is reached, `meteoalarm.RateLimitError` says when it resets; its `reset` attribute has the time.

### Filtering Warnings

The package provides flexible filtering capabilities:

```python
# Filter by severity
severe_warnings = warnings.filter(severity="Severe")

# Filter by description content (searches in all languages)
wind_warnings = warnings.filter(description="wind")

# Filter by multiple criteria
specific_warnings = warnings.filter(
    country="estonia",
    severity="Moderate",
    awareness_type="2"
)

# Filter with meteoalarm.Regex
from meteoalarm import Regex
regex_warnings = warnings.filter(area=Regex(r"^Orange.*"))

# Filter with datetime.datatime objects
from datetime import datetime
active_warnings = warnings.filter(onset=datetime.now())

# Filter with ISO 8601 date strings
active_warnings_iso = warnings.filter(onset="2024-12-31T23:59:59Z")

# filter() returns a list, so combine criteria in one call instead of chaining.
# awareness_type is a number (1 = Wind); a plain "1" would also match 10 to 13
from meteoalarm import Regex
critical_wind = warnings.filter(awareness_type=Regex(r"^1\b"), severity="Severe")
```

### Multilingual Support

Warnings are available in multiple languages:

```python
# Get available languages for a warning
languages = warning.get_available_languages()

# Get warning information in specific language
english_headline = warning.get_headline("en-EN")
estonian_desc = warning.get_description("et-ET")
```

### Plotting the Warning Area

```python
from shapely.geometry import shape
import geopandas as gpd
import matplotlib.pyplot as plt
import contextily as ctx
import json

# Parse the GeoJSON string
geojson_dict = json.loads(warnings[0].geometry)

# Create geometry object
geometry = shape(geojson_dict)

# Create GeoDataFrame directly
gdf = gpd.GeoDataFrame(geometry=[geometry], crs="EPSG:4326")

# Convert to Web Mercator projection for contextily
gdf_web = gdf.to_crs(epsg=3857)

# Create plot
fig, ax = plt.subplots(figsize=(10, 10))
gdf_web.plot(ax=ax, alpha=0.5, color='red')

# Add background map
ctx.add_basemap(ax)

plt.axis('off')
plt.show()
```

### Warning Attributes
Each warning object contains the following attributes:

- category: Warning category
- event: Event type
- urgency: Urgency level
- severity: Severity level
- certainty: Certainty level
- onset: Start time (datetime object)
- effective: Effective time (datetime object)
- expires: Expiration time (datetime object)
- sender: Dictionary containing sender information
- headline: Dictionary of headlines in available languages
- description: Dictionary of descriptions in available languages
- awareness_level: Awareness level
- awareness_type: Type of weather warning
- area: Dictionary containing area description and EMMA_ID
- geometry: GeoJSON geometry of the warning area
- msg_type: Alert for a new warning, Update or Cancel for a change to an earlier one

### Real-time Notifications (MQTT)

Get notified as soon as a warning is issued, using the [MeteoAlarm MQTT API](https://api.meteoalarm.org/mqtt). This needs the optional MQTT dependency and an [API token](https://api.meteoalarm.org/register):

```bash
pip install "meteoalarm[mqtt]"
```

```python
from meteoalarm import MeteoAlarmMQTT

def on_warning(notification):
    print(f"New warning {notification.alert_id} for {notification.country_code}")
    alert = notification.fetch_alert()  # full warning as an Alert
    print(alert.get_headline("en-EN"))

# Leave out the countries to receive warnings for all of them
client = MeteoAlarmMQTT("<token>", ["austria", "germany"], on_warning=on_warning)
client.loop_forever()
```

### Metadata

The [MeteoAlarm Metadata API](https://api.meteoalarm.org/metadata/v1) has the reference data behind the warnings. It needs the same API token as the EDR API:

```python
from meteoalarm import MeteoAlarmMetadata

metadata = MeteoAlarmMetadata("<token>")

for warning in warnings:
    level = metadata.awareness_level(warning.awareness_level)
    hazard = metadata.hazard_type(warning.awareness_type)
    print(hazard.get_label("de"), level.get_label("de"), level.color)

regions = metadata.regions()      # countries with bounding boxes
storms = metadata.storms()        # named storms and their warning IDs
geocodes = metadata.geocodes()    # all geocodes, one request per 100
```

## Requirements
- Python 3.7+
- requests
- pytz
- pyyaml
- paho-mqtt 2.0+ (optional, for MQTT)

## License
This project is licensed under the MIT License - see the LICENSE file for details.

## Contributing
Contributions are welcome! Please feel free to submit a Pull Request.

## Acknowledgments
- Data provided by MeteoAlarm
- Based on the CAP (Common Alerting Protocol) standard
