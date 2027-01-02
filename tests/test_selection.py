"""T04/T11. Construct once, compare predictions, then verify the choice independently."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.contracts import LIMITS
from crossword.creator.decision import compare_selectors, explain, margin
from crossword.creator.generation import construct
from crossword.creator.grid import generate, reconstruct
from crossword.creator.select import candidate_id, digest, objective, rank, variants
from crossword.learning import empty_state
from test_generation import bank, feedback
from test_grid import fixture
from test_routes import fixed, history
from test_runner import create_fixture


def layouts():
    entries = bank()
    # Two fixed, independently reconstructed layouts from the fictional fact bank.
    words = {e.answer: e for e in entries}
    a = reconstruct(("######L##", "#####PARK", "###A##W##", "#P#PEONY#", "#E#P#R###",
                     "#A#LEAF##", "TREE#N###", "#####G###", "#####E###"),
                    [words[w] for w in "LAWN PARK APPLE PEONY PEAR ORANGE LEAF TREE".split()])
    b = reconstruct(("######L##", "#S###PARK", "#A#T##W##", "#GARDEN##", "#E#E#####",
                     "##LEAF###", "##I######", "##M######", "GREEN####"),
                    [words[w] for w in "LAWN SAGE PARK TREE GARDEN LEAF LIME GREEN".split()])
    return a, b, variants([a, b], entries), entries


class Selection(TestCase):
    def test_verified_feedback_reverses_two_complete_layouts(self):
        a, b, boards, entries = layouts()
        self.assertEqual(len(boards), 2)
        self.assertEqual(feedback(True, single=True)[0]["groups"], feedback(False, single=True)[0]["groups"])
        for reverse, expected in ((False, a), (True, b)):
            state, refs = feedback(reverse, single=True)
            prior = deepcopy(state)
            comparison = compare_selectors(boards, entries, state, history=refs)
            choice = comparison["selection"]
            self.assertEqual(state, prior)
            self.assertEqual(choice["initial"]["winner"]["id"], candidate_id(b))
            self.assertEqual(choice["initial"]["margin"]["criterion"], "worst_miss_probability")
            self.assertEqual(boards[choice["selected"]], expected)
            self.assertEqual(choice["current"]["margin"]["criterion"], "worst_distance")
            self.assertEqual(choice["changed"], not reverse)
            self.assertEqual(choice["original_choice_rescored"]["rank"], 1 if reverse else 2)
            self.assertEqual(choice["margin_over_original"] is None, reverse)
            if not reverse:
                gains = choice["margin_over_original"]["distance_reduction"]
                self.assertGreater(gains["sports_fan"], 0)
                self.assertGreater(gains["entertainment_fan"], 0)
            self.assertAlmostEqual(choice["current"]["margin"]["advantage"]["worst_distance"],
                                   .054582055899 if reverse else .135713691701)
            evidence = comparison["evidence"]
            self.assertEqual(evidence["prior_attempts"], refs)
            self.assertEqual(set(evidence["effects"]), {candidate_id(b), candidate_id(expected)})
            for key, slots in evidence["effects"].items():
                self.assertEqual(len(slots), 24)
                for name in LIMITS:
                    rows = [v for k, v in slots.items() if k.startswith(name + "/")]
                    def prediction(which):
                        return next(r["predicted"][name] for r in comparison[which] if r["id"] == key)
                    self.assertAlmostEqual(sum(r["delta"] for r in rows),
                                           prediction("ranking") - prediction("initial_ranking"))
            with self.assertRaisesRegex(ValueError, "attempt references"):
                compare_selectors(boards, entries, state, history=refs[:-1])

    def test_only_retry_counts_change_preference_on_identical_words_and_clues(self):
        entries = fixed()
        boards, _ = construct(entries, 1703, 24000, {})
        pair = {k: b for k, b in boards.items() if b.grid[0] in ("#######P#", "#P#######")}
        self.assertEqual(len(pair), 2)
        for board in pair.values():
            self.assertEqual(set(board.entries), set(entries))
        for retries, targets in (([0, 6], 2), ([6, 0], 1)):
            state = history([10, 4], [10, 4])
            state["retries"]["distinguishing"] = retries
            result = compare_selectors(pair, entries, state)
            winner = result["ranking"][0]
            self.assertEqual(len({e["target"] for e in winner["edges"] if e["value"]}), targets)
            # ROLE and GOAL are ordinary terms, six entries have no type.
            base, ordinary = Fraction(12, 18), Fraction(136, 180)
            coefficient = Fraction(2 + retries[0], 20)
            expected = 6*base + 2*ordinary + coefficient * base * (1-ordinary)
            if targets == 2:
                expected += coefficient * ordinary * (1-base)
            for estimate in winner["predicted"].values():
                self.assertAlmostEqual(estimate, float(expected), places=14)
            self.assertIsNone(result["evidence"]["prior_attempts"])

    def test_tie_singleton_and_missing_choices(self):
        # Unique numeric cues prevent shared-context competition breaking this tie.
        items = [replace(e, clue=f"entry {i}") for i, e in enumerate(fixture())]
        boards = generate(items, 5, 10000, 5)[0]
        options = {candidate_id(b): b for b in boards}
        state = history([4, 3], [4, 3])
        result = compare_selectors(options, items, state)
        self.assertEqual(result, compare_selectors(dict(reversed(options.items())), items[::-1], state))
        choice = result["selection"]
        self.assertEqual(choice["status"], "unchanged")
        for key in ("initial", "current"):
            podium = choice[key]
            self.assertEqual(podium["tied_leaders"], sorted(options))
            self.assertEqual(podium["winner"]["id"], min(options))
            self.assertEqual(podium["margin"]["criterion"], "stable_id")
            self.assertFalse(any(podium["margin"]["advantage"].values()))
        only = compare_selectors({min(options): options[min(options)]}, items, state)["selection"]
        self.assertEqual(only["status"], "single_option")
        for key in ("initial", "current"):
            self.assertIsNone(only[key]["runner_up"])
            self.assertIsNone(only[key]["margin"])
            self.assertEqual(only[key]["tied_leaders"], [])
        with self.assertRaisesRegex(ValueError, "nonempty"):
            compare_selectors({}, items, {})
        with self.assertRaisesRegex(ValueError, "invalid candidate"):
            compare_selectors({"substitute": boards[0]}, items, {})
        with self.assertRaisesRegex(ValueError, "invalid candidate"):
            compare_selectors(options, [], {})
        with self.assertRaisesRegex(ValueError, "identical"):
            explain(result["ranking"][:-1], result["initial_ranking"], state)

    def test_each_persona_can_be_the_only_decisive_reader(self):
        board = generate(fixture(), 5, 10000, 1)[0][0]
        for reader in LIMITS:
            index = next(i for i, e in enumerate(board.entries) if e.article.topic + "_fan" == reader)
            entry = board.entries[index]
            other = replace(entry, article=replace(entry.article, url=entry.article.url + "/detail",
                                                   title="An unrelated headline"))
            alt = reconstruct(board.grid, board.entries[:index] + (other,) + board.entries[index+1:])
            options = {candidate_id(b): b for b in (board, alt)}
            for success, expected in (("headline", board), ("detail", alt)):
                groups = {f"own/{source}/direct": [2, 0] if source == success else [0, 2]
                          for source in ("headline", "detail")}
                state = empty_state() | dict(observations=4, groups=groups)
                a, b = rank(options, [entry, other], state)
                self.assertEqual([p for p in LIMITS if a["predicted"][p] != b["predicted"][p]], [reader])
                self.assertEqual(options[a["id"]], expected)

    def test_lexicographic_tradeoffs_precision_and_tiebreak_order(self):
        def score(x, topics=3, info=1, sources=8, key="a"):
            return dict(score=objective(dict(zip(LIMITS, x)), topics, info, sources, key),
                        distances={p: max(5-v, v-6, 0) for p, v in zip(LIMITS, x)})
        win = score([4.5, 6.5, 5], key="z")
        for rival, why in ((score([4.49, 5, 6]), "worst_distance"),
                           (score([4.5, 6.5, 4.99]), "total_distance"),
                           (score([4.5, 6.5, 5], 2, 9), "topic_coverage"),
                           (score([4.5, 6.5, 5], info=.5), "informative_crossings"),
                           (score([4.5, 6.5, 5], sources=7), "source_diversity")):
            self.assertLess(win["score"], rival["score"])
            result = margin(win, rival)
            self.assertEqual(result["criterion"], why)
            self.assertGreater(result["advantage"][why], 0)
        better, worse = score([4.9999999, 5, 6], key="z"), score([4.9999998, 5, 6])
        self.assertLess(better["score"], worse["score"])
        self.assertEqual(margin(better, worse)["advantage"]["worst_distance"], 1e-7)

    def test_same_pool_under_both_selectors_for_each_generation_state(self):
        state, refs = feedback(False)
        pools = []
        with (patch("crossword.game.play", side_effect=AssertionError("played")),
              patch("crossword.runner.sessions", side_effect=AssertionError("read"))):
            for generation in ({}, state):
                boards, stats = construct(bank(), 1703, 2400, generation)
                original = deepcopy((boards, stats))
                pools.append(stats["pool_digest"])
                result = compare_selectors(boards, bank(), state, history=refs)
                self.assertEqual(result["initial_ranking"], rank(boards, bank(), {}))
                for key in ("initial_ranking", "ranking"):
                    self.assertEqual(sorted(r["id"] for r in result[key]), sorted(boards))
                    for r in result[key]:
                        self.assertEqual(set(r), {"id", "score", "predicted", "distances", "edges",
                                                  "risk", "competition"})
                self.assertEqual(result["selection"]["pool_digest"], pools[-1])
                self.assertEqual((boards, stats), original)
        self.assertNotEqual(*pools)


class SelectionReplay(TestCase):
    def test_lock_before_reading_only_winner_played_and_resealed_tampering_rejected(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            cfg = create_fixture(data)
            out = data / "runs" / "selection"
            calls = []
            original = runner.play_all
            read_news = runner.sessions

            def read(pool):
                number = len(calls) + 1
                path = out / "selections" / f"{number}.json"
                self.assertTrue(path.is_file())
                if number == 3:
                    raise InterruptedError
                return read_news(pool)

            def play(board, memories):
                lock = runner.read(out / "selections" / f"{len(calls)+1}.json")
                self.assertEqual(lock["selection"]["selected"], candidate_id(board))
                calls.append(candidate_id(board))
                return original(board, memories)

            with (patch.object(runner, "sessions", read), patch.object(runner, "play_all", play),
                  self.assertRaises(InterruptedError)):
                runner.train(cfg, data, out, out / "submission")
            self.assertEqual(len(calls), 2)
            first = runner.read(out / "rounds/1.json")["content"]
            record = runner.read(out / "rounds/2.json")
            content = record["content"]
            self.assertGreater(len(content["ranking"]), 1)
            self.assertEqual(calls[1], content["ranking"][0]["id"])
            self.assertEqual(len(content["puzzle"]["plays"]), 3)
            for ref in content["evidence"]["prior_attempts"]:
                self.assertEqual(ref["round"], 1)
                play = next(p for p in first["puzzle"]["plays"] if p["persona"] == ref["reader"])
                turns = [i for i, a in enumerate(play["attempts"], 1) if a["word"] == ref["word"]]
                self.assertEqual(ref["turns"], turns)
            self.assertTrue(content["evidence"]["prior_attempts"])

            def verify(saved):
                return runner.checkpoint(saved, 2, cfg.training[1], first["after"], cfg,
                                         history=first["contributions"],
                                         previous=first["log"]["explanation"]["expectation"])

            with (patch.object(runner, "prepare", side_effect=AssertionError("new search")),
                  patch.object(runner, "sessions", side_effect=AssertionError("new play"))):
                self.assertEqual(verify(record)[0], content["after"])
                for path, value in (
                    (("ranking", -1, "predicted", "sports_fan"), 0),
                    (("initial_ranking", 1, "score", 0), -1),
                    (("ranking", 1, "edges"), []),
                    (("ranking", 1, "risk", "sports_fan", "band"), -1),
                    (("ranking", 1, "competition"), {"invalid": 1}),
                    (("contributions", 0, "context"), "invalid"),
                    (("ranking", 1, "words_solved"), 8),
                    (("log", "selection", "current", "margin", "criterion"), "fake"),
                    (("log", "selection", "initial", "tied_leaders"), []),
                    (("log", "selection", "original_choice_rescored", "rank"), 0),
                    (("evidence", "prior_attempts", 0, "turns"), [88]),
                    (("evidence", "effects"), {}),
                    (("contributions", 0, "word"), "99D"),
                    (("masked", "grid"), []),
                ):
                    forged = deepcopy(content)
                    target = forged
                    for part in path[:-1]:
                        target = target[part]
                    target[path[-1]] = value
                    with self.subTest(path=path), self.assertRaises(ValueError):
                        verify(dict(content=forged, digest=digest(forged)))
            # An interruption after selecting but before playing must not permit a new choice.
            pending = out / "selections/3.json"
            changed = runner.read(pending)
            changed["selection"]["selected"] = "changed"
            runner.write(pending, changed)
            with (patch.object(runner, "sessions", side_effect=AssertionError("played after drift")),
                  self.assertRaisesRegex(ValueError, "Locked inputs changed")):
                runner.train(cfg, data, out, out / "submission")
            locked = out / "selections/2.json"
            runner.write(locked, runner.read(locked) | {"comparison_digest": "changed"})
            with self.assertRaisesRegex(ValueError, "pre-play selection lock"):
                runner.train(cfg, data, out, out / "submission")
