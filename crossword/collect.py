"""Fetch a reviewed manifest, with a bounded retry and a complete-pool gate."""
from dataclasses import asdict
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .contracts import TOPICS, day
from .news import check_url, inspect_pool, parse, require_coverage


class Report(HTMLParser):
    """Only take paragraphs in an article, outside captions, controls and promos."""

    excluded = {"aside", "nav", "figure", "figcaption", "script", "style", "header",
                "footer", "form", "button", "video", "noscript", "template"}
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
            "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.title = self.published = self.canonical = ""
        self.stack, self.parts, self.paragraphs = [], [], []
        self.content_blocks = []
        self.closed_article = False

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "meta":
            key = attr.get("property")
            if key == "og:title":
                self.title = attr.get("content") or ""
            if key == "article:published_time":
                self.published = attr.get("content") or ""
        if tag == "link" and attr.get("rel") == "canonical":
            self.canonical = attr.get("href") or ""
        if tag == "br":
            self.parts.append(" ")
        if tag in self.void:
            return
        markers = " ".join(attr.get(k) or "" for k in ("class", "id", "data-component", "data-gu-name"))
        skip = "hidden" in attr or attr.get("aria-hidden") == "true" or tag in self.excluded
        skip |= bool(re.search(
            r"newsletter|caption|related-content|advertisement|membership|inline-promo", markers, re.I))
        if self.stack:
            skip |= self.stack[-1][1]
        self.stack.append((tag, skip))
        if tag == "article":
            if any(t == "article" for t, _ in self.stack[:-1]):
                raise ValueError("nested article")
            self.paragraphs = []
        if tag == "p":
            self.parts = []

    def handle_data(self, data):
        if self.stack and not self.stack[-1][1] and any(t == "p" for t, _ in self.stack):
            self.parts.append(data)

    def handle_endtag(self, tag):
        for idx in range(len(self.stack)-1, -1, -1):
            if self.stack[idx][0] == tag:
                break
        else:
            return
        if not self.stack[idx][1]:
            if tag == "article":
                self.closed_article = True
                self.content_blocks.append(self.paragraphs)
            elif tag == "p" and any(t == "article" for t, _ in self.stack):
                line = " ".join("".join(self.parts).split())
                if line:
                    self.paragraphs.append(line)
        del self.stack[idx:]

    def extract(self, url, topic, date):
        blocks = [block for block in self.content_blocks if len(block) >= 3]
        if self.canonical != url or not self.closed_article or len(blocks) != 1:
            raise ValueError("canonical mismatch or incomplete/ambiguous article")
        return parse(dict(title=self.title, published_at=self.published, topic=topic,
                          url=url, body="\n".join(blocks[0])), date)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url):
    request = Request(url, headers={"User-Agent": "NewsCrossword/0.2"})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        if response.geturl() != url or response.headers.get_content_type() != "text/html":
            raise ValueError("redirected or unexpected response")
        blob = response.read(3_000_001)
        if len(blob) > 3_000_000:
            raise ValueError("oversized page")
        return blob.decode("utf-8")


def references(manifest, date):
    items = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("Expected 1-100 source references")
    urls = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"url", "topic"}:
            raise ValueError("Invalid source reference")
        url = item["url"]
        if (not isinstance(url, str) or url in urls or item["topic"] not in TOPICS or
                not re.fullmatch(r"https://www\.theguardian\.com/[\w/-]+", url)
                or any(x in url.split("/") for x in (".", ".."))):
            raise ValueError("Invalid date, topic or publisher in source list")
        try:
            check_url(url, date)
        except ValueError as exc:
            raise ValueError("Invalid date or article format") from exc
        urls.add(url)
    return items


def download(item, date, reader):
    for attempt in range(2):
        try:
            report = Report()
            report.feed(reader(item["url"]))
            report.close()
            return report.extract(item["url"], item["topic"], date)
        except OSError as exc:
            if attempt or (isinstance(exc, HTTPError) and exc.code not in (502, 503, 504)):
                raise
            if reader is fetch:
                time.sleep(1)


def collect(date, manifest, root=Path("data"), reader=fetch):
    target = root / f"{day(date)}.json"
    if target.exists():
        raise ValueError("Snapshot already exists. Use a fresh data directory")
    items = references(manifest, date)
    articles, failures = [], []
    for item in items:
        try:
            articles.append(asdict(download(item, date, reader)))
        except (OSError, ValueError) as exc:
            failures.append({"url": item["url"], "error": str(exc)})
        if reader is fetch:
            time.sleep(.5)
    pool, rejected = inspect_pool(articles, date)
    failures.extend({"url": articles[i]["url"], "error": why} for i, why in rejected)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{date}.failures.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
    require_coverage(pool, failures)
    # Create a complete temporary file, then link exclusively so a competing job
    # cannot overwrite an existing snapshot. Use a sibling on the same volume.
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", dir=root, encoding="utf-8", delete=False) as tmp:
        json.dump([asdict(a) for a in pool], tmp)
    temporary = Path(tmp.name)
    try:
        if os.name == "nt":
            temporary.rename(target)  # On Windows rename refuses an existing destination.
        else:
            target.hardlink_to(temporary)
    finally:
        temporary.unlink(missing_ok=True)
    return {"downloaded": len(pool), "failed": len(failures)}
