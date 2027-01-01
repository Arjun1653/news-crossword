import json
from pathlib import Path
import tempfile
import unittest
from crossword.collect import collect


class ArchiveTests(unittest.TestCase):
    def test_collect_is_bounded_and_dated(self):
        url = "https://www.theguardian.com/sport/2024/jul/15/testing"
        page = (f'<link rel="canonical" href="{url}">'
                '<meta property="og:title" content="Local team wins final">'
                '<meta property="article:published_time" content="2024-07-15T12:00:00Z">'
                '<article>' + '<p>Sample text for the simulated newspaper report. </p>' * 20
                + '</article><p>Outside text</p>')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps([{"url": url, "topic": "sports"}]))
            def read(link):
                self.assertEqual(link, url)
                return page
            with self.assertRaisesRegex(ValueError, "Invalid date"):
                collect("2024-07-16", manifest, root, self.fail_read)
            self.assertEqual(collect("2024-07-15", manifest, root, read)["downloaded"], 1)
            self.assertNotIn("Outside", (root / "2024-07-15.json").read_text())
            with self.assertRaisesRegex(ValueError, "already exists"):
                collect("2024-07-15", manifest, root, read)

    def fail_read(self, url):
        self.fail("No network call allowed for date mismatch")
