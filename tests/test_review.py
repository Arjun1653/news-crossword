"""Exercise the reviewer workflow with disposable files and no original news."""
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import review
from crossword import runner
from demo_explanations import mixed_fixture


class Review(TestCase):
    def test_demo_verifies_original_choice_and_removes_temp_run(self):
        roots = []

        def fixture(folder, sequence):
            self.assertEqual(sequence, 41)
            roots.append(folder)
            return replace(mixed_fixture(folder), search_budget=1000)

        with (patch("fictional_news.scenario", fixture),
              patch.object(runner, "evaluate", side_effect=AssertionError),
              redirect_stdout(StringIO()) as output):
            self.assertEqual(review.main([]), 0)
        self.assertFalse(roots[0].exists())
        self.assertIn("FICTIONAL NEWS", output.getvalue())
        self.assertIn("Restored search, rankings and winner match", output.getvalue())

    def test_delivery_uses_only_exact_files_and_reconstructs_scores(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in review.replay.FINALS:
                puzzle = runner.read(review.replay.DEMO)
                puzzle["puzzle_id"] = name
                runner.write(folder / f"{name}.json", puzzle)
            log = folder / "improvement.jsonl"
            previous = review.digest({})
            rows = []
            for i in range(1, 6):
                rows.append(dict(round=i, before=previous, after=review.digest(i)))
                previous = rows[-1]["after"]
            runner.write(log, rows, lines=True)
            report = folder / "creator-report.pdf"
            report.write_bytes(b"fictional report")
            pins = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
            self.assertEqual(set(pins), set(review.PINS))
            args = ["--submission", str(folder)]
            with (patch.object(review, "PINS", pins), redirect_stdout(StringIO()) as output,
                  redirect_stderr(StringIO()), patch.object(runner, "train", side_effect=AssertionError),
                  patch.object(runner, "play_all", side_effect=AssertionError)):
                self.assertEqual(review.main(args), 0)
                self.assertIn("Replayed 9 games", output.getvalue())
                with self.assertRaises(SystemExit):
                    review.main([*args, "--compare"])
                extra = folder / "diagnostic.json"
                extra.write_bytes(b"{}")
                self.assertEqual(review.main(args), 1)
                extra.unlink()
                rows[1]["before"] = "wrong"
                runner.write(log, rows, lines=True)
                self.assertEqual(review.main(args), 1)
                pins[log.name] = sha256(log.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, "training chain"):
                    review.verify_files(folder)
                report.unlink()
                self.assertEqual(review.main(args), 1)
