## Metadata

The [MeteoAlarm Metadata API](https://api.meteoalarm.org/metadata/v1) has the reference data behind the warnings: the names and icons of hazard types, the colors of awareness levels, the countries covered, the logos of the national meteorological services, geocodes and named storms.

It needs an API token, which you can request at [api.meteoalarm.org/register](https://api.meteoalarm.org/register).

```python
from meteoalarm import MeteoAlarmMetadata

metadata = MeteoAlarmMetadata("<token>")

for level in metadata.awareness_levels():
    print(level.name, level.color)
```

### Available data

| Method | Returns | Attributes |
|---|---|---|
| `hazard_types()` | `HazardType` | `id`, `label`, `labels` (by language), `icon_url`, `get_label(lang)` |
| `awareness_levels()` | `AwarenessLevel`, least to most severe | `id`, `name`, `label`, `labels`, `color`, `rank`, `get_label(lang)` |
| `regions()` | `Region` | `code`, `name`, `active`, `bbox`, `geometry` (GeoJSON) |
| `logos()` | `Logo` | `met_service_id`, `logo_url` |
| `geocodes()` | `Geocode` | `uuid`, `type`, `code`, `name`, `feature_url`, `updated_at` |
| `geocode_aliases()` | `GeocodeAlias` | `uuid`, `type`, `code`, and the `geocode_*` it stands for |
| `storms()` | `Storm` | `id`, `name`, `warnings` (warning IDs) |

### Labels and colors for warnings

`awareness_level()` and `hazard_type()` look up the entry for a warning's `awareness_level` and `awareness_type`, e.g. to show a warning in its official color and in the reader's language:

```python
from meteoalarm import MeteoAlarm, MeteoAlarmMetadata

metadata = MeteoAlarmMetadata("<token>")

for warning in MeteoAlarm(["germany"]):
    level = metadata.awareness_level(warning.awareness_level)
    hazard = metadata.hazard_type(warning.awareness_type)
    print(hazard.get_label("de"), level.get_label("de"), level.color)
```

### Requests and limits

Each list is requested once per `MeteoAlarmMetadata` object and then kept, so calling `awareness_level()` for every warning makes one request in total. Create a new object to get fresh data.

`geocodes()` and `geocode_aliases()` take one request per 100 entries.

The Metadata API shares its daily request limit with the [EDR API](quickstart). An invalid token raises `meteoalarm.AuthenticationError`, and a used-up limit raises `meteoalarm.RateLimitError` with the time it resets.
