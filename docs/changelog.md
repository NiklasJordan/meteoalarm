# Changelog

## Version 1.0.0 (2026/12/16)

* The list of country feeds is now loaded from https://feeds.meteoalarm.org/ and saved locally (`~/.cache/meteoalarm`, or `METEOALARM_CACHE_DIR`). If the site can't be reached, the saved copy is used, then the list bundled with the package
* Added Andorra
* `Alert.msg_type` tells new warnings (`Alert`) apart from updates (`Update`) and cancellations (`Cancel`)
* Real-time warning notifications from the MeteoAlarm MQTT API with `MeteoAlarmMQTT` (`pip install "meteoalarm[mqtt]"`)
* Warnings can come from the MeteoAlarm EDR API with `MeteoAlarm(countries, source="edr", token=...)`, including past warnings with `start` and `end`. The Atom feeds remain the default
* Reference data from the MeteoAlarm Metadata API with `MeteoAlarmMetadata`: hazard types, awareness levels with colors, regions, logos, geocodes and named storms
* [#11](https://github.com/NiklasJordan/meteoalarm/pull/11) - `MeteoAlarm(timeout=...)` limits how long each request waits (default 10 seconds)
* [#12](https://github.com/NiklasJordan/meteoalarm/pull/12) - Restored `active_warnings()`, fixed regex filters on Python before 3.13, and the tests run in CI on Python 3.10 to 3.14
* Fixed the filter examples in the README and documentation

## Version 0.3.0 (2026/06/09)

* [#3](https://github.com/NiklasJordan/meteoalarm/issues/3) - Ability to get all warnings from all countries
* [#4](https://github.com/NiklasJordan/meteoalarm/issues/4) - Fix encoding issue when loading files
* [#5](https://github.com/NiklasJordan/meteoalarm/issues/5) - Add support for regex filters
* [#6](https://github.com/NiklasJordan/meteoalarm/issues/6) - Fix missing triple quotes in README example

## Version 0.2.0 (2025/02/17)

### Features added

* [#1](https://github.com/NiklasJordan/meteoalarm/issues/1) - Support polygon geometry
* [#2](https://github.com/NiklasJordan/meteoalarm/issues/2) - Provide a function to show event title in english as default

### Additional enhancements

- Published a documentation: https://meteoalarm.readthedocs.io
