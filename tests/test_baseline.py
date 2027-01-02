"""Integration tests run on fictional reports only, in an empty temporary workspace."""
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import baseline, freeze, game, runner
from crossword.contracts import Config, LIMITS
from crossword.creator.select import digest
from crossword.engine import build
from crossword.player import strategy
from crossword.validation import validate, validate_round
from stories import story
from test_grid import fixture
from test_player import miniature
from test_runner import create_fixture


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class BaselineTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = Config.load("config/run.json")
        self.data = self.root / "data"
        self.runs = self.root / "runs"
        self.out = self.runs / "first"
        self.day = self.data / f"{self.cfg.development}.json"
        runner.write(self.day, [story(e.answer.title(), i, self.cfg.development)
                                for i, e in enumerate(fixture())])

    def replay(self):
        return baseline.run(self.cfg, self.data, self.runs, "first")

    def test_development_report_rebuilds_without_private_trace_or_update(self):
        out = self.runs / "previews"
        with patch.object(runner, "update", side_effect=AssertionError("development learned")):
            runner.development(self.cfg, self.data, out)
        (out / "dev.trace.json").unlink()
        puzzle = runner.read(out / "dev.json")
        self.assertEqual(set(puzzle), {"puzzle_id", "news_date", "grid", "words", "plays"})
        _, sessions = validate_round(puzzle)
        report = runner.read(out / "dev.observations.json")
        self.assertEqual(digest(report), digest([asdict(s) for s in sessions]))
        prior = runner.read(out / "dev.accessibility.json")["before"]
        self.assertEqual(len(prior), 24)
        self.assertTrue(all(row["raw"] == .5 and row["base"] == .65 for row in prior.values()))
        self.assertEqual({p.name for p in out.iterdir()},
                         {"dev.json", "dev.observations.json", "dev.accessibility.json",
                          "dev.crossings.json"})

    def test_one_choice_three_fresh_readers_and_read_only_reproduction(self):
        # No training/evaluation snapshots exist. Even a read would fail.
        with (patch.object(runner, "update", side_effect=AssertionError("unexpected update")),
              patch.object(runner, "trial", wraps=runner.trial) as trial,
              patch.object(game, "public_board", wraps=game.public_board) as shown):
            first = self.replay()
            trial.assert_called_once()
            board = trial.call_args.args[0]
            self.assertEqual(len(shown.call_args_list), 6)  # three ordinary + three hidden swaps
            self.assertTrue(all(c.args[0] is board for c in shown.call_args_list))
            saved = snapshot(self.runs)
            game.play_all(miniature(), game.sessions([]))
            with patch.object(runner, "write", side_effect=AssertionError("unexpected write")):
                again = self.replay()
        self.assertEqual((first["status"], again["status"]), ("created", "verified"))
        for key in ("choice", "player", "plays_digest", "hidden_swaps"):
            self.assertEqual(first[key], again[key])
        self.assertEqual(saved, snapshot(self.runs))
        self.assertEqual(len(saved), 4)
        manifest = runner.read(self.out / "manifest.json")
        self.assertEqual(manifest["initial_state"], {})
        self.assertEqual(set(manifest["routes"]["planned"]), set(LIMITS))
        for play in runner.read(self.out / "puzzle.json")["plays"]:
            row = manifest["routes"]["observed"][play["persona"]]
            self.assertEqual(row["first"], play["attempts"][0]["word"])
            self.assertEqual(row["stop"] == "quit", play["gave_up"])
        self.assertEqual(set(manifest["hidden_swaps"]), set(LIMITS))
        for counts in manifest["hidden_swaps"].values():
            self.assertEqual(sum(counts.values()), len(fixture()))
            self.assertGreater(counts["hidden_bodies"], counts["full_articles"])
        self.assertEqual(list(manifest["inputs"]["snapshots"]), [self.cfg.development])
        self.assertEqual(manifest["inputs"]["player"], freeze.PLAYER_V3)
        self.assertEqual(manifest["inputs"]["seed"], 1703)
        self.assertEqual(manifest["inputs"]["policy"]["limits"], LIMITS)
        self.assertEqual(manifest["inputs"]["policy"]["full_text"],
                         {p: p.removesuffix("_fan") for p in LIMITS})
        puzzle = runner.read(self.out / "puzzle.json")
        self.assertEqual(digest(puzzle["plays"]), first["plays_digest"])
        self.assertEqual(digest(asdict(game.public_board(validate(puzzle)))),
                         digest(runner.read(self.out / "masked.json")))

    def test_source_lock_rejects_drift_even_on_first_use(self):
        sources = runner.fingerprint(self.cfg, self.data, [])["policy"]["files"]
        self.assertEqual(set(sources), {"contracts.py", "clues.py", "game.py", "player/__init__.py",
                                        "player/solver.py", "player/reader.py", "player/strategy.py",
                                        "player/vocabulary.py"})
        for name in (*sources, "player/extra.py"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "fingerprint"):
                freeze.player_lock(sources | {name: "changed"})
        with patch.object(strategy, "CLOSE", .13), self.assertRaisesRegex(ValueError, "settings"):
            self.replay()
        with patch.dict(LIMITS, sports_fan=4), self.assertRaisesRegex(ValueError, "limits"):
            self.replay()
        with patch.object(freeze.solver, "DEFINITIONS", {}), self.assertRaisesRegex(
                ValueError, "vocabulary"):
            self.replay()
        self.assertFalse(self.out.exists())

    def test_split_seed_and_historical_directories_fail_closed(self):
        for name in (None, "", "..", "../official", r"..\official", "official", "OffiCIAL",
                     "player", "player-v3", "qa", "creator", "previews", "NUL", "COM1", "a"*65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                baseline.run(self.cfg, self.data, self.runs, name)
        other = replace(self.cfg, development=self.cfg.evaluation[0],
                        evaluation=(self.cfg.development, *self.cfg.evaluation[1:]))
        with patch.object(runner, "fingerprint", side_effect=AssertionError("opened inputs")):
            for cfg in (other, replace(self.cfg, seed=99)):
                with self.assertRaises(ValueError):
                    baseline.run(cfg, self.data, self.runs, "first")
            with self.assertRaises(ValueError):
                freeze.development_only(other)
            with self.assertRaisesRegex(ValueError, "reserved split"):
                runner.train(self.cfg, self.data, self.out, self.out / "submission")
            with self.assertRaisesRegex(ValueError, "reserved split"):
                runner.evaluate(self.cfg, self.data, self.out, self.out / "submission",
                                self.cfg.submission)
        self.assertFalse(self.runs.exists())

    def test_corrupt_or_incomplete_evidence_is_never_repaired_by_replay(self):
        self.replay()
        with patch.object(baseline, "build", side_effect=AssertionError("rebuilt despite drift")):
            for name in (*baseline.ARTIFACTS, "manifest.json"):
                path = self.out / name
                old = path.read_bytes()
                obj = runner.read(path)
                if name == "manifest.json":
                    obj["inputs"]["player"] = "different"
                else:
                    obj["unexpected"] = True
                runner.write(path, obj)
                changed = snapshot(self.runs)
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.replay()
                self.assertEqual(snapshot(self.runs), changed)
                path.write_bytes(old)
            self.day.write_bytes(self.day.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "inputs changed"):
                self.replay()
            (self.out / "trace.json").unlink()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                self.replay()
            self.assertFalse((self.out / "trace.json").exists())

    def test_public_play_boundary_and_same_opening_view(self):
        board, pool, _ = build(self.cfg, self.cfg.development, self.data, {})
        seen = []
        def decide(view, memory, feedback):
            if not feedback:
                seen.append((memory.persona, view))
            return game.choose(view, memory, feedback)
        for persona, memory in game.sessions(pool).items():
            game.play(board, memory, persona, decide)
        self.assertEqual(seen, [(p, board.masked()) for p in LIMITS])
        self.assertEqual(len({id(view) for _, view in seen}), 3)
        result = runner.trial(board, pool, "synthetic", self.cfg.development)
        for field in ("confidence", "candidates", "pencil", "memory", "reason"):
            bad = deepcopy(result["puzzle"])
            bad["plays"][0]["attempts"][0][field] = "private"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "public attempt"):
                validate(bad)
        result["puzzle"]["plays"][0]["trace"] = result["traces"]
        with self.assertRaisesRegex(ValueError, "public play"):
            validate(result["puzzle"])

    def test_validator_rejects_repeated_wrong_word_even_with_new_letters(self):
        board, pool, _ = build(self.cfg, self.cfg.development, self.data, {})
        puzzle = runner.trial(board, pool, "synthetic", self.cfg.development)["puzzle"]
        slot = board.slots[0]
        crossing = next(i for i, s in enumerate(board.slots[1:], 1)
                        if set(slot.cells()).intersection(s.cells()))
        wrong = "".join(ch if cell in set(board.slots[crossing].cells()) else "X"
                        for ch, cell in zip(board.entries[0].answer, slot.cells()))
        self.assertNotEqual(wrong, board.entries[0].answer)
        miss = dict(word=slot.id, guess=wrong)
        hit = dict(word=board.slots[crossing].id, guess=board.entries[crossing].answer)
        attempts = [miss, hit, miss, *(dict(word=s.id, guess="") for s in board.slots
                                      if s.id not in (slot.id, hit["word"]))]
        puzzle["plays"][0].update(attempts=attempts[:5], words_solved=1, gave_up=True)
        with self.assertRaisesRegex(ValueError, "ineligible retry"):
            validate(puzzle)
        attempts[2] = dict(word=slot.id, guess="")
        puzzle["plays"][0]["attempts"] = attempts[:5]
        validate(puzzle)

    def test_no_partial_commit_or_reuse_as_training(self):
        with patch.object(runner, "write", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.replay()
        self.assertFalse((self.out / "manifest.json").exists())
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.replay()
        baseline.run(self.cfg, self.data, self.runs, "complete")
        out = self.runs / "complete"
        saved = snapshot(out)
        cfg = create_fixture(self.data)
        with self.assertRaisesRegex(ValueError, "another run"):
            runner.train(cfg, self.data, out, out / "submission")
        self.assertEqual(snapshot(out), saved)


class LegacyBoundaryTests(TestCase):
    def test_resume_checks_player_before_play_and_reconciles_without_audit(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = create_fixture(root)
            out = root / "runs" / "synthetic"
            release = out / "submission"
            with self.assertRaisesRegex(ValueError, "inside this run"):
                runner.train(cfg, root, out, root / "submission")
            # Stop after the first synthetic checkpoint.
            real = runner.prepare
            def once(config, date, data, **kwargs):
                if date != cfg.training[0]:
                    raise InterruptedError
                return real(config, date, data, **kwargs)
            with patch.object(runner, "prepare", once), self.assertRaises(InterruptedError):
                runner.train(cfg, root, out, release)
            record = runner.read(out / "rounds/1.json")
            def reconcile(data):
                return runner.checkpoint(data, 1, cfg.training[0], {})
            original = reconcile(record)
            changed = deepcopy(record)
            changed["content"]["traces"] = {"confidence": -1, "pencil": ["FAKE"]}
            with self.assertRaisesRegex(ValueError, "damaged"):
                reconcile(changed)
            # Re-seal only in memory to isolate learner inputs from storage integrity.
            for remove in (False, True):
                if remove:
                    del changed["content"]["traces"]
                changed["digest"] = digest(changed["content"])
                with patch.object(runner, "update", wraps=runner.update) as update:
                    self.assertEqual(reconcile(changed), original)
                    _, expected = validate_round(record["content"]["puzzle"])
                    self.assertEqual(update.call_args.args[2], expected)
            changed["content"]["observations"][0]["attempts"][0]["pattern"] = "FORGED"
            changed["digest"] = digest(changed["content"])
            with self.assertRaisesRegex(ValueError, "differ from public attempts"):
                reconcile(changed)
            path = out / "manifest.json"
            runner.write(path, runner.read(path) | {"player": "changed"})
            saved = snapshot(root)
            with (patch.object(runner, "prepare", side_effect=AssertionError("played after drift")),
                  self.assertRaisesRegex(ValueError, "Locked inputs changed")):
                runner.train(cfg, root, out, release)
            self.assertEqual(snapshot(root), saved)
