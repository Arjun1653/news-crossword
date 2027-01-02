"""Fictional fixture. Exercise only the separate P3.5b gate after training."""
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import lock_evaluation as gate
from crossword import freeze, runner
from crossword.creator.select import digest
from test_runner import create_fixture


class OfficialLock(TestCase):
    def test_guards_interruption_commit_and_reverification(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            data = Path(tmp)
            config = create_fixture(data)
            runs = data / "runs"
            out = runs / gate.RUN_ID
            args = config, data, runs, gate.RUN_ID, config.submission

            def pin(dates):
                return digest(runner.fingerprint(config, data, dates)["snapshots"])

            stack.enter_context(patch.object(freeze, "OFFICIAL", config))
            stack.enter_context(patch.object(freeze, "TRAINING_DIGEST", pin(config.training)))
            stack.enter_context(patch.object(gate, "SNAPSHOTS", pin(config.evaluation)))
            with patch.object(runner, "fingerprint", side_effect=AssertionError("early access")):
                with self.assertRaisesRegex(ValueError, "training freeze"):
                    gate.lock_evaluation(*args)
                for invalid in ((replace(config, seed=13), *args[1:]),
                                (*args[:-1], "2010-01-11"), (*args[:3], "official", config.submission)):
                    with self.assertRaisesRegex(ValueError, "approved"):
                        gate.lock_evaluation(*invalid)

            runner.train(config, data, out, out / "submission", official=True)
            trained = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
            frozen = out / "frozen.json"
            stack.enter_context(patch.object(gate, "FROZEN_SHA256", sha256(trained[frozen]).hexdigest()))
            for name in ("play_all", "sessions", "_score", "_audit", "trial", "train"):
                stack.enter_context(patch.object(runner, name, side_effect=AssertionError(name)))
            day = data / f"{config.evaluation[-1]}.json"
            for path in (day, frozen, out / "rounds/1.json"):
                old = path.read_bytes()
                path.write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    gate.lock_evaluation(*args)
                path.write_bytes(old)
            self.assertFalse((out / "choices").exists())

            real = runner.prepare
            calls = []

            def interrupt(cfg, date, root, **kwargs):
                if len(calls) == 3:
                    raise InterruptedError
                calls.append(date)
                return real(cfg, date, root, **kwargs)

            with patch.object(runner, "prepare", interrupt), self.assertRaises(InterruptedError):
                gate.lock_evaluation(*args)
            self.assertFalse((out / "evaluation.json").exists())
            self.assertFalse((out / "choices/commit.json").exists())
            first = out / "choices/1-initial.json"
            original = first.read_bytes()
            first.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                gate.lock_evaluation(*args)
            first.write_bytes(original)
            with patch.object(runner, "prepare", wraps=real) as resumed:
                result = gate.lock_evaluation(*args)
                self.assertEqual(resumed.call_count, 3)
            self.assertEqual(first.read_bytes(), original)
            self.assertEqual(result["manifest"], runner.read(out / "choices/commit.json")["manifest"])
            self.assertEqual(set(result["dates"]), set(config.evaluation))
            for pools in result["dates"].values():
                for gen, arms in (("initial", "AC"), ("learned", "BD")):
                    self.assertEqual(set(pools[gen]["choices"]), set(arms))
                    self.assertGreater(pools[gen]["audit_size"], 0)
            with (patch.object(runner, "prepare", side_effect=AssertionError("regenerated")),
                  patch.object(runner, "write", side_effect=AssertionError("rewritten"))):
                self.assertEqual(result, gate.lock_evaluation(*args))
                for path in (first, day, out / "choices/inputs.json", out / "choices/commit.json",
                             out / "evaluation.json"):
                    old = path.read_bytes()
                    path.write_bytes(b"{}")
                    with self.assertRaises(ValueError):
                        gate.lock_evaluation(*args)
                    path.write_bytes(old)
                first.unlink()
                with self.assertRaisesRegex(ValueError, "lock sequence"):
                    gate.lock_evaluation(*args)
            self.assertEqual(trained, {p: p.read_bytes() for p in trained})
            self.assertFalse((out / "evaluation").exists())
            self.assertFalse((out / "audit").exists())
