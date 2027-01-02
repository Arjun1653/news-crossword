"""Exercise the official scoring boundary only on disposable fictional reports."""
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import lock_evaluation as gate
import score_evaluation as scoring
from crossword import freeze, runner
from crossword.creator.select import digest
from test_runner import create_fixture


class OfficialScoring(TestCase):
    def test_committed_only_interrupt_resume_and_census_isolation(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            data = Path(tmp)
            cfg = replace(create_fixture(data), search_budget=1000)
            runs = data / "runs"
            out = runs / gate.RUN_ID
            args = cfg, data, runs, gate.RUN_ID, cfg.submission

            def pin(dates):
                return digest(runner.fingerprint(cfg, data, dates)["snapshots"])

            stack.enter_context(patch.object(freeze, "OFFICIAL", cfg))
            stack.enter_context(patch.object(freeze, "TRAINING_DIGEST", pin(cfg.training)))
            stack.enter_context(patch.object(gate, "SNAPSHOTS", pin(cfg.evaluation)))
            runner.train(cfg, data, out, out / "submission", official=True)
            stack.enter_context(patch.object(gate, "FROZEN_SHA256",
                                             sha256((out / "frozen.json").read_bytes()).hexdigest()))
            with patch.object(runner, "play_all", side_effect=AssertionError("early play")):
                with self.assertRaises(ValueError):
                    scoring.score_evaluation(*args)
                lock = gate.lock_evaluation(*args)
                with self.assertRaisesRegex(ValueError, "wrong evaluation commit"):
                    scoring.score_evaluation(*args)
            stack.enter_context(patch.object(scoring, "COMMIT", lock["manifest"]))
            stack.enter_context(patch.object(runner, "prepare", side_effect=AssertionError("new search")))
            stack.enter_context(patch.object(runner, "train", side_effect=AssertionError("training")))
            before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}

            def score():
                return scoring.score_evaluation(*args)

            with (patch.object(runner, "play_all", side_effect=AssertionError("early play")),
                  patch.object(runner, "write", side_effect=AssertionError("repaired"))):
                with self.assertRaises(ValueError):
                    scoring.score_evaluation(*args[:-1], "2010-01-11")
                for path in (out / "choices/commit.json", out / "choices/inputs.json",
                             out / "choices/3-learned.json", out / "evaluation.json",
                             out / "frozen.json", data / f"{cfg.evaluation[-1]}.json"):
                    saved = path.read_bytes()
                    path.unlink()
                    with self.assertRaises(ValueError):
                        score()
                    path.write_bytes(b"{}")
                    with self.assertRaises(ValueError):
                        score()
                    path.write_bytes(saved)

            play = runner.play_all
            memories = []

            def counted(board, batch):
                memories.extend(batch.values())
                return play(board, batch)

            stack.enter_context(patch.object(runner, "play_all", counted))
            trial = runner.trial

            def stop(board, pool, name, date):
                if name == "B-2":
                    raise InterruptedError
                return trial(board, pool, name, date)

            with patch.object(runner, "trial", stop), self.assertRaises(InterruptedError):
                score()
            self.assertEqual(len(memories), 18)
            self.assertFalse((out / "comparison.json").exists())
            self.assertFalse((out / "audit").exists())
            first = out / "evaluation/A-1.json"
            saved = first.read_bytes()
            first.unlink()
            with self.assertRaisesRegex(ValueError, "gap"):
                score()
            first.write_bytes(saved)

            # Stop at the boundary after the first complete census pool.
            original_lock = runner.lock

            def pause(path, obj):
                original_lock(path, obj)
                if path == out / "audit/1-initial.json":
                    raise InterruptedError

            with patch.object(runner, "lock", pause), self.assertRaises(InterruptedError):
                score()
            selected = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
            self.assertEqual(selected[first], saved)
            self.assertEqual(len(list((out / "evaluation").glob("*.json"))), 12)
            self.assertEqual(len(list((out / "submission").glob("*.json"))), 3)
            with patch.object(runner, "trial", side_effect=AssertionError("played again")):
                result = score()
            census = sum(v["audit_size"] for row in lock["dates"].values() for v in row.values())
            self.assertEqual(len(memories), (12 + census) * 3)
            self.assertEqual(len(set(map(id, memories))), len(memories))
            for snapshot in (before, selected):
                self.assertEqual(snapshot, {p: p.read_bytes() for p in snapshot})
            self.assertEqual(result["primary"], "D-A")
            for i, day in enumerate(cfg.evaluation, 1):
                final = runner.read(out / f"submission/final-{i}.json")
                self.assertEqual(final["plays"], result["results"][day]["D"]["plays"])
            with (patch.object(runner, "play_all", side_effect=AssertionError("played again")),
                  patch.object(runner, "write", side_effect=AssertionError("rewritten"))):
                self.assertEqual(score(), result)
