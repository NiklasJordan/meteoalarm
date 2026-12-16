---
sd_hide_title: true
---

# MeteoAlarm Python package

::::{grid}
:reverse:
:gutter: 3 4 4 4
:margin: 1 2 1 2

:::{grid-item}
:columns: 12 4 4 4

```{image} _static/meteoalarm-logo.png
:width: 200px
:class: sd-m-auto
:name: landing-page-logo
```

:::

:::{grid-item}
:columns: 12 8 8 8
:child-align: justify
:class: sd-fs-5

```{rubric} MeteoAlarm Python package
```

A Python package for accessing and filtering weather warnings from MeteoAlarm's CAP (Common Alerting Protocol) feeds. This package provides easy access to weather warnings across European countries through MeteoAlarm's official feeds, and real-time notifications for new warnings through the MeteoAlarm MQTT API.

:::

::::

```{rubric} Sponsor
```

::::{grid}
:gutter: 3

:::{grid-item}
:columns: 3 2 2 2

```{image} _static/geofare-icon.*
:alt: geofare
:width: 96px
:target: https://www.geofare.dk/
```

:::

:::{grid-item}
:columns: 9 10 10 10
:child-align: center

[geofare ApS](https://www.geofare.dk/) sponsors the development and maintenance of this library. geofare is a natural hazard and climate risk consultancy. It helps municipalities, planners and asset owners make decisions about flood risk, physical climate risk and other natural hazards, from flood modelling and risk assessments to early warnings and risk communication.

:::

::::

```{rubric} Features
```

- Access weather warnings for multiple European countries
- Past warnings back to 2019 via the MeteoAlarm EDR API (optional)
- Hazard types, awareness level colors, regions, geocodes and named storms via the MeteoAlarm Metadata API (optional)
- Filter warnings based on various attributes (severity, type, description, etc.)
- Support for multiple languages per warning
- Automatic parsing of CAP format warnings
- GeoJSON geometry support for warning areas
- Timezone-aware datetime handling
- Always up to date list of country feeds, with an offline fallback
- Real-time notifications for new warnings via the MeteoAlarm MQTT API (optional)

---

::::{grid} 1 2 2 3
:gutter: 1 1 1 2

:::{grid-item-card} {octicon}`markdown;1.5em;sd-mr-1` Installation
:link-type: ref

Learn how to install the package via PyPI or from source.

+++
[Learn more »](installation)
:::

:::{grid-item-card} {octicon}`plug;1.5em;sd-mr-1` Quickstart
:link-type: ref

Learn the basic components and how to query for desired warnings.

+++
[Learn more »](quickstart)
:::

:::{grid-item-card} {octicon}`tools;1.5em;sd-mr-1` MeteoAlarm's Warnings
:link-type: ref

Learn what MeteoAlarm warnings are, which information they contain and how to interpret them.

+++
[Learn more »](warnings)
:::

:::{grid-item-card} {octicon}`bell;1.5em;sd-mr-1` Real-time Notifications
:link-type: ref

Get notified as soon as a warning is issued, updated or cancelled.

+++
[Learn more »](mqtt)
:::

::::

---

```{rubric} License
```
This project is licensed under the MIT License - see the [LICENSE](https://github.com/NiklasJordan/meteoalarm/blob/main/LICENSE) file for details. Page and logo contains material from EUMETNET/MeteoAlarm (CC BY 4.0).

```{toctree}
:hidden:
```
