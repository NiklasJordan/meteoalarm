import pytest
import requests
import yaml

from meteoalarm import MeteoAlarm
from meteoalarm.meteoalarm import FEEDS_INDEX_URL

# Trimmed from the page at https://feeds.meteoalarm.org/
SAMPLE_INDEX_HTML = """
<div data-feed-row data-country="Austria">
  <div data-country-label>Austria</div>
  <a href="https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-austria">https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-austria</a>
  <button data-copy-url="https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-austria">Copy URL</button>
  <a href="/feeds/meteoalarm-legacy-atom-austria/subscribe" title="WebSub">WebSub</a>
</div>
<div data-feed-row data-country="Czech Republic">
  <a href="/feeds/meteoalarm-legacy-atom-czechia/subscribe">WebSub</a>
  <a href="https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-czechia">feed</a>
</div>
<div data-feed-row data-country="United Kingdom of Great Britain and Northern Ireland">
  <a href="https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-united-kingdom">feed</a>
</div>
"""

EXPECTED_URLS = {
    "austria": "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-austria",
    "czech_republic": "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-czechia",
    "united_kingdom": "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-united-kingdom",
}

EMPTY_FEED = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'


class Response:
    def __init__(self, text, status_code=200):
        self.text = text
        self.content = text.encode("utf-8")
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def serve(monkeypatch, index):
    """Serve the feed list page, or fail like an outage if index is an exception."""
    def get(url, **kwargs):
        if url == FEEDS_INDEX_URL:
            if isinstance(index, Exception):
                raise index
            return Response(index)
        return Response(EMPTY_FEED)

    monkeypatch.setattr(requests, "get", get)


def test_loads_feed_list_from_website(monkeypatch):
    serve(monkeypatch, SAMPLE_INDEX_HTML)
    assert MeteoAlarm(["austria"]).country_urls == EXPECTED_URLS


def test_saves_feed_list(monkeypatch, isolated_cache):
    serve(monkeypatch, SAMPLE_INDEX_HTML)
    MeteoAlarm(["austria"])
    saved = yaml.safe_load((isolated_cache / "MeteoAlarm_urls.yaml").read_text())
    assert saved == EXPECTED_URLS


def test_uses_saved_feed_list_when_offline(monkeypatch):
    serve(monkeypatch, SAMPLE_INDEX_HTML)
    MeteoAlarm(["austria"])

    serve(monkeypatch, requests.ConnectionError("offline"))
    assert MeteoAlarm(["austria"]).country_urls == EXPECTED_URLS


@pytest.mark.parametrize("index", [requests.ConnectionError("offline"), "<html>maintenance</html>"])
def test_uses_bundled_feed_list_without_saved_copy(monkeypatch, isolated_cache, index):
    serve(monkeypatch, index)
    urls = MeteoAlarm(["austria"]).country_urls
    assert "germany" in urls
    assert "andorra" in urls
    assert not (isolated_cache / "MeteoAlarm_urls.yaml").exists()


def test_broken_saved_copy_is_ignored(monkeypatch, isolated_cache):
    isolated_cache.mkdir()
    (isolated_cache / "MeteoAlarm_urls.yaml").write_text("not: [valid")
    serve(monkeypatch, requests.ConnectionError("offline"))
    assert "germany" in MeteoAlarm(["austria"]).country_urls
