## Installation

## Installing with PIP
The MeteoAlarm Python package is available through [PyPI](https://pypi.org/project/meteoalarm/).

```bash
$ pip install meteoalarm
```

To receive [real-time notifications](mqtt) over MQTT, install the optional MQTT dependency ([paho-mqtt](https://pypi.org/project/paho-mqtt/)) as well:

```bash
$ pip install "meteoalarm[mqtt]"
```

## Installing from source
To install the MeteoAlarm Python package from the development source, clone the repository and install it locally.

```bash
git clone https://github.com/NiklasJordan/meteoalarm.git
cd meteoalarm
pip install .
# or, with the MQTT dependency
pip install ".[mqtt]"
```