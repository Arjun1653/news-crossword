"""Official training gates exercised only on invented articles in temporary directories."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import freeze, runner
from crossword.__main__ import main
from crossword.contracts import Config, LIMITS
from crossword.creator.select import candidate_id, digest
from stories import story
from test_grid import fixture


class OfficialTraining(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.out = self.data / "runs" / "fresh"
        self.release = self.out / "submission"
        self.cfg = Config.load("config/run.json")
        self.assertEqual(self.cfg, freeze.OFFICIAL)

    def fiction(self):
        # Exercise the exact calendar without accessing the project's private data.
        for date in self.cfg.training:
            runner.write(self.data / f"{date}.json", [
                story(entry.answer.title(), i, date) for i, entry in enumerate(fixture())])
        inputs = runner.fingerprint(self.cfg, self.data, self.cfg.training)
        return patch.object(freeze, "TRAINING_DIGEST", digest(inputs["snapshots"]))

    def train(self, **changes):
        return runner.train(replace(self.cfg, **changes), self.data, self.out, self.release,
                            official=True)

    def test_only_full_flag_on_train(self):
        def cli(*args):
            with patch("sys.argv", ["crossword", *args]), redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                return main()

        with patch.object(runner, "train", return_value=[]) as train:
            for cmd in ("evaluate", "lock-evaluation", "dev"):
                self.assertEqual(cli(cmd, "--official-training", "--run-id", "fresh"), 1)
            with self.assertRaises(SystemExit):
                cli("train", "--official", "--run-id", "fresh")
            self.assertEqual(cli("train", "--official-training", "--submission-date", self.cfg.submission), 1)
            train.assert_not_called()
            self.assertEqual(cli("train", "--official-training", "--run-id", "fresh"), 0)
            train.assert_called_once_with(self.cfg, Path("data"), Path("runs/fresh"),
                                          Path("runs/fresh/submission"), official=True)

    def test_reject_before_snapshot_access(self):
        cfg = self.cfg
        args = cfg, self.data, self.out, self.release
        with patch.object(runner, "fingerprint", side_effect=AssertionError("opened inputs")):
            for change in (dict(seed=47), dict(search_budget=23999), dict(development="2024-07-16"),
                           dict(training=cfg.training[::-1]), dict(evaluation=cfg.evaluation[::-1]),
                           dict(training=(*cfg.training[:4], cfg.evaluation[0]),
                                evaluation=(cfg.training[4], *cfg.evaluation[1:]))):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "approved"):
                    self.train(**change)
            with self.assertRaisesRegex(ValueError, "reserved split"):
                runner.train(*args)
            for lock in (True, False):
                with self.assertRaisesRegex(ValueError, "reserved split"):
                    runner.evaluate(*args, cfg.submission, lock_only=lock)
            with self.assertRaisesRegex(ValueError, "inside"):
                runner.train(*args[:3], self.data / "submission", official=True)
            for name in ("official", "previews", "submission", "../old"):
                out = self.out.parent / name
                with self.assertRaises(ValueError):
                    runner.train(cfg, self.data, out, out / "submission", official=True)
            runner.write(self.out / "manifest.json", runner.sealed(dict(kind="four-way-v2", started="old")))
            with self.assertRaisesRegex(ValueError, "another run"):
                self.train()

    def test_source_identity_and_validation(self):
        fake = self.fiction()
        with patch.object(runner, "play_all", side_effect=AssertionError("early play")):
            with self.assertRaisesRegex(ValueError, "reviewed inputs"):
                self.train()
            self.assertFalse(self.out.exists())
            path = self.data / f"{self.cfg.training[0]}.json"
            runner.write(path, [])
            inputs = runner.fingerprint(self.cfg, self.data, self.cfg.training)
            with (patch.object(freeze, "TRAINING_DIGEST", digest(inputs["snapshots"])),
                  self.assertRaisesRegex(ValueError, "Insufficient pool")):
                self.train()
            self.assertFalse((self.out / "rounds").exists())
            with fake, self.assertRaisesRegex(ValueError, "reviewed inputs"):
                self.train()

    def test_interrupted_selection_recovery_and_read_only_freeze(self):
        args = self.cfg, self.data, self.out, self.release
        calls = []
        play = runner.play_all

        def committed(board, memories):
            lock = runner.read(self.out / "selections" / f"{len(calls)+1}.json")
            self.assertEqual(lock["selection"]["selected"], candidate_id(board))
            self.assertEqual(tuple(memories), tuple(LIMITS))
            calls.append(memories)
            return play(board, memories)

        original = runner.sessions

        def stop(pool):
            if len(calls) == 2:
                raise InterruptedError
            return original(pool)

        with self.fiction(), patch.object(runner, "play_all", committed):
            with patch.object(runner, "sessions", stop), self.assertRaises(InterruptedError):
                self.train()
            self.assertEqual(len(calls), 2)
            self.assertFalse((self.out / "frozen.json").exists())
            locked = self.out / "selections/3.json"
            before = locked.read_bytes()
            first = self.out / "rounds/1.json"
            saved = first.read_bytes()
            with patch.object(runner, "prepare", side_effect=AssertionError("regenerated")):
                with self.assertRaisesRegex(ValueError, "reserved split"):
                    runner.evaluate(*args, self.cfg.submission)
                with patch.object(freeze, "PLAYER_V3", "bad"), self.assertRaisesRegex(ValueError, "player-v3"):
                    self.train()
                with patch.object(freeze, "ANALYSIS", "bad"), self.assertRaisesRegex(ValueError, "frozen creator"):
                    self.train()
                runner.write(first, {})
                with self.assertRaisesRegex(ValueError, "damaged checkpoint"):
                    self.train()
                first.write_bytes(saved)
            resumed = self.train()
            self.assertEqual(first.read_bytes(), saved)
            self.assertEqual(locked.read_bytes(), before)
            self.assertEqual(len(calls), 5)
            self.assertEqual(len({id(m) for batch in calls for m in batch.values()}), 15)
            self.assertEqual(set(runner.verified(self.out / "manifest.json")["snapshots"]),
                             set(self.cfg.training))
            with (patch.object(runner, "write", side_effect=AssertionError("wrote on verification")),
                  patch.object(runner, "prepare", side_effect=AssertionError("regenerated"))):
                frozen, _ = runner.verify_training(*args, official=True)
                self.assertEqual(resumed, self.train())
                with self.assertRaisesRegex(ValueError, "reserved split"):
                    runner.evaluate(*args, self.cfg.submission, lock_only=True)
            self.assertEqual(len(calls), 5)
            self.assertFalse((self.out / "choices").exists())

        clean = self.out.parent / "clean"
        with self.fiction():
            self.assertEqual(resumed, runner.train(self.cfg, self.data, clean, clean / "submission",
                                                   official=True))
        self.assertEqual(frozen["initial"], {})
        self.assertEqual(frozen["learned"], runner.read(clean / "frozen.json")["learned"])
        for i in range(1, 6):
            a, b = (runner.read(root / "rounds" / f"{i}.json")["content"] for root in (self.out, clean))
            for key in ("before", "after", "puzzle", "ranking", "contributions", "observations"):
                self.assertEqual(a[key], b[key])
            self.assertEqual(a["log"]["explanation"], b["log"]["explanation"])
