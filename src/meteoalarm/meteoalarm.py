from dataclasses import dataclass
from importlib import resources
from typing import Dict, List, Optional, Set, Union
import requests
import xml.etree.ElementTree as ET
from datetime import datetime
import pytz
import yaml
import json
from re import compile, Pattern
from html.parser import HTMLParser
from pathlib import Path
import logging
import os

from . import api, edr

logger = logging.getLogger(__name__)

# Constants
NAMESPACE_CAP = "urn:oasis:names:tc:emergency:cap:1.2"
NAMESPACE_ATOM = "http://www.w3.org/2005/Atom"
# Seconds to wait for MeteoAlarm to connect or send data, per request
DEFAULT_TIMEOUT = 10
# Where warnings come from: the Atom feeds, or the EDR API
SOURCE_FEEDS = "feeds"
SOURCE_EDR = "edr"
# Lists the Atom feed of every country
FEEDS_INDEX_URL = "https://feeds.meteoalarm.org/"
FEED_URL_PREFIX = "https://feeds.meteoalarm.org/feeds/"
# Keeps the country names this package has always used where the feed list names them differently
COUNTRY_ALIASES = {
    "united_kingdom_of_great_britain_and_northern_ireland": "united_kingdom",
}


def _cache_file() -> Path:
    """Where the feed list from the last successful request is saved."""
    cache_dir = os.environ.get("METEOALARM_CACHE_DIR")
    if not cache_dir:
        cache_dir = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "meteoalarm"
    return Path(cache_dir) / "MeteoAlarm_urls.yaml"


class _FeedIndexParser(HTMLParser):
    """Collects country names and feed URLs from the feeds.meteoalarm.org page.

    Each country is a row with a data-country attribute that contains a link
    to its Atom feed.
    """

    def __init__(self):
        super().__init__()
        self.urls: Dict[str, str] = {}
        self._country: Optional[str] = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "data-feed-row" in attrs and attrs.get("data-country"):
            self._country = attrs["data-country"].strip()
        elif tag == "a" and self._country and self._country not in self.urls:
            href = attrs.get("href") or ""
            if href.startswith(FEED_URL_PREFIX):
                self.urls[self._country] = href


@dataclass
class Regex:
    pattern: str
    compiled: Pattern

    def __init__(self, pattern: str):
        self.pattern = pattern
        self.compiled = compile(self.pattern)
        
    def get_regex(self) -> Pattern:
        return self.compiled

@dataclass
class Alert:
    identifier: str
    category: str
    event: Dict[str, str]
    urgency: str
    severity: str
    certainty: str
    onset: datetime
    effective: datetime
    expires: datetime
    sender: Dict[str, str]
    headline: Dict[str, str]
    description: Dict[str, str]
    awareness_level: str
    awareness_type: str
    area: Dict[str, str]
    country: str
    geometry: Optional[str] = None
    # Alert, Update or Cancel
    msg_type: Optional[str] = None

    def get_available_languages(self) -> List[str]:
        """Get list of available languages for this warning."""
        # Since both headline and description should have the same languages,
        # we can use either one
        return list(self.description.keys())

    def _get_localized_text(self, lang: str, text_dict: Dict[str, str]) -> Optional[str]:
        """
        Get text in specified language from a dictionary.
        If the language is not available, fallback to a language starting with 'en',
        or the first available language.
        """
        if lang not in text_dict:
            lang = next((lng for lng in text_dict if lng.startswith("en")), self.get_available_languages()[0])
        return text_dict.get(lang)
    
    def get_description(self, lang: str = "en") -> Optional[str]:
        """
        Get description in specified language.
        Returns None if language is not available.
        """
        return self._get_localized_text(lang, self.description)
    
    def get_headline(self, lang: str = "en") -> Optional[str]:
        """
        Get headline in specified language.
        Returns None if language is not available.
        """
        return self._get_localized_text(lang, self.headline)
    
    def get_event(self, lang: str = "en") -> Optional[str]:
        """
        Get event in specified language.
        Returns None if language is not available.
        """
        return self._get_localized_text(lang, self.event)

    def __str__(self) -> str:
        """String representation of the warning using English if available."""
        # Default to English, fallback to first available language
        lang = "en-EN"
        if lang not in self.get_available_languages():
            lang = self.get_available_languages()[0]

        return (f"Weather Warning for {self.area['areaDesc']} ({self.country})\n"
                f"Headline: {self.get_headline(lang)}\n"
                f"Severity: {self.severity}\n"
                f"Valid until: {self.expires}")
        
    def _in(self, filter_value: str|Regex, attr_value: str) -> bool:
        """
        Check if filter_value is in attr_value.
        If filter_value is a valid regex, use regex matching.
        """
        if isinstance(filter_value, Regex):
            return filter_value.get_regex().search(attr_value) is not None
        else:
            return filter_value.lower() in attr_value.lower()
        

    def matches_filter(self, **kwargs) -> bool:
        """Check if warning matches all filter criteria."""
        for field, filter in kwargs.items():
            if field in ['description', 'headline', 'sender', 'area'] and isinstance(filter, (str, Regex)):
                if not any(self._in(filter, v) for v in getattr(self, field).values()):
                    return False
            elif field in ['onset', 'effective', 'expires'] and isinstance(filter, (datetime, str)):
                if isinstance(filter, str):
                    try:
                        filter = datetime.fromisoformat(filter.replace('Z', '+00:00'))
                    except ValueError:
                        return False
                if getattr(self, field) != filter:
                    return False
            else:
                attr_value = getattr(self, field, None)
                if attr_value is None:
                    return False
                if isinstance(attr_value, str) and isinstance(filter, (str, Regex)):
                    if not self._in(filter, attr_value):
                        return False
                elif attr_value != filter:
                    return False
        return True


