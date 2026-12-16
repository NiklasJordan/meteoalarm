## Quickstart

```python
from meteoalarm import MeteoAlarm

# Initialize with one or more countries
warnings = MeteoAlarm(["estonia", "denmark"])

# Print all warnings
for warning in warnings:
    print(f"\nWarning for {warning.area["areaDesc"]} ({warning.country}):")
    print(f"Headline: {warning.get_headline("en-EN")}")
    print(f"Severity: {warning.severity}")
    print(f"Valid until: {warning.expires}")
```

### Countries

Countries are given by their English name with underscores instead of spaces, e.g. `"germany"`, `"czech_republic"` or `"united_kingdom"`. Upper or lower case doesn't matter.

The list of countries and their feeds is loaded from [feeds.meteoalarm.org](https://feeds.meteoalarm.org/) each time you create a `MeteoAlarm` object, so new countries are available without updating the package. The list is saved to `~/.cache/meteoalarm/MeteoAlarm_urls.yaml`. If the site can't be reached, the saved copy is used, and without a saved copy the list bundled with the package. To save it somewhere else, set the `METEOALARM_CACHE_DIR` environment variable.

```python
# All countries currently available
print(sorted(warnings.country_urls))
```

With `source="edr"` (see below), the feed list isn't loaded and `country_urls` is empty.

`MeteoAlarm` reads the warnings once, when it is created. To be notified about new warnings as they are issued, see [Real-time notifications](mqtt).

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

The library provides flexible filtering capabilities:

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