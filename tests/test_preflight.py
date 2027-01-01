from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from crossword.__main__ import preflight
from crossword.contracts import Config, INTERESTS
from crossword.news import parse, load_pool
from crossword.clues import leaks
from stories import story

CONFIG = Config.load("config/run.json")


def stories():
    return [story(name, i, CONFIG.development) for i, name in enumerate(
        "Marlow North Grove Green Banks Stone Blue Wells Fields".split())]


class LaunchTests(unittest.TestCase):
    def test_invalid_splits(self):
        for change in [dict(development=CONFIG.training[0]),
                       dict(training=CONFIG.training[:4]),
                       dict(submission="2027-01-04"),
                       dict(evaluation=(CONFIG.development,) + CONFIG.evaluation[1:]),
                       dict(provider="unknown")]:
            with self.assertRaises(ValueError):
                replace(CONFIG, **change)

    def test_source_guards(self):
        for change in [dict(body="just a teaser"), dict(url="https://example.com/1"),
                       dict(published_at="2024-07-14T23:00:00+00:00"),
                       dict(published_at=CONFIG.development), dict(topic="unknown")]:
            with self.assertRaises(ValueError):
                parse(stories()[0] | change, CONFIG.development)

    def test_only_development_opened_and_duplicates_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / (CONFIG.development + ".json")
            path.write_text(json.dumps(stories() + stories()[:1]))
            result = preflight(CONFIG, root)
            self.assertEqual(result["probe"]["answer"], "MARLOW")
            self.assertEqual(result["coverage"], dict.fromkeys(INTERESTS, 3))
            self.assertEqual(len(result["rejected"]), 1)
            path.write_text(json.dumps(stories()[:8]))
            with self.assertRaises(ValueError):
                load_pool(CONFIG.development, root)

    def test_leak(self):
        self.assertTrue(leaks("MARS", "M-A R.S"))
        self.assertFalse(leaks("MARS", "The red planet"))
