import pytest
from datetime import datetime
import pytz
from unittest.mock import patch, mock_open
import json
import requests
from meteoalarm import MeteoAlarm, Alert, Regex
from meteoalarm.meteoalarm import DEFAULT_TIMEOUT
from re import error as PatternError

# Sample test data
SAMPLE_URLS_YAML = """
estonia: https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-estonia
denmark: https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-denmark
"""

SAMPLE_ATOM_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">
    <link href="https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-estonia" rel="self"/>
    <entry>
        <cap:geocode>
            <valueName>EMMA_ID</valueName>
            <value>EE013</value>
        </cap:geocode>
        <link href="https://feeds.meteoalarm.org/api/v1/warnings/feeds-estonia/ede7f627-1b35-4479-8168-1c6f71f0d304" type="application/cap+xml"/>
        <cap:areaDesc>Valga maakond</cap:areaDesc>
        <cap:event>STURMBÖEN</cap:event>
        <cap:sent>2025-02-04T10:45:01+00:00</cap:sent>
        <cap:expires>2025-02-05T10:36:06+00:00</cap:expires>
        <cap:effective>2025-02-04T10:46:01+00:00</cap:effective>
        <cap:onset>2025-02-04T10:45:01+00:00</cap:onset>
        <cap:certainty>Likely</cap:certainty>
        <cap:severity>Moderate</cap:severity>
        <cap:urgency>Immediate</cap:urgency>
    </entry>
</feed>"""

SAMPLE_CAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
    <identifier>2.49.0.0.233.0.EE2025020412450132</identifier>
    <sender>test@example.com</sender>
    <sent>2025-02-04T10:45:01+00:00</sent>
    <status>Actual</status>
    <msgType>Alert</msgType>
    <scope>Public</scope>
    <info>
        <language>en-EN</language>
        <category>Met</category>
        <event>Strong Wind</event>
        <urgency>Immediate</urgency>
        <severity>Moderate</severity>
        <certainty>Likely</certainty>
        <onset>2025-02-04T10:45:01+00:00</onset>
        <effective>2025-02-04T10:46:01+00:00</effective>
        <expires>2025-02-05T10:36:06+00:00</expires>
        <senderName>Test Agency</senderName>
        <headline>Strong Wind Warning</headline>
        <description>Test description in English</description>
        <web>http://example.com</web>
        <contact>Test Contact</contact>
        <parameter>
            <valueName>awareness_level</valueName>
            <value>2; yellow; Moderate</value>
        </parameter>
        <parameter>
            <valueName>awareness_type</valueName>
            <value>1; Wind</value>
        </parameter>
        <area>
            <areaDesc>Valga maakond</areaDesc>
            <geocode>
                <valueName>EMMA_ID</valueName>
                <value>EE013</value>
            </geocode>
        </area>
    </info>
    <info>
        <language>et-ET</language>
        <event>Tugev tuul</event>
        <headline>Tugeva tuule hoiatus</headline>
        <description>Test kirjeldus eesti keeles</description>
    </info>
</alert>"""

class MockResponse:
    def __init__(self, content, status_code=200):
        self.content = content.encode('utf-8')
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code != 200:
            raise Exception("HTTP Error")

@pytest.fixture
def mock_files(monkeypatch):
    """Mock file operations for configuration files."""
    def mock_file_open(*args, **kwargs):
        if 'MeteoAlarm_urls.yaml' in str(args[0]):
            return mock_open(read_data=SAMPLE_URLS_YAML)(*args, **kwargs)
        elif 'geocodes.json' in str(args[0]):
            return mock_open(read_data=json.dumps({"features": []}))(*args, **kwargs)
        return mock_open()(*args, **kwargs)

    monkeypatch.setattr('builtins.open', mock_file_open)
    return mock_file_open

@pytest.fixture
def mock_requests(monkeypatch):
    """Mock HTTP requests."""
    def mock_get(url, **kwargs):
        if 'feeds/meteoalarm-legacy-atom' in url:
            return MockResponse(SAMPLE_ATOM_FEED)
        elif 'warning' in url or 'feeds-estonia' in url:
            return MockResponse(SAMPLE_CAP_XML)
        return MockResponse("", 404)

    monkeypatch.setattr('requests.get', mock_get)
    return mock_get

