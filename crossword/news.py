"""Validate, clean and deduplicate a bounded daily news snapshot."""
from datetime import datetime
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .contracts import Article, INTERESTS, TOPICS, day

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
JUNK = re.compile(
    r"^(?:free .*newsletter|sign up|after the newsletter|view image|privacy notice|skip to"
    r"|share this|photograph[s]?:|picture:|image:|read more|related:|watch:|play video|"
    r"subscribe\b|support us\b|more on this story|trailer for |advertisement\b)"
    r"|(?:[–—-] video|[–—-] in pictures|read more|image credit.*)$", re.I)
WALL = re.compile(r"subscribe to (?:keep |continue )?read|sign in to (?:read|continue)|"
                  r"unlock (?:this|the full) (?:story|article)|subscribers? only|"
                  r"enable javascript and cookies|remaining article is", re.I)


def plain(text):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", text)).split())


def check_url(value, date):
    url = urlsplit(value)
    host = url.hostname or ""
    if (url.scheme != "https" or url.netloc != host or re.search(r"[\s\\]", value)
            or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", host)
            or url.query or url.fragment or not url.path.strip("/")
            or any(part in (".", "..") for part in url.path.split("/"))
            or re.search(r"(^|\.)example\.(org|net|com)$|\.(test|invalid|local)$", host)):
        raise ValueError("expected a canonical HTTPS publisher URL")
    if host == "theguardian.com" or host.endswith(".theguardian.com"):
        stamp = day(date)
        expected = f"/{stamp.year}/{MONTHS[stamp.month-1]}/{stamp.day:02d}/"
        if expected not in url.path or re.search(r"/(live|video|gallery|audio)/", url.path):
            raise ValueError("publisher path conflicts with date or article format")


def clean_body(raw):
    if WALL.search(plain(raw)):
        raise ValueError("restricted or incomplete report")
    lines = []
    for line in raw.splitlines():
        line = plain(line)
        if line and not JUNK.search(line):
            lines.append(line)
    body = "\n".join(lines)
    words = re.findall(r"\w+", body.casefold())
    if len(words) < 100 or body.endswith(("…", "...")):
        raise ValueError("short or truncated article")
    if len(set(words)) < 35 or len(shingles(words)) < .5 * (len(words) - 3):
        raise ValueError("repetitive article or boilerplate")
    return body


def shingles(words):
    return set(zip(words, words[1:], words[2:], words[3:]))


def parse(row, expected):
    if not isinstance(row, dict) or set(row) != set(Article.__annotations__):
        raise ValueError("missing or unknown article field")
    if any(not isinstance(v, str) or not v.strip() for v in row.values()):
        raise ValueError("empty or invalid article field")
    stamp = row["published_at"]
    if not re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d", stamp):
        raise ValueError("expected ISO publication time")
    timestamp = datetime.fromisoformat(stamp)
    if timestamp.tzinfo is None or timestamp.date() != day(expected):
        raise ValueError("wrong day or missing original timezone")
    check_url(row["url"], expected)
    if row["topic"] not in TOPICS:
        raise ValueError("unknown topic")
    title = plain(row["title"])
    if len(title.split()) < 3 or JUNK.search(title) or WALL.search(title):
        raise ValueError("unusable headline")
    return Article(title, row["url"], stamp, row["topic"], clean_body(row["body"]))


def inspect_pool(rows, date):
    if not isinstance(rows, list):
        raise ValueError("Expected an array of articles")
    rejected, eligible = [], []
    for index, row in enumerate(rows):
        try:
            eligible.append((index, parse(row, date)))
        except ValueError as exc:
            rejected.append((index, str(exc)))
    urls, titles, fingerprints, articles = set(), set(), [], []
    # Resolve syndication ties independently of the order of input rows.
    for index, item in sorted(eligible, key=lambda pair: (
            pair[1].url, pair[1].title, pair[1].body, pair[1].topic, pair[1].published_at)):
        title = tuple(re.findall(r"\w+", item.title.casefold()))
        signature = shingles(re.findall(r"\w+", item.body.casefold()))
        if item.url in urls or title in titles or any(
                len(signature & old) >= .85 * min(len(signature), len(old)) for old in fingerprints):
            rejected.append((index, "duplicate story"))
            continue
        urls.add(item.url)
        titles.add(title)
        fingerprints.append(signature)
        articles.append(item)
    return articles, sorted(rejected)


def require_coverage(articles, rejected):
    missing = set(INTERESTS) - {a.topic for a in articles}
    if len(articles) <= 8 or missing:
        raise ValueError(f"Insufficient pool ({len(articles)} eligible, {len(rejected)} rejected). "
                         f"Need >8 stories and all interests. Missing {sorted(missing)}")


def load_pool(date, root=Path("data")):
    path = root / f"{day(date)}.json"
    if not path.is_file():
        raise ValueError(f"Missing snapshot {path}. Prepare the requested date first")
    articles, rejected = inspect_pool(json.loads(path.read_text(encoding="utf-8-sig")), date)
    require_coverage(articles, rejected)
    return articles, rejected
