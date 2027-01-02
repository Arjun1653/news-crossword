"""All news and calendar dates in these tests are synthetic."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.contracts import Config, LIMITS, INTERESTS
from crossword.creator.grid import generate
from crossword.creator.select import rank, variants
from crossword.evaluation import summary
from crossword.creator.crossings import opportunities
from crossword.learning import empty_state, estimate, update
from crossword.observations import observe
from crossword.validation import validate
from test_grid import fixture
from stories import story


def create_fixture(root):
    cfg = Config("2010-01-01", tuple(f"2010-01-0{i}" for i in range(2, 7)),
                 ("2010-01-07", "2010-01-08", "2010-01-09"), "2010-01-10",
                 "extractive", 47, 8000)
    for date in (cfg.development, *cfg.training, *cfg.evaluation):
        items = []
        for i, entry in enumerate(fixture()):
            name = entry.answer.title()
            items.append(story(name, i, date))
        runner.write(root / f"{date}.json", items)
    return cfg


class LearningTests(TestCase):
    def test_shrinkage_and_retry(self):
        self.assertEqual(estimate({"g": [3, 1]}, "g"), .625)
        self.assertEqual(estimate({"g": [1, 3]}, "g"), .375)
        self.assertEqual(estimate({}, "g"), .5)
        board = generate(fixture(), 5, 10000, 1)[0][0]
        first = board.slots[0]
        i = next(i for i, slot in enumerate(board.slots[1:], 1)
                 if set(first.cells()).intersection(slot.cells()))
        crossing = board.slots[i].id
        plays = []
        for name, limit in LIMITS.items():
            moves = []
            if name == "sports_fan":
                moves = [dict(word=first.id, guess=""),
                         dict(word=crossing, guess=board.entries[i].answer),
                         dict(word=first.id, guess=board.entries[0].answer)]
            blanks = [dict(word=s.id, guess="") for s in board.slots
                      if s.id not in (first.id, crossing)]
            plays.append(dict(persona=name, gave_up=True, words_solved=2 if moves else 0,
                              attempts=moves + blanks[:limit]))
        state, scores, changes, _ = update({}, board, observe(board, plays), opportunities(board, []))
        self.assertEqual(sum(pair[0] for pair in state["groups"].values()), 2)
        self.assertEqual(sum(pair[1] for pair in state["groups"].values()), sum(LIMITS.values()))
        self.assertEqual(scores["sports_fan"], dict(solved=2, misses=4, quit=True, unattempted=3))
        key = "sports_fan/" + first.id
        self.assertEqual(sum(c["successes"].count(key) for c in changes), 1)
        self.assertFalse(any(key in c["failures"] for c in changes))

    def test_reverse_feedback_changes_preference(self):
        candidates = fixture()
        board = generate(candidates, 5, 10000, 1)[0][0]
        alternate = replace(board, entries=tuple(replace(e, style="indirect") for e in board.entries))
        options = {"a": board, "b": alternate}
        def preference(style):
            counts = {f"{topic}/headline/{style}": [2, 1] for topic in ("own", "other")}
            learned = empty_state() | dict(groups=counts, observations=6)
            return rank(options, candidates, learned)[0]["id"]
        self.assertEqual(preference("direct"), "a")
        self.assertEqual(preference("indirect"), "b")
        self.assertEqual(rank(options, candidates, {})[0]["id"], "a")

    def test_metrics(self):
        rows = [dict(words_solved=n, persona=p, attempts=[], gave_up=False)
                for p, n in zip(LIMITS, (8, 5, 3))]
        self.assertEqual(summary(rows)["hits"], 1)
        self.assertEqual(summary(rows)["mean_distance"], 4/3)

    def test_resume_and_frozen_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            cfg = create_fixture(data)
            out = data / "runs" / "rehearsal"
            release = out / "submission"
            original = runner.prepare
            def interrupt(config, date, root, **kwargs):
                if date == config.training[2]:
                    raise InterruptedError
                return original(config, date, root, **kwargs)
            with patch.object(runner, "prepare", interrupt), self.assertRaises(InterruptedError):
                runner.train(cfg, data, out, release)
            self.assertEqual(len(list((out / "rounds").glob("*.json"))), 2)
            snapshot = (out / "rounds/1.json").read_bytes()
            resumed = runner.train(cfg, data, out, release)
            self.assertEqual(snapshot, (out / "rounds/1.json").read_bytes())
            self.assertEqual(resumed, runner.train(cfg, data, out, release))
            other = data / "runs" / "other"
            self.assertEqual(resumed, runner.train(cfg, data, other, other / "submission"))
            for step in range(1, 6):
                path = f"rounds/{step}.json"
                a, b = (runner.read(folder / path)["content"] for folder in (out, other))
                for field in ("after", "ranking", "puzzle", "observations", "contributions"):
                    self.assertEqual(a[field], b[field])
            missing = other / "rounds/3.json"
            missing.unlink()
            with (patch.object(runner, "prepare", side_effect=AssertionError("regenerated")),
                  self.assertRaisesRegex(ValueError, "missing earlier")):
                runner.train(cfg, data, other, other / "submission")
            self.assertEqual(len((release/"improvement.jsonl").read_text().splitlines()), 5)
            with self.assertRaises(ValueError):
                runner.train(replace(cfg, seed=40), data, out, release)
            frozen = (out/"frozen.json").read_bytes()
            with self.assertRaises(ValueError):
                runner.evaluate(cfg, data, out, release, "2010-01-11")
            def evaluate(**kwargs):
                return runner.evaluate(cfg, data, out, release, cfg.submission, **kwargs)

            day = data / (cfg.evaluation[-1] + ".json")
            previous = day.read_bytes()
            day.unlink()
            with self.assertRaises(FileNotFoundError):
                evaluate()
            day.write_bytes(previous)
            with (patch.object(runner, "play_all", side_effect=AssertionError("early play")),
                  patch.object(runner, "prepare", wraps=original) as search):
                plan = evaluate(lock_only=True)
                self.assertEqual(search.call_count, 6)
                self.assertEqual(set(plan), set(cfg.evaluation))
                for choices in plan.values():
                    self.assertEqual(set(choices["initial"]["ids"]), {"A", "C"})
                    self.assertEqual(set(choices["learned"]["ids"]), {"B", "D"})
                self.assertFalse((out / "evaluation").exists())
                for path in (out / "choices/3-learned.json", out / "evaluation.json",
                             out / "frozen.json", release / "improvement.jsonl", day):
                    saved = path.read_bytes()
                    path.write_bytes(b"{}")
                    with self.assertRaises(ValueError):
                        evaluate()
                    path.write_bytes(saved)
                path = out / "choices/1-initial.json"
                saved = path.read_bytes()
                path.unlink()
                with self.assertRaisesRegex(ValueError, "Missing lock"):
                    evaluate()
                path.write_bytes(saved)
                self.assertEqual(search.call_count, 6)

            score = runner.trial
            def stop(board, pool, name, date):
                if name == "B-2":
                    raise InterruptedError
                return score(board, pool, name, date)

            with patch.object(runner, "trial", stop), self.assertRaises(InterruptedError):
                evaluate()
            self.assertFalse((out / "audit").exists())
            self.assertFalse(list(release.glob("*.json")))
            partial = list((out / "evaluation").glob("*.json"))
            self.assertEqual(len(partial), 6)

            def snapshot():
                return {p: p.read_bytes() for p in out.rglob("*") if p.is_file()
                        and "audit" not in p.parts and p.name != "pool-audit.json"}

            audit = runner._audit
            def isolated(*args):
                self.assertEqual(len(list((out / "evaluation").glob("*.json"))), 12)
                before = snapshot()
                audit(*args)
                self.assertEqual(snapshot(), before)

            with (patch.object(runner, "prepare", side_effect=AssertionError("regenerated")),
                  patch.object(runner, "trial", wraps=score) as calls,
                  patch.object(runner, "_audit", isolated)):
                results = evaluate()
                self.assertEqual(calls.call_count, 6)
            self.assertEqual(len(results["pairs"]), 9)
            for arm in "ABCD":
                self.assertEqual(results["totals"][arm]["total"], 9)
            report = runner.read(out / "pool-audit.json")
            for i, (date, arms) in enumerate(results["results"].items(), 1):
                for name, labels in (("initial", "AC"), ("learned", "BD")):
                    entry = plan[date][name]
                    self.assertEqual(report["dates"][date][name]["n"], entry["audit"]["unique"])
                    for arm in labels:
                        self.assertEqual(arms[arm]["pool"], entry["pool"])
                        self.assertEqual(arms[arm]["candidate"], entry["ids"][arm])
                delivered = runner.read(release / f"final-{i}.json")
                self.assertEqual(delivered["plays"], arms["D"]["plays"])
                self.assertEqual(delivered, runner.verified(out / "evaluation" / f"final-{i}.json")["puzzle"])
            self.assertEqual(frozen, (out/"frozen.json").read_bytes())
            self.assertEqual(len(list(release.glob("*.json"))), 3)
            with (patch.object(runner, "play_all", side_effect=AssertionError("played twice")),
                  patch.object(runner, "write", side_effect=AssertionError("overwrote evidence"))):
                self.assertEqual(evaluate(), results)
            final = runner.read(release/"final-1.json")
            validate(final)
            final["words"][0]["row"] += 1
            with self.assertRaises(ValueError):
                validate(final)
            (data / (cfg.training[0] + ".json")).write_text("[]")
            with self.assertRaises(ValueError):
                runner.train(cfg, data, out, release)