def test_requests_use_timeout(mock_files, monkeypatch):
    """Every request gets a timeout, so a stalled server can't hang the caller."""
    timeouts = []

    def recording_get(url, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        raise requests.exceptions.Timeout("simulated")

    monkeypatch.setattr("requests.get", recording_get)
    # One request for the feed list, one for the Estonian feed
    MeteoAlarm(["estonia"])
    assert timeouts == [DEFAULT_TIMEOUT] * 2

    timeouts.clear()
    MeteoAlarm(["estonia"], timeout=3)
    assert timeouts == [3] * 2

    with pytest.raises(TypeError):
        MeteoAlarm(["estonia"], 3)


def test_initialization(mock_files, mock_requests):
    """Test basic initialization of MeteoAlarm."""
    alarm = MeteoAlarm(['estonia'])
    assert len(alarm) > 0
    assert isinstance(alarm[0], Alert)

def test_error_handling(mock_files):
    """Test error handling for invalid countries."""
    with pytest.raises(ValueError, match="No URL configuration found for country: invalid_country"):
        MeteoAlarm(['invalid_country'])

def test_empty_country_list(mock_files):
    """Test initialization with empty country list."""
    with pytest.raises(ValueError, match="No countries provided"):
        MeteoAlarm([])

def test_none_country_list(mock_files):
    """Test initialization with None as country list."""
    with pytest.raises(ValueError, match="Countries list cannot be None"):
        MeteoAlarm(None)

def test_invalid_country_type(mock_files):
    """Test initialization with invalid country type."""
    with pytest.raises(ValueError, match="Countries must be provided as a list"):
        MeteoAlarm("estonia")

def test_available_languages(mock_files, mock_requests):
    """Test available languages across all warnings."""
    alarm = MeteoAlarm(['estonia'])
    languages = alarm.available_languages()

    assert isinstance(languages, set)
    assert len(languages) > 0
    assert "en-EN" in languages
    assert "et-ET" in languages

def test_filter_warnings(mock_files, mock_requests):
    """Test warning filtering."""
    alarm = MeteoAlarm(['estonia'])
    filtered = alarm.filter(severity="Moderate")
    assert isinstance(filtered, list)
    assert len(filtered) > 0

    for warning in filtered:
        assert warning.severity == "Moderate"

    # Test filtering by non-existent severity
    filtered = alarm.filter(severity="NonExistent")
    assert isinstance(filtered, list)
    assert len(filtered) == 0

    # Test filtering by multiple criteria
    filtered = alarm.filter(severity="Moderate", urgency="Immediate")
    assert isinstance(filtered, list)
    for warning in filtered:
        assert warning.severity == "Moderate"
        assert warning.urgency == "Immediate"
        
    # Test filtering with regex
    filtered = alarm.filter(area=Regex("Valga"))
    assert isinstance(filtered, list)
    for warning in filtered:
        assert any("Valga" in area for area in warning.area.values())
        
    # Test filtering with invalid regex
    with pytest.raises(PatternError):
        filtered = alarm.filter(area=Regex(r"(\d{3}"))  # Invalid regex
        
    # Test filtering with datetime
    start_time = datetime(2025, 2, 4, 10, 0, 0, tzinfo=pytz.UTC)
    filtered = alarm.filter(onset=start_time)
    
    # Test filtering with string isoformat datetime
    filtered = alarm.filter(onset="2025-02-04T10:45:01+00:00")

def test_warning_string_representation(mock_files, mock_requests):
    """Test string representation of warnings."""
    alarm = MeteoAlarm(['estonia'])
    warning = alarm[0]
    str_repr = str(warning)
    assert "Weather Warning for" in str_repr
    assert warning.severity in str_repr

def test_case_insensitive_country(mock_files, mock_requests):
    """Test that country names are case insensitive."""
    alarm = MeteoAlarm(['ESTONIA'])
    assert len(alarm) > 0

def test_invalid_xml(mock_files, mock_requests, monkeypatch):
    """Test handling of invalid XML content."""
    def mock_get_invalid(url, **kwargs):
        return MockResponse("<invalid><xml>", 200)
    monkeypatch.setattr('requests.get', mock_get_invalid)
    alarm = MeteoAlarm(['estonia'])
    assert len(alarm) == 0

def test_missing_fields_xml(mock_files, mock_requests, monkeypatch):
    """Test handling of XML with missing required fields."""
    SAMPLE_INVALID_CAP_XML = """<?xml version=\"1.0\" encoding=\"UTF-8\"?>
    <alert xmlns=\"urn:oasis:names:tc:emergency:cap:1.2\">
        <identifier>2.49.0.0.233.0.EE2025020412450132</identifier>
        <info>
            <language>en-EN</language>
            <category>Met</category>
            <event>Strong Wind</event>
        </info>
    </alert>"""
    def mock_get_missing_fields(url, **kwargs):
        return MockResponse(SAMPLE_INVALID_CAP_XML, 200)
    monkeypatch.setattr('requests.get', mock_get_missing_fields)
    alarm = MeteoAlarm(['estonia'])
    assert len(alarm) == 0

def test_multiple_warnings(mock_files, mock_requests, monkeypatch):
    """Test handling of multiple warnings in a single feed."""
    SAMPLE_MULTIPLE_ATOM_FEED = """<?xml version=\"1.0\" encoding=\"UTF-8\"?>
    <feed xmlns=\"http://www.w3.org/2005/Atom\" xmlns:cap=\"urn:oasis:names:tc:emergency:cap:1.2\">
        <entry>
            <link href=\"https://feeds.meteoalarm.org/api/v1/warnings/feeds-estonia/ede7f627-1b35-4479-8168-1c6f71f0d304\" type=\"application/cap+xml\"/>
        </entry>
        <entry>
            <link href=\"https://feeds.meteoalarm.org/api/v1/warnings/feeds-estonia/ede7f627-1b35-4479-8168-1c6f71f0d305\" type=\"application/cap+xml\"/>
        </entry>
    </feed>"""
    def mock_get_multiple_warnings(url, **kwargs):
        if 'feeds/meteoalarm-legacy-atom' in url:
            return MockResponse(SAMPLE_MULTIPLE_ATOM_FEED)
        return MockResponse(SAMPLE_CAP_XML)
    monkeypatch.setattr('requests.get', mock_get_multiple_warnings)
    alarm = MeteoAlarm(['estonia'])
    assert len(alarm) == 2

def test_filter_by_date(mock_files, mock_requests):
    """Test filtering warnings by date."""
    alarm = MeteoAlarm(['estonia'])
    filtered = alarm.filter(onset="2025-02-04T10:45:01+00:00")
    assert isinstance(filtered, list)
    assert len(filtered) > 0
    for warning in filtered:
        assert warning.onset == datetime.fromisoformat("2025-02-04T10:45:01+00:00")
    # Test filtering by non-existent date
    filtered = alarm.filter(onset="2020-01-01T00:00:00+00:00")
    assert isinstance(filtered, list)
    assert len(filtered) == 0

def freeze_now(monkeypatch, now):
    """Make datetime.now() in the library return a fixed time."""
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)
    monkeypatch.setattr('meteoalarm.meteoalarm.datetime', FrozenDatetime)

def test_active_warnings(mock_files, mock_requests, monkeypatch):
    """Test active warnings method."""
    alarm = MeteoAlarm(['estonia'])
    # The sample warning runs from 2025-02-04T10:45:01 to 2025-02-05T10:36:06
    freeze_now(monkeypatch, datetime(2025, 2, 4, 12, 0, tzinfo=pytz.UTC))
    active = alarm.active_warnings()
    assert isinstance(active, list)
    assert len(active) == 1

    freeze_now(monkeypatch, datetime(2025, 2, 4, 10, 0, tzinfo=pytz.UTC))
    assert alarm.active_warnings() == []

    freeze_now(monkeypatch, datetime(2025, 2, 6, tzinfo=pytz.UTC))
    assert alarm.active_warnings() == []