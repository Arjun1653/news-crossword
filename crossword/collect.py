"""Rebuild a dated snapshot from a local manifest of publisher URLs."""
import json
import re
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .contracts import day, TOPICS
from .news import parse


class Report(HTMLParser):
    """Keep article paragraphs separate from navigation, ads and related stories."""

    def __init__(self):
        super().__init__()
        self.title = self.published = self.canonical = ""
        self.inside = self.paragraph = False
        self.parts, self.paragraphs = [], []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "meta":
            key = attr.get("property")
            if key == "og:title":
                self.title = attr.get("content", "")
            if key == "article:published_time":
                self.published = attr.get("content", "")
        if tag == "link" and attr.get("rel") == "canonical":
            self.canonical = attr.get("href", "")
        if tag == "article":
            self.inside = True
        if self.inside and tag == "p":
            self.paragraph, self.parts = True, []

    def handle_data(self, data):
        if self.paragraph:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "article":
            self.inside = self.paragraph = False
        if tag == "p" and self.paragraph:
            self.paragraph = False
            line = " ".join("".join(self.parts).split())
            if len(line) > 10 and not line.startswith(("Sign up", "Privacy Notice", "Skip to")):
                self.paragraphs.append(line)

    def extract(self, url, topic, date):
        if self.canonical != url or len(self.paragraphs) < 3:
            raise ValueError("canonical mismatch or incomplete article")
        return parse(dict(title=self.title, published_at=self.published, topic=topic,
                          url=url, body="\n".join(self.paragraphs)), date)


def fetch(url):
    request = Request(url, headers={"User-Agent": "NewsCrossword/0.1"})
    with urlopen(request, timeout=12) as response:
        if response.geturl() != url or response.headers.get_content_type() != "text/html":
            raise ValueError("redirected or unexpected response")
        blob = response.read(3_000_001)
        if len(blob) > 3_000_000:
            raise ValueError("oversized page")
        return blob.decode("utf-8")


def collect(date, manifest, root=Path("data"), reader=fetch):
    """A manifest contains only topic and URL. Verify the original publication time."""
    target = root / f"{day(date)}.json"
    if target.exists():
        raise ValueError("Snapshot already exists. Use a fresh data directory")
    items = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("Expected 1-100 source references")
    month = "jan feb mar apr may jun jul aug sep oct nov dec".split()[day(date).month - 1]
    expected = f"/{date[:4]}/{month}/{date[-2:]}/"
    articles, failures = [], []
    for item in items:
        url = item.get("url", "") if isinstance(item, dict) else ""
        if (not isinstance(url, str) or not re.fullmatch(r"https://www\.theguardian\.com/[\w/-]+", url)
                or expected not in urlsplit(url).path or item.get("topic") not in TOPICS):
            raise ValueError("Invalid date, topic or publisher in source list")
    for item in items:
        url = item["url"]
        try:
            report = Report()
            report.feed(reader(url))
            report.close()
            article = report.extract(url, item["topic"], date)
            articles.append(vars(article))
        except (OSError, ValueError) as exc:
            failures.append({"url": url, "error": str(exc)})
        if reader is fetch:
            time.sleep(0.5)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{date}.failures.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
    if not articles:
        raise ValueError("No complete articles. See the failures file in the data directory")
    with target.open("x", encoding="utf-8") as out:
        json.dump(articles, out)
    return {"downloaded": len(articles), "failed": len(failures)}
