"""Calibration and four-way analysis controls. All reports and dates are fictional."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.contracts import LIMITS
from crossword.creator.features import Features
from crossword.creator.grid import generate
from crossword.evaluation import audit_summary, compare, flags, samples
from crossword.learning import accessibility, empty_state
from test_grid import fixture
from test_runner import create_fixture


def plays(scores):
    return [dict(persona=p, words_solved=n, attempts=[], gave_up=n < 4)
            for p, n in zip(LIMITS, scores, strict=True)]


class ProtocolTests(TestCase):
    def test_frozen_plan_detects_drift_before_input_access(self):
        from crossword.contracts import Config
        config = Config.load("config/run.json")
        settings = runner.protocol()["defaults"]
        self.assertEqual((config.seed, config.search_budget), (settings["seed"], settings["budget"]))
        with (patch.dict(runner.ANCHORS, headline=.72),
              self.assertRaisesRegex(ValueError, "frozen creator")):
            runner.fingerprint(config, Path("missing"), [config.development])

    def test_anchors_only_replace_residual_prior(self):
        for interest, exposure, family, start in (
                ("other", "headline", "ordinary", .90), ("own", "headline", "entity", .65),
                ("own", "detail", "surname", .8), ("other", "detail", "given", .2),
                ("other", "headline", None, .5)):
            tags = Features(f"{interest}/{exposure}/direct", family and f"{exposure}/{family}",
                            f"{interest}/role")
            counts = empty_state()
            cold = accessibility(counts, tags)
            self.assertEqual((cold["base"], cold["raw"], cold["prior_share"]), (start, .5, 1))
            for successes in (0, 2, 4):
                counts["groups"][tags.group] = [successes, 4-successes]
                counts["cues"][tags.cue] = [successes, 4-successes]
                row = accessibility(counts, tags)
                parent = (4*start + successes)/8
                self.assertAlmostEqual(row["base"], (2*parent + (successes + 4*parent)/8)/3)
                self.assertAlmostEqual(row["prior_share"], 5/12)
                self.assertEqual(row["group"]["p"], (2+successes)/8)

    def test_all_contrasts_ties_and_regression(self):
        scores = {"A": (8, 5, 3), "B": (7, 6, 4), "C": (8, 5, 3), "D": (5, 3, 6)}
        days = {day: {arm: dict(plays=plays(values), visible=str(values))
                      for arm, values in scores.items()} for day in ("one", "two", "three")}
        results = compare(days)
        for arm, hits, gap in (("A", 3, 4), ("B", 3, 2), ("C", 3, 4), ("D", 6, 2)):
            row = results["totals"][arm]
            self.assertEqual((row["hits"], row["total"], row["mean_distance"]), (hits, 9, gap/3))
        contrasts = results["contrasts"]
        self.assertEqual(set(contrasts), {"B-A", "D-C", "C-A", "D-B", "D-A"})
        for key, result in contrasts.items():
            new, old = key.split("-")
            self.assertEqual(len(result["pairs"]), 9)
            for pair in result["pairs"]:
                index = tuple(LIMITS).index(pair["persona"])
                a, b = scores[old][index], scores[new][index]
                self.assertEqual((pair["initial"], pair["learned"]), (a, b))
                x, y = (max(5-n, 0, n-6) for n in (a, b))
                expected = "same" if x == y else "closer" if x > y else "further"
                self.assertEqual(pair["outcome"], expected)
        self.assertEqual(contrasts["C-A"]["same_boards"], list(days))
        self.assertEqual(contrasts["D-A"]["hits"], 3)
        self.assertEqual(contrasts["D-B"]["quits"], 3)

    def test_sampling_visible_duplicates_and_unequal_sizes(self):
        boards = generate(fixture(), 5, 10000, 5)[0]
        original = boards[0]
        duplicate = replace(original, entries=tuple(replace(
            e, article=replace(e.article, url="https://fixture.test/other")) for e in original.entries))
        left = dict(zip("abcd", [*boards[:3], duplicate]))
        right = dict(zip("efghi", boards))
        pools = dict(initial=left, learned=right)
        census = samples(pools, 17)
        self.assertEqual(census["initial"]["ids"], list("abc"))
        self.assertEqual(census["initial"]["valid"], 4)
        self.assertEqual(census["learned"]["unique"], 5)
        for cap, size in ((2, 2), (10, 3)):
            result = samples(pools, 17, cap)
            reversed_pools = {k: dict(reversed(v.items())) for k, v in pools.items()}
            self.assertEqual(result, samples(reversed_pools, 17, cap))
            for name, row in result.items():
                self.assertEqual(len(set(row["ids"])), size)
                self.assertLessEqual(set(row["ids"]), set(census[name]["ids"]))

    def test_rate_denominators_and_equal_date_weighting(self):
        good = flags(plays((5, 5, 6)))
        bad = flags(plays((3, 5, 8)))
        self.assertTrue(bad["below_five"] and bad["above_six"] and bad["any_quit"])
        self.assertTrue(flags(plays((5, 6, 8)))["two_or_more"])
        result = audit_summary({"one": dict(initial={"a": good}, learned={"a": bad}),
                                "two": dict(initial=dict.fromkeys("abc", bad), learned={"b": bad})})
        self.assertEqual(result["dates"]["two"]["initial"]["n"], 3)
        self.assertEqual(result["mean_by_date"]["difference"]["all_in_band"], -.5)
        self.assertEqual(result["mean_by_date"]["initial"]["any_quit"], .5)

    def test_no_play_on_early_evaluation_or_missing_facts(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = create_fixture(root)
            out = root / "runs" / "early"
            release = out / "submission"
            (root / f"{cfg.evaluation[0]}.json").unlink()
            with (patch.object(runner, "play_all", side_effect=AssertionError("early play")),
                  patch.object(runner, "fingerprint", side_effect=AssertionError("early input"))):
                with self.assertRaisesRegex(ValueError, "complete training"):
                    runner.evaluate(cfg, root, out, release, cfg.submission)
            with self.assertRaisesRegex(ValueError, "chronological"):
                runner.train(replace(cfg, training=cfg.training[::-1]), root, out, release)
            path = root / f"{cfg.training[0]}.json"
            runner.write(path, [r | dict(title=f"Exhibition account number {i}")
                                for i, r in enumerate(runner.read(path))])
            with (patch.object(runner, "play_all", side_effect=AssertionError("missing facts")),
                  self.assertRaisesRegex(ValueError, "Fact bank")):
                runner.train(cfg, root, out, release)
            self.assertFalse((out / "rounds").exists())
            self.assertFalse((out / "frozen.json").exists())
