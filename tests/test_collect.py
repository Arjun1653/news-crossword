import json
from pathlib import Path
import tempfile
import unittest
from crossword.collect import collect
from crossword.news import load_pool
from stories import story


DATE = "2024-07-15"


def page(row):
    return (f'<link rel="canonical" href="{row["url"]}">'
            f'<meta property="og:title" content="{row["title"]}">'
            f'<meta property="article:published_time" content="{row["published_at"]}">'
            '<article><figure><p>Caption</p></figure><aside><p>Other story</p></aside>'
            '<div hidden><p>Hidden text</p></div><p><b>Report</b><br>begins</p>'
            + "".join(f"<p>{line}</p>" for line in row["body"].splitlines())
            + '</article><p>Outside text</p>')


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "manifest.json"
        self.items, self.pages = [], {}
        for i, name in enumerate("Aster Birch Cedar Daisy Elm Fir Grove Heath Iris".split()):
            row = story(name, i, DATE)
            row["url"] = f"https://www.theguardian.com/sport/2024/jul/15/story-{i}"
            self.items.append(dict(url=row["url"], topic=row["topic"]))
            self.pages[row["url"]] = page(row)
        self.manifest.write_text(json.dumps(self.items))

    def test_complete_and_exclusive(self):
        self.assertEqual(collect(DATE, self.manifest, self.root, self.pages.get)["downloaded"], 9)
        pool, rejects = load_pool(DATE, self.root)
        self.assertEqual(rejects, [])
        self.assertEqual(len(pool), 9)
        for a in pool:
            self.assertIn("Report begins", a.body)
            self.assertNotRegex(a.body, "Outside|Caption|Hidden|Other story")
        with self.assertRaisesRegex(ValueError, "already exists"):
            collect(DATE, self.manifest, self.root, self.fail)

    def test_validate_every_reference_before_fetch(self):
        self.items[-1]["url"] = self.items[-1]["url"].replace("/15/", "/16/")
        self.manifest.write_text(json.dumps(self.items))
        with self.assertRaisesRegex(ValueError, "Invalid date"):
            collect(DATE, self.manifest, self.root, self.fail)

    def test_incomplete_then_retry(self):
        url = self.items[-1]["url"]
        broken = self.pages | {url: self.pages[url].replace("</article>", "")}
        with self.assertRaisesRegex(ValueError, "Insufficient pool"):
            collect(DATE, self.manifest, self.root, broken.get)
        self.assertFalse((self.root / f"{DATE}.json").exists())
        self.assertIn(url, (self.root / f"{DATE}.failures.json").read_text())
        calls = []
        def retry(link):
            calls.append(link)
            if calls.count(link) == 1:
                raise TimeoutError
            return self.pages[link]
        collect(DATE, self.manifest, self.root, retry)
        self.assertEqual(len(calls), 18)
