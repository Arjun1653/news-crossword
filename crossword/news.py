"""Load private publisher snapshots. Never consult another date on failure."""
from datetime import datetime
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from .contracts import Article, INTERESTS, TOPICS, day


def plain(text):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", text)).split())


def parse(row, expected):
    if not isinstance(row, dict) or set(row) != set(Article.__annotations__):
        raise ValueError("missing or unknown article field")
    if any(not isinstance(v, str) or not v.strip() for v in row.values()):
        raise ValueError("empty or invalid article field")
    timestamp = datetime.fromisoformat(row["published_at"])
    if timestamp.tzinfo is None or timestamp.date() != day(expected):
        raise ValueError("wrong day or missing original timezone")
    url = urlsplit(row["url"])
    host = url.hostname or ""
    if (url.scheme != "https" or "." not in host or url.username or url.password
            or url.query or url.fragment or not url.path.strip("/")
            or re.search(r"(^|\.)example\.(org|net|com)$|\.(test|invalid|local)$", host)):
        raise ValueError("expected a canonical HTTPS publisher URL")
    if row["topic"] not in TOPICS:
        raise ValueError("unknown topic")
    body = "\n".join(line for line in map(plain, row["body"].splitlines())
                     if line and not re.match(r"Free .*newsletter|Sign up|After the newsletter|"
                                               r"View image|Privacy Notice|Skip to|Share this", line, re.I))
    title = plain(row["title"])
    if len(body.split()) < 100 or len(title.split()) < 3 or body.endswith(("…", "...")):
        raise ValueError("headline or body appears incomplete")
    return Article(title, row["url"], row["published_at"], row["topic"], body)


def load_pool(date, root=Path("data")):
    day(date)
    path = root / f"{date}.json"
    if not path.is_file():
        raise ValueError(f"Missing snapshot {path}. Prepare the requested date first")
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("Expected an array of articles")
    urls, titles, bodies = set(), set(), set()
    articles, rejected, fingerprints = [], [], []
    for index, row in enumerate(rows):
        try:
            item = parse(row, date)
            title = plain(item.title).casefold()
            body = plain(item.body).casefold()
            words = body.split()
            shingles = set(zip(words, words[1:], words[2:], words[3:]))
            near_copy = any(len(shingles) >= 40 and
                            len(shingles & seen) > 0.85 * min(len(shingles), len(seen))
                            for seen in fingerprints if len(seen) >= 40)
            if item.url in urls or title in titles or body in bodies or near_copy:
                raise ValueError("duplicate story")
            urls.add(item.url)
            titles.add(title)
            bodies.add(body)
            fingerprints.append(shingles)
            articles.append(item)
        except ValueError as exc:
            rejected.append((index, str(exc)))
    missing = set(INTERESTS) - {a.topic for a in articles}
    if len(articles) <= 8 or missing:
        raise ValueError(f"Insufficient pool ({len(articles)} eligible, {len(rejected)} rejected). "
                         f"Need >8 stories and all interests. Missing {sorted(missing)}")
    return sorted(articles, key=lambda a: a.url), rejected
