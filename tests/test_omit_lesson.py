"""T25 uses only disposable synthetic training and locked choices."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import omit_lesson as lesson
from crossword import freeze, runner
from crossword.creator.select import digest
from demo_explanations import mixed_fixture


class OmitLesson(TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.data = Path(stack.enter_context(TemporaryDirectory()))
        cls.cfg = cfg = replace(mixed_fixture(cls.data), search_budget=1000)
        cls.runs = cls.data / "runs"
        gate = lesson.gate
        cls.out = out = cls.runs / gate.RUN_ID

        def pin(obj, name, value):
            stack.enter_context(patch.object(obj, name, value))

        def snapshots(dates):
            return digest(runner.fingerprint(cfg, cls.data, dates)["snapshots"])

        pin(freeze, "OFFICIAL", cfg)
        pin(freeze, "TRAINING_DIGEST", snapshots(cfg.training))
        pin(gate, "SNAPSHOTS", snapshots(cfg.evaluation))
        runner.train(cfg, cls.data, out, out / "submission", official=True)
        pin(gate, "FROZEN_SHA256", sha256((out / "frozen.json").read_bytes()).hexdigest())
        args = cfg, cls.data, cls.runs, gate.RUN_ID, cfg.submission
        pin(lesson.scoring, "COMMIT", gate.lock_evaluation(*args)["manifest"])
        lesson.scoring.score_evaluation(*args)
        pin(lesson, "SCORED", digest(runner.read(out / "comparison.json")))
        for name in ("sessions", "trial", "play_all", "train", "write", "lock",
                     "_score", "_audit", "_lock_choices"):
            stack.enter_context(patch.object(runner, name, side_effect=AssertionError(name)))

    def inventory(self):
        return {p: sha256(p.read_bytes()).digest() for p in self.data.rglob("*") if p.is_file()}

    def setUp(self):
        before = self.inventory()
        self.addCleanup(lambda: self.assertEqual(before, self.inventory()))

    def compare(self, target, omit):
        return lesson.compare(self.cfg, self.data, self.runs, target, omit)

    def test_non_adjacent_omission_and_restoration(self):
        with patch.object(runner, "prepare", wraps=runner.prepare) as prepare:
            report = self.compare("round-4", 2)
        self.assertEqual([call.args for call in prepare.call_args_list],
                         [(self.cfg, self.cfg.training[3], self.data)] * 2)
        self.assertEqual(report["retained"], [1, 3])
        original, reduced = report["restored"], report["without"]
        state, history = {}, []
        for number in (1, 3):
            c = runner.read(self.out / "rounds" / f"{number}.json")["content"]
            ids = [row["id"] for row in c["ranking"]]
            boards, _ = runner.verify_search(c["search"], c["before"], ids, self.cfg)
            _, sessions = runner.validate_round(c["puzzle"])
            state = runner.update(state, boards[ids[0]], sessions, c["crossings"]["plan"])[0]
            history.extend(c["contributions"])
        self.assertEqual(reduced["state"], state)
        self.assertEqual(reduced["history_digest"], digest(history))
        lock = runner.read(self.out / "selections/4.json")
        self.assertEqual(original["comparison_digest"], lock["comparison_digest"])
        self.assertEqual(original["search_digest"], lock["search_digest"])
        old, new = set(original["ranking"]), set(reduced["ranking"])
        self.assertEqual(report["shared"], sorted(old & new))
        self.assertEqual(report["added"], sorted(new - old))
        self.assertEqual(report["removed"], sorted(old - new))
        self.assertEqual(original["neutral_digest"], reduced["neutral_digest"])
        self.assertIn("Restored and verified", lesson.describe(report))
        self.assertEqual(report, self.compare("round-4", 2))

    def test_cold_start_and_unchanged_membership(self):
        report = self.compare("round-2", 1)
        self.assertEqual(report["without"]["state"]["observations"], 0)
        self.assertEqual(report["without"]["history_digest"], digest([]))
        self.assertFalse(report["removed"] or report["added"])
        self.assertIn("cold start", lesson.describe(report))
        unchanged = dict(report, without=report["restored"], winner_changed=False)
        self.assertIn("Winner unchanged", lesson.describe(unchanged))
        self.assertEqual(lesson.lead(None), "only candidate")
        self.assertIn("stable ID", lesson.lead({"tied": True}))

    def test_last_lesson_on_committed_final(self):
        report = self.compare("final-2", 5)
        self.assertEqual(report["retained"], [1, 2, 3, 4])
        self.assertEqual(report["without"]["state"],
                         runner.read(self.out / "rounds/4.json")["content"]["after"])
        choice = runner.verified(self.out / "choices/2-learned.json")
        self.assertEqual(report["restored"]["winner"], choice["ids"]["D"])
        self.assertEqual(report["restored"]["ranking"], [r["id"] for r in choice["ranks"]["D"]])
        self.assertEqual(report["restored"]["margin"], choice["selection"]["current"]["margin"])

    def test_reject_invalid_target_before_search(self):
        with patch.object(runner, "prepare", side_effect=AssertionError):
            for target, number in (("round-1", 1), ("round-4", 4), ("round-2", 5),
                                   ("final-1", 0), ("final-1", True), ("../final-2", 1)):
                with self.assertRaises(ValueError):
                    self.compare(target, number)
            with self.assertRaises(ValueError):
                lesson.compare(replace(self.cfg, seed=32), self.data, self.runs, "round-4", 1)

    def test_reject_damaged_evidence_and_incomplete_scoring(self):
        with patch.object(runner, "prepare", side_effect=AssertionError):
            for path in (self.out / "comparison.json", self.out / "choices/commit.json",
                         self.out / "choices/1-learned.json", self.out / "frozen.json",
                         self.out / "selections/2.json", self.out / "rounds/2.json",
                         self.data / f"{self.cfg.evaluation[0]}.json"):
                saved = path.read_bytes()
                try:
                    path.write_bytes(b"{}")
                    with self.subTest(path=path), self.assertRaises(ValueError):
                        self.compare("final-1", 5)
                finally:
                    path.write_bytes(saved)

    def test_restoration_mismatch_fails_closed(self):
        search = lesson.search

        def changed(*args):
            return dict(search(*args), comparison_digest="different")

        with patch.object(lesson, "search", changed), self.assertRaisesRegex(ValueError, "restored"):
            self.compare("round-2", 1)

    def test_cli(self):
        args = ["--run-id", lesson.gate.RUN_ID, "--puzzle", "round-4", "--omit-round", "2"]
        report = self.compare("round-4", 2)
        with (patch.object(lesson, "compare", return_value=report),
              patch.object(lesson.Config, "load", return_value=self.cfg),
              redirect_stdout(StringIO()) as output, redirect_stderr(StringIO())):
            self.assertEqual(lesson.main(args + ["--json"]), 0)
            self.assertEqual(json.loads(output.getvalue()), report)
            with self.assertRaises(SystemExit):
                lesson.main(args + ["--run-id", "other"])
            with patch.object(lesson, "compare", side_effect=ValueError):
                self.assertEqual(lesson.main(args), 1)
