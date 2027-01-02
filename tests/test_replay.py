"""Replay tests use only fictional reports and disposable checkpoints."""
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import replay
from crossword import runner
from crossword.observations import observe
from demo_explanations import mixed_fixture
from test_observations import comb, public, retry


class Viewer(TestCase):
    def test_redirected_output_preserves_unicode_clues(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fiction.json"
            puzzle = runner.read(replay.DEMO)
            first = puzzle["plays"][0]["attempts"][0]["word"]
            replay.entry(puzzle, first)["clue"] = "Destination after the café closed"
            runner.write(path, puzzle)
            result = subprocess.run(
                [sys.executable, "-B", replay.__file__, "--file", str(path), "--turn", "1", "--once"],
                env={**os.environ, "PYTHONIOENCODING": "ascii"}, capture_output=True, check=True)
            self.assertIn("café", result.stdout.decode("utf-8"))

    def test_prefix_only_and_retry(self):
        puzzle = comb()
        session = observe(puzzle, retry())[0]
        turns = list(replay.frames(puzzle.masked(), session))
        self.assertEqual(turns[0].after, puzzle.masked().grid)
        self.assertEqual(turns[2].before, turns[2].after)
        self.assertEqual(turns[2].guess, "DANCER")
        self.assertEqual(turns[2].streak, 1)
        self.assertEqual(turns[2].pattern, ".....R")
        self.assertEqual(turns[3].streak, 0)
        self.assertEqual(turns[5].retry, 2)
        self.assertEqual(turns[5].pattern, "S.N..R")
        self.assertEqual(turns[5].after, puzzle.grid)
        self.assertEqual(turns[5].stop, "solved")
        for turn, frame in enumerate(turns[:-1]):
            self.assertNotIn("SINGER", repr(frame))
            self.assertFalse(frame.stop)
            self.assertEqual(frame.before, turns[max(turn-1, 0)].after)

    def test_quit_before_unattempted_word(self):
        demo = runner.read(replay.DEMO)
        moves = [(w["id"], "") for w in demo["words"][:3]]
        demo["plays"][0] = public(moves, 0, True)[0]
        turns = replay.replay({"puzzle": demo})["sports_fan"]
        self.assertEqual([t.streak for t in turns], [0, 1, 2, 3])
        self.assertEqual(turns[-1].skipped, 5)
        self.assertEqual(turns[-1].stop, "quit")
        self.assertTrue(all(t.before == t.after for t in turns))

    def test_switch_jump_back_and_end(self):
        output = StringIO()
        with redirect_stdout(output), patch("builtins.input",
                                            side_effect=["5", "e", "c", "b", "0", "", "end", "q"]):
            self.assertEqual(replay.main(["--demo"]), 0)
        frames = output.getvalue().split("FICTIONAL DEMO")[1:]
        self.assertEqual(len(frames), 8)
        for row, (who, n) in zip(frames, [("Sports", 0), ("Sports", 5), ("Entertainment", 5),
                                          ("Current Affairs", 5), ("Current Affairs", 4),
                                          ("Current Affairs", 0), ("Current Affairs", 1),
                                          ("Current Affairs", 8)], strict=True):
            self.assertIn(f"{who}   |   Turn {n}", row)
            self.assertNotIn("REVIEWER", row)
            self.assertNotIn("https://", row)
        self.assertIn("PEAR", frames[1])
        self.assertNotIn("PEAR", frames[2])
        self.assertIn("PLUM", frames[2])
        self.assertNotIn("PLUM", frames[4])
        self.assertIn("No more eligible attempts", frames[-1])

    def test_export_and_invalid_requests(self):
        with redirect_stdout(StringIO()) as text, redirect_stderr(StringIO()):
            self.assertEqual(replay.main(["--file", str(replay.DEMO), "--once"]), 0)
            self.assertIn("Unverified origin", text.getvalue())
            self.assertEqual(replay.main(["--demo", "--turn", "-1", "--once"]), 1)
            for args in (["--demo", "--lesson"], ["--puzzle", "round-1"],
                         ["--run-id", "../official", "--puzzle", "final-1"],
                         ["--run-id", "adaptive-v2", "--puzzle", "final-2", "--lesson"]):
                with self.assertRaises(SystemExit):
                    replay.main(args)

    def test_final_needs_both_seals_and_identical_puzzle(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            puzzle = runner.read(replay.DEMO)
            puzzle["puzzle_id"] = "final-1"
            path = root / "submission/final-1.json"
            runner.write(path, puzzle)
            result = root / "evaluation/final-1.json"
            runner.write(result, runner.sealed({"puzzle": puzzle}))
            with patch.dict(replay.FINALS, {"final-1": sha256(path.read_bytes()).hexdigest()}):
                self.assertEqual(replay.final(root, "final-1")["puzzle"], puzzle)
                result.write_text("{}")
                with self.assertRaises((KeyError, ValueError)):
                    replay.final(root, "final-1")
                runner.write(result, runner.sealed({"puzzle": runner.read(replay.DEMO)}))
                with self.assertRaises(ValueError):
                    replay.final(root, "final-1")
                path.write_text("{}")
                with self.assertRaisesRegex(ValueError, "changed evidence"):
                    replay.final(root, "final-1")


class Reviewer(TestCase):
    def test_verified_lessons_trace_and_changed_evidence(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            cfg = replace(mixed_fixture(data), search_budget=1000)
            root = data / "runs/fiction"
            runner.train(cfg, data, root, root / "submission")
            pin = sha256((root / "frozen.json").read_bytes()).hexdigest()
            with (patch.object(replay, "FROZEN_SHA256", pin),
                  patch.object(runner, "play_all", side_effect=AssertionError),
                  patch.object(runner, "prepare", side_effect=AssertionError),
                  patch.object(runner, "update", side_effect=AssertionError),
                  patch.object(runner, "write", side_effect=AssertionError)):
                for i in range(1, 6):
                    current, later = replay.training(root, i, True)
                    report = replay.lesson(current, later)
                    self.assertIn("REVIEWER ONLY", report)
                    self.assertEqual("NEXT ROUND" in report, i < 5)
                    if later:
                        self.assertIn(later["ranking"][0]["id"][:8], report)
                        self.assertIn("Placement order", report)
                    else:
                        self.assertIn("untested", report)
                    games = replay.replay(current)
                    for p in current["puzzle"]["plays"]:
                        last = games[p["persona"]][-1]
                        self.assertEqual(last.solved, p["words_solved"])
                        self.assertEqual(last.stop == "quit", p["gave_up"])
                current["traces"]["sports_fan"][0]["pattern"] = "future"
                with self.assertRaisesRegex(ValueError, "trace mismatch"):
                    replay.replay(current)
                path = root / "rounds/2.json"
                bad = runner.read(path)
                bad["content"]["after"] = {}
                bad["digest"] = replay.digest(bad["content"])
                path.write_text(json.dumps(bad))
                self.assertIsNone(replay.training(root, 1, False)[1])
                with self.assertRaisesRegex(ValueError, "changed checkpoint"):
                    replay.training(root, 1, True)
                (root / "improvement.jsonl").write_text("")
                with self.assertRaisesRegex(ValueError, "changed training log"):
                    replay.training(root, 1, False)