class MeteoAlarm:
    def __init__(
        self,
        countries: List[str],
        *,
        timeout: float = DEFAULT_TIMEOUT,
        source: str = SOURCE_FEEDS,
        token: Optional[str] = None,
        start: Optional[Union[datetime, str]] = None,
        end: Optional[Union[datetime, str]] = None,
    ):
        """Initialize and fetch weather warnings for specified countries.

        timeout is passed to every HTTP request, so a stalled server can't
        block forever.

        source is "feeds" (the default) for the current warnings from the
        public Atom feeds, or "edr" for the MeteoAlarm EDR API, which needs an
        API token and also has past warnings. With source="edr", start and
        end select the warnings sent in that period; without them, you get
        the current warnings.
        """
        if countries is None:
            raise ValueError("Countries list cannot be None")
        if not isinstance(countries, list):
            raise ValueError("Countries must be provided as a list")
        if not countries:
            raise ValueError("No countries provided")

        if source not in (SOURCE_FEEDS, SOURCE_EDR):
            raise ValueError(f"Unknown source: {source}. Use '{SOURCE_FEEDS}' or '{SOURCE_EDR}'")
        if source == SOURCE_FEEDS and (start is not None or end is not None):
            raise ValueError("start and end need source='edr'; the feeds only have current warnings")
        if source == SOURCE_EDR and not token:
            raise ValueError("source='edr' needs an API token")

        self.timeout = timeout
        self.source = source
        self.geocodes = self._load_geocodes()

        if source == SOURCE_EDR:
            # Check all countries before proceeding
            codes = {country: edr.country_code(country) for country in countries}
            self.country_urls = {}
            self._warnings = self._get_edr_warnings(codes, token, edr.query_params(start, end))
            return

        self.country_urls = self._load_urls()

        # Check all countries before proceeding
        for country in countries:
            if country.lower() not in self.country_urls:
                raise ValueError(f"No URL configuration found for country: {country}")

        self._warnings = self._get_all_warnings(countries)

    def __iter__(self):
        """Make the MeteoAlarm object directly iterable."""
        return iter(self._warnings)

    def __len__(self):
        """Return the number of warnings."""
        return len(self._warnings)

    def __getitem__(self, index):
        """Allow indexing of warnings."""
        return self._warnings[index]

    def __call__(self):
        """Allow the object to be called to return all warnings."""
        return self._warnings

    def _load_urls(self) -> Dict[str, str]:
        """Load country URLs from feeds.meteoalarm.org.

        Falls back to the list saved by the last successful request, then to
        the list bundled with the package.
        """
        try:
            urls = self._fetch_feed_urls()
        except Exception as e:
            logger.warning("Could not load the feed list from %s, using a saved copy: %s", FEEDS_INDEX_URL, e)
        else:
            self._save_cached_urls(urls)
            return urls

        cached = self._load_cached_urls()
        if cached:
            return cached

        try:
            path = resources.files('meteoalarm.assets').joinpath('MeteoAlarm_urls.yaml')
            with path.open('r' , encoding='utf-8') as file:
                return yaml.safe_load(file)
        except Exception as e:
            raise FileNotFoundError(f"Error loading country URLs configuration: {str(e)}")

    def _fetch_feed_urls(self) -> Dict[str, str]:
        """Read the country feeds listed on feeds.meteoalarm.org."""
        response = requests.get(FEEDS_INDEX_URL, timeout=self.timeout)
        response.raise_for_status()

        parser = _FeedIndexParser()
        parser.feed(response.text)
        if not parser.urls:
            raise ValueError("no feeds found on the page")

        urls = {}
        for country, url in parser.urls.items():
            key = "_".join(country.lower().split())
            urls[COUNTRY_ALIASES.get(key, key)] = url
        return urls

    def _load_cached_urls(self) -> Optional[Dict[str, str]]:
        try:
            with _cache_file().open('r', encoding='utf-8') as file:
                urls = yaml.safe_load(file)
        except (OSError, RuntimeError, yaml.YAMLError):
            return None
        return urls if isinstance(urls, dict) and urls else None

    def _save_cached_urls(self, urls: Dict[str, str]) -> None:
        try:
            path = _cache_file()
        except RuntimeError:  # no home directory
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write to a temporary file first so a crash can't leave a half-written cache
            tmp = path.with_suffix('.tmp')
            with tmp.open('w', encoding='utf-8') as file:
                yaml.safe_dump(urls, file, sort_keys=True)
            tmp.replace(path)
        except OSError as e:
            logger.warning("Could not save the feed list to %s: %s", path, e)

    def _load_geocodes(self) -> Dict[str, str]:
        """Load geocodes from JSON file."""
        try:
            path = resources.files('meteoalarm.assets').joinpath('geocodes.json')
            with path.open('r', encoding='utf-8') as file:
                data = json.load(file)
                geocodes = {}
                for feature in data['features']:
                    if feature['properties']['type'] == 'EMMA_ID':
                        emma_id = feature['properties']['code']
                        geometry = json.dumps(feature['geometry'])
                        geocodes[emma_id] = geometry
                return geocodes
        except Exception as e:
            raise FileNotFoundError(f"Error loading geocodes: {str(e)}")

    def _parse_datetime(self, dt_str: Optional[str]) -> Optional[datetime]:
        """Parse datetime string to datetime object with proper error handling."""
        if not dt_str:
            return None
        try:
            dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
            return dt.astimezone(pytz.UTC)
        except (ValueError, AttributeError):
            return None

    def _get_parameter_value(self, info: ET.Element, param_name: str, default: str = '') -> str:
        """Extract parameter value from info element with proper error handling."""
        try:
            for param in info.findall(f".//{{{NAMESPACE_CAP}}}parameter"):
                name = param.find(f"{{{NAMESPACE_CAP}}}valueName")
                value = param.find(f"{{{NAMESPACE_CAP}}}value")
                if name is not None and value is not None and name.text == param_name:
                    return value.text.split(';')[0].strip()
            return default
        except (AttributeError, IndexError):
            return default

    def _parse_warning_xml(self, xml_content: str, country: str) -> Optional[Alert]:
        """Parse individual warning XML and create Alert object."""
        try:
            root = ET.fromstring(xml_content)
            first_info = root.find(f".//{{{NAMESPACE_CAP}}}info")

            if first_info is None:
                return None

            # Helper function to safely get text from XML element
            def safe_get_text(element: Optional[ET.Element], xpath: str, default: str = '') -> str:
                try:
                    elem = element.find(xpath) if element is not None else None
                    return elem.text if elem is not None and elem.text is not None else default
                except (AttributeError, TypeError):
                    return default

            # Get descriptions and headlines in different languages
            descriptions = {}
            headlines = {}
            event_detail = {}
            polygon = None
            for info in root.findall(f".//{{{NAMESPACE_CAP}}}info"):
                lang = safe_get_text(info, f".//{{{NAMESPACE_CAP}}}language")
                if lang:
                    desc = safe_get_text(info, f".//{{{NAMESPACE_CAP}}}description")
                    headline = safe_get_text(info, f".//{{{NAMESPACE_CAP}}}headline")
                    event = safe_get_text(info, f".//{{{NAMESPACE_CAP}}}event")
                    if desc:
                        descriptions[lang] = desc
                    if headline:
                        headlines[lang] = headline
                    if event:
                        event_detail[lang] = event
            
            # Get sender information
            sender = {
                'sender': safe_get_text(root, f".//{{{NAMESPACE_CAP}}}sender"),
                'senderName': safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}senderName"),
                'contact': safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}contact"),
                'web': safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}web")
            }

            # Get area information
            area = {}
            area_elem = first_info.find(f".//{{{NAMESPACE_CAP}}}area")
            if area_elem is not None:
                area['areaDesc'] = safe_get_text(area_elem, f".//{{{NAMESPACE_CAP}}}areaDesc")
                geocode = area_elem.find(f".//{{{NAMESPACE_CAP}}}geocode")
                if geocode is not None:
                    area['EMMA_ID'] = safe_get_text(geocode, f".//{{{NAMESPACE_CAP}}}value")

            # Get polygon information
            polygon = safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}polygon", None)
            if polygon:
                coordinates = [
                    [float(coord) for coord in point.split(',')]
                    for point in polygon.split()
                ]
                geometry = json.dumps({
                    "type": "Polygon",
                    "coordinates": [coordinates]
                })
            else:
                geometry = self.geocodes.get(area.get('EMMA_ID'))
        
            # Create Alert object with proper error handling for all fields
            return Alert(
                identifier=safe_get_text(root, f".//{{{NAMESPACE_CAP}}}identifier"),
                category=safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}category"),
                event=event_detail,
                urgency=safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}urgency"),
                severity=safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}severity"),
                certainty=safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}certainty"),
                onset=self._parse_datetime(safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}onset")),
                effective=self._parse_datetime(safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}effective")),
                expires=self._parse_datetime(safe_get_text(first_info, f".//{{{NAMESPACE_CAP}}}expires")),
                sender=sender,
                headline=headlines,
                description=descriptions,
                awareness_level=self._get_parameter_value(first_info, "awareness_level"),
                awareness_type=self._get_parameter_value(first_info, "awareness_type"),
                area=area,
                country=country,
                geometry=geometry,
                msg_type=safe_get_text(root, f".//{{{NAMESPACE_CAP}}}msgType") or None
            )
        except Exception as e:
            print(f"Error parsing warning for {country}: {str(e)}")
            return None

    def _get_warnings_for_country(self, country: str) -> List[Alert]:
        """Get weather warnings for a specific country."""
        url = self.country_urls.get(country.lower())
        if not url:
            raise ValueError(f"No URL configuration found for country: {country}")

        try:
            # Get the Atom feed
            response = requests.get(url, timeout=self.timeout)
            response.raise_for_status()

            root = ET.fromstring(response.content)
            warnings = []

            # Process each entry in the feed
            for entry in root.findall(f".//{{{NAMESPACE_ATOM}}}entry"):
                try:
                    warning_link = entry.find(f".//{{{NAMESPACE_ATOM}}}link[@type='application/cap+xml']")
                    if warning_link is not None:
                        warning_url = warning_link.get('href')
                        warning_response = requests.get(warning_url, timeout=self.timeout)
                        warning_response.raise_for_status()

                        warning = self._parse_warning_xml(warning_response.content, country)
                        if warning:
                            warnings.append(warning)
                except Exception as e:
                    print(f"Error processing entry for {country}: {str(e)}")
                    continue

            return warnings
        except Exception as e:
            print(f"Error fetching warnings for {country}: {str(e)}")
            return []

    def _get_all_warnings(self, countries: List[str]) -> List[Alert]:
        """Get all weather warnings for the specified countries as a single list."""
        all_warnings = []
        for country in countries:
            try:
                country_warnings = self._get_warnings_for_country(country)
                all_warnings.extend(country_warnings)
            except Exception as e:
                print(f"Error fetching warnings for {country}: {str(e)}")
        return all_warnings

    def _get_edr_warnings(self, codes: Dict[str, str], token: str, queries: List[Dict[str, str]]) -> List[Alert]:
        """Get warnings for the specified countries from the EDR API."""
        # Without a period we want what the feeds show: the latest version of each warning
        current = "active" in queries[0]
        all_warnings = []
        for country, code in codes.items():
            try:
                features = (
                    feature
                    for params in queries
                    for feature in edr.warning_features(code, params, token, self.timeout)
                )
                urls = edr.cap_urls(features, skip_superseded=current)
            except (api.AuthenticationError, api.QueryError, api.RateLimitError):
                raise
            except Exception as e:
                print(f"Error fetching warnings for {country}: {str(e)}")
                continue

            for url in urls:
                try:
                    response = requests.get(url, timeout=self.timeout)
                    response.raise_for_status()
                    warning = self._parse_warning_xml(response.content, country)
                except Exception as e:
                    print(f"Error processing warning for {country}: {str(e)}")
                    continue
                if warning and not (current and warning.msg_type == "Cancel"):
                    all_warnings.append(warning)
        return all_warnings

    def available_languages(self) -> Set[str]:
        """Return a set of all available languages across all warnings."""
        languages = set()
        for warning in self._warnings:
            languages.update(warning.get_available_languages())
        return languages

    def filter(self, **kwargs) -> List[Alert]:
        """
        Filter warnings based on provided criteria.
        Returns a list of warnings that match ALL criteria.
        """
        filtered_warnings = []
        for warning in self._warnings:
            if warning.matches_filter(**kwargs):
                filtered_warnings.append(warning)
        return filtered_warnings

    def active_warnings(self) -> List[Alert]:
        """Return a list of active warnings (onset in the past and expires in the future)."""
        now = datetime.now(pytz.UTC)
        return [warning for warning in self._warnings if warning.onset <= now <= warning.expires]