"""Controlled checks for the richer selector, learning views and guided starts."""
from copy import deepcopy
from dataclasses import replace
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword.contracts import LIMITS
from crossword.creator.clues import extract
from crossword.creator.crossings import opportunities
from crossword.creator.features import evidence
from crossword.creator.generation import construct, verify_search
from crossword.creator.risk import Competition, distribution
from crossword.creator.select import objective
from crossword.learning import accessibility, checked_state, contributions, empty_state, update
from crossword.news import load_pool
from crossword.observations import observe
from fictional_news import DEVELOPMENT, scenario
from test_accessibility import with_clues
from test_generation import bank, history
from test_observations import comb, retry


class Reliability(TestCase):
    def test_eight_coin_flips_against_full_enumeration(self):
        for limit in LIMITS.values():
            hits = quits = 0
            for moves in product((0, 1), repeat=8):
                solved = streak = 0
                for answer in moves:
                    solved += answer
                    streak = 0 if answer else streak + 1
                    if streak == limit:
                        quits += 1
                        break
                hits += 5 <= solved <= 6
            result = distribution(iter([.5]*8), limit)
            self.assertAlmostEqual(result["band"], hits/256)
            self.assertAlmostEqual(result["quit"], quits/256)
            self.assertEqual(result["variance"], 2)
        with self.assertRaises(ValueError):
            distribution([1.01], 3)

    def test_same_mean_different_variance_and_stop_limits(self):
        certain = [1]*5 + [.5, 0, 0]
        spread = [5.5/8]*8
        self.assertEqual(sum(certain), sum(spread))
        def risks(values):
            return {p: distribution(values, limit) for p, limit in LIMITS.items()}
        a, b = risks(certain), risks(spread)
        self.assertAlmostEqual(a["sports_fan"]["quit"], 3/56)
        self.assertAlmostEqual(a["sports_fan"]["band"], 1-2.5/56)
        self.assertEqual(a["entertainment_fan"]["band"], 1)
        self.assertEqual(a["current_affairs_fan"]["quit"], 0)
        self.assertEqual(risks(certain[::-1]), a)
        forecast = dict.fromkeys(LIMITS, 5.5)
        self.assertLess(objective(forecast, 3, 1, 8, "z", a), objective(forecast, 3, 1, 8, "a", b))
        safer = {p: row | dict(quit=0) for p, row in a.items()}
        self.assertLess(objective(forecast, 3, 1, 8, "z", safer),
                        objective(forecast, 3, 1, 8, "a", a))
        self.assertLess(objective(forecast, 3, 1, 8, "z", safer, .2),
                        objective(forecast, 3, 1, 8, "a", safer, .8))

    def test_competitors_count_once_and_need_distinguishing_crossings(self):
        board = with_clues(comb(), ["Surname of actor Vera", "Melody", "Nest clue", "Road clue"])
        base = board.entries[0]
        other = replace(base, answer="DANCER")
        competition = Competition([base, other, replace(other, style="indirect"),
                                   replace(other, answer="LONG"), replace(other, answer="KITTEN",
                                   clue="Surname of actor Adam")])
        edges = opportunities(board, [])["edges"]
        estimates = {p: {s.id: dict(base=.8) for s in board.slots} for p in LIMITS}
        def pressure(position):
            return competition.pressure(board, [e for e in edges if e["position"] == position],
                                        estimates)["1A"]
        self.assertEqual(pressure(6), dict(count=1, unresolved=1))
        self.assertAlmostEqual(pressure(1)["unresolved"], .2)
        estimates["sports_fan"]["1D"]["base"] = .1
        self.assertAlmostEqual(pressure(1)["unresolved"], .9)

    def test_refinement_reversal_and_partial_pooling(self):
        item = bank()[0]
        tags = evidence(item, "sports_fan")
        self.assertEqual(tags.length, "headline/entity/medium")
        self.assertTrue(tags.context.endswith("/bare"))
        self.assertTrue(evidence(item, "sports_fan", True).context.endswith("/contested"))
        title = replace(item.article, title=f"{item.answer} wins Elm Cup")
        richer = replace(item, article=title, clue="Winner of the Elm Cup")
        self.assertTrue(evidence(richer, "sports_fan").context.endswith("/multiple"))
        for hits in (0, 3):
            state = empty_state() | dict(observations=6, groups={tags.group: [3, 3]},
                                        types={tags.answer_type: [3, 3]},
                                        lengths={tags.length: [hits, 3-hits]},
                                        contexts={tags.context: [hits, 3-hits]})
            row = accessibility(checked_state(state), tags)
            self.assertAlmostEqual(row["base"], (hits + 12*row["pooled"])/15)
            self.assertEqual(row["base"] > row["pooled"], bool(hits))
            for field in ("contexts", "lengths"):
                invalid = deepcopy(state)
                invalid[field][next(iter(invalid[field]))] = [4, 0]
                with self.assertRaises(ValueError):
                    checked_state(invalid)

    def test_context_comes_from_preplay_rivals_and_retry_is_one_outcome(self):
        board = with_clues(comb(), ["Surname of actor Vera", "Melody", "Nest clue", "Road clue"])
        eligible = [dict(answer="DANCER", clue="Surname of actor Vera", topic="sports")]
        plan = opportunities(board, eligible)
        sessions = observe(board, retry("SINGER"))
        state, _, _, report = update({}, board, sessions, plan)
        refs = contributions(1, board, sessions, report, plan=plan)
        self.assertEqual(len(refs), state["observations"])
        self.assertEqual(state["lengths"]["headline/surname/medium"], [3, 0])
        self.assertEqual(state["contexts"]["own/headline/contested"], [1, 0])
        self.assertEqual([r["turns"] for r in refs if r["context"] == "own/headline/contested"],
                         [[2, 5]])
        self.assertEqual(sum(map(sum, state["contexts"].values())), 12)

    def test_guided_rotation_changes_membership_with_equal_cap(self):
        entries, state = bank(), history()
        boards, stats = construct(entries, 1703, 8000, state)
        with (patch("crossword.creator.grid.DIVERSITY_PERIOD", 25000),
              patch("crossword.creator.generation.DIVERSITY_PERIOD", 25000)):
            old, control = construct(entries, 1703, 8000, state)
        a, b = stats["generation"], control["generation"]
        self.assertEqual(a["arms"]["neutral"], b["arms"]["neutral"])
        self.assertEqual(a["budget"], b["budget"])
        self.assertNotEqual({frozenset(e.answer for e in board.entries) for board in boards.values()},
                            {frozenset(e.answer for e in board.entries) for board in old.values()})
        starts = a["arms"]["guided"]["diverse_starts"]
        self.assertTrue(starts)
        self.assertTrue(all(i % 3 == 0 for i in starts))
        starts.pop()
        with self.assertRaisesRegex(ValueError, "diversity"):
            verify_search(stats, state, boards)

    def test_fictional_input_has_body_and_headline_evidence_for_each_topic(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = scenario(root, DEVELOPMENT[0])
            pool, skipped = load_pool(config.training[0], root)
            self.assertFalse(skipped)
            candidates, _ = extract(pool)
            for reader in LIMITS:
                categories = {evidence(e, reader).group.split("/")[1]
                              for e in candidates if e.article.topic == reader.removesuffix("_fan")}
                self.assertEqual(categories, {"detail", "headline"})
