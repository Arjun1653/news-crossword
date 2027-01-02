"""T03/T19/T20. Keep every answer and clue fixed while changing prior evidence."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from crossword import recovery
from crossword.contracts import LIMITS
from crossword.creator.crossings import opportunities, project, routes
from crossword.creator.generation import Guidance, construct, verify_search
from crossword.creator.grid import generate, positions, reconstruct
from crossword.learning import empty_state
from crossword.observations import observe
from test_grid import fixture
from test_observations import comb, public, retry


def fixed():
    # Exactly eight eligible facts. No choice of wording or answer subset.
    clues = {"SINGER": "Performer on stage", "ROLE": "Part played by an actor",
             "GOAL": "Score that crosses the line", "SONG": "Melody", "NEST": "Bird home",
             "ROAD": "Route", "MELON": "Fruit sliced into wedges", "PEAR": "Fruit with a narrow neck"}
    return [replace(e, answer=word, clue=clue, evidence=word,
                    article=replace(e.article, title="Story about " + word, body=word))
            for e, (word, clue) in zip(fixture(), clues.items())]


def history(own, other):
    return empty_state() | dict(groups={"own/headline/direct": own, "other/headline/direct": other},
                                observations=sum(own)+sum(other))


class PlacementTests(TestCase):
    def test_retry_counts_alone_change_physical_placements(self):
        entries = fixed()
        cases = []
        for retries in ([0, 6], [6, 0]):
            state = history([8, 5], [8, 5])
            state["retries"]["distinguishing"] = retries
            with (patch("crossword.game.play", side_effect=AssertionError("played")),
                  patch("crossword.creator.select.rank", side_effect=AssertionError("ranked")),
                  patch("crossword.creator.grid.positions", wraps=positions) as calls):
                boards, search = construct(entries, 1703, 24000, state)
                self.assertEqual(calls.call_count, search["placements"])
            self.assertEqual((boards, search), construct(entries[::-1], 1703, 24000, state))
            self.assertEqual(search["placements"], 24000)
            g = search["generation"]
            for name, budget in (("guided", 18000), ("neutral", 6000)):
                arm = g["arms"][name]
                self.assertEqual(arm["attempts"], budget)
                self.assertEqual(len(arm["steps"]), budget)
                self.assertGreater(arm["layouts"], 0)
            for board in boards.values():
                self.assertEqual(set(board.entries), set(entries))
                self.assertEqual(reconstruct(board.grid, entries), board)
            cases.append((g, set(boards)))
        (a, ids), (b, others) = cases
        self.assertEqual(a["bank"], b["bank"])
        self.assertEqual(a["letter_values"], b["letter_values"])
        self.assertEqual(a["arms"]["neutral"], b["arms"]["neutral"])
        self.assertEqual((a["coefficient"], b["coefficient"]), (.1, .4))
        left, right = (case["arms"]["guided"] for case in (a, b))
        self.assertEqual(left["opening"], right["opening"])
        self.assertEqual(left["steps"][:3], right["steps"][:3])
        self.assertNotEqual(left["steps"][3], right["steps"][3])
        self.assertNotEqual(left["paths"], right["paths"])
        self.assertNotEqual(ids, others)

    def test_separate_readers_can_enter_the_same_layout_from_different_words(self):
        entries = fixed()
        state = history([6, 0], [0, 6])
        boards, search = construct(entries, 1703, 2400, state)
        arm = search["generation"]["arms"]["guided"]
        first = arm["routes"][0]
        self.assertEqual(len({r["source"] for r in first.values()}), 3)
        # The best crossing source need not be the easiest first word.
        for name, (source, target) in zip(LIMITS, ((.8, .36), (.8, .2), (.96, .2)), strict=True):
            route = first[name]
            self.assertEqual(route["source"] in route["starts"], name != "entertainment_fan")
            self.assertAlmostEqual(route["source_base"], source)
            self.assertAlmostEqual(route["target_base"], target)
            self.assertAlmostEqual(route["gain"], .25 * source * (1-target))
        # Recompute the final bonuses independently from actual slot intersections.
        guide = Guidance(entries, state)
        for board in boards.values():
            edges = opportunities(board, [])["edges"]
            index = {slot.id: entries.index(e) for slot, e in zip(board.slots, board.entries)}
            _, best = guide.placement({p: 4 for p in LIMITS}, {}, [
                (index[e["source"]], index[e["target"]], e["position"]-1) for e in edges])
            for p in LIMITS:
                base = {s: guide.base[i][p] for s, i in index.items()}
                for key, row in project(edges, base, .25).items():
                    self.assertAlmostEqual(best.get(index[key], {}).get(p, 0.), row["q"]-row["base"])

    def test_shared_unknown_distinguishing_and_repeated_incoming(self):
        guide = Guidance(list(comb().entries), empty_state())
        self.assertEqual(guide.values[0][0], 1.)
        self.assertEqual(guide.values[0][-1], 0.)
        self.assertIsNone(guide.values[1][0])
        low = {p: 4 for p in LIMITS}
        shared, zero = guide.placement(low, {}, [(3, 0, 5), (0, 1, 0)])
        self.assertFalse(zero)
        useful, best = guide.placement(low, {}, [(1, 0, 0)])
        self.assertLess(useful, shared)
        self.assertEqual(guide.placement(low, best, [(2, 0, 2)]), (useful, best))
        high = {p: 6.25 for p in LIMITS}
        self.assertGreater(guide.placement(high, {}, [(1, 0, 0)])[0], guide.priority(high))
        self.assertEqual(guide.placement(low, {}, [(1, 0, 0)])[1], best)

    def test_attempt_history_and_coefficient_must_reconcile(self):
        boards, search = construct(fixed(), 1703, 2400, {})
        for field, value in (("coefficient", .5), ("steps", []), ("routes", [])):
            corrupted = deepcopy(search)
            g = corrupted["generation"]
            target = g if field == "coefficient" else g["arms"]["guided"]
            target[field] = value
            with self.assertRaises(ValueError):
                verify_search(corrupted, {}, boards)


class RouteReplayTests(TestCase):
    def test_shared_letter_has_no_route_and_unsolved_source_adds_no_letter(self):
        board = comb()
        edges = opportunities(board, [])["edges"]
        shared = [edge for edge in edges if edge["source"] == "3D"]
        base = {"1A": .2, "1D": .8, "2D": .4, "3D": .7}
        weak = routes(shared, {"sports_fan": project(shared, base, .25)})
        self.assertEqual(weak["sports_fan"]["missing"], "shared_only")
        route = routes(edges, {"sports_fan": project(edges, base, .25)})["sports_fan"]
        moves = public([("1D", ""), ("1A", ""), ("2D", ""), ("3D", "")], 0)
        for play in moves:
            limit = LIMITS[play["persona"]]
            play.update(attempts=play["attempts"][:limit], gave_up=limit <= 4)
        row = recovery.compare_route(observe(board, moves)[0], route)
        self.assertEqual(row["status"], "source_unsolved")
        self.assertNotIn("visible_after", row)

    def test_visible_before_retry_and_already_solved(self):
        board = comb()
        plan = opportunities(board, [])
        base = {"1A": .2, "1D": .8, "2D": .4, "3D": .7}
        plan["routes"] = routes(plan["edges"], {p: project(plan["edges"], base, .25) for p in LIMITS})
        for last, outcome in (("SINGER", "correct"), ("", "blank")):
            report = recovery.measure(board, observe(board, retry(last)), plan)
            for row in report["routes"].values():
                self.assertEqual(row["status"], "retry")
                self.assertEqual((row["visible_after"], row["turn"], row["pattern"]), (4, 5, "S.N..R"))
                self.assertEqual(row["outcome"], outcome)
                self.assertFalse(row["among_top_starts"])
        solved = public([("1A", "SINGER"), ("1D", "SONG"), ("2D", "NEST"), ("3D", "ROAD")], 4)
        for row in recovery.measure(board, observe(board, solved), plan)["routes"].values():
            self.assertEqual(row["status"], "target_already_solved")
            self.assertNotIn("visible_after", row)

    def test_missing_route_and_unattempted_after_quit(self):
        board = generate(fixture(), 5, 10000, 1)[0][0]
        plan = opportunities(board, [])
        base = {s.id: .5 for s in board.slots}
        no_route = routes(plan["edges"], {p: project(plan["edges"], base, .25) for p in LIMITS})
        self.assertTrue(all(r["missing"] == "no_known_rival_at_crossings" for r in no_route.values()))
        first = board.slots[0].id
        edge = next(e for e in plan["edges"] if e["source"] == first)
        plays = []
        for p, limit in LIMITS.items():
            others = [s.id for s in board.slots[1:] if s.id != edge["target"]]
            attempts = [dict(word=first, guess=board.entries[0].answer)]
            attempts.extend(dict(word=word, guess="") for word in others[:limit])
            plays.append(dict(persona=p, attempts=attempts, gave_up=True, words_solved=1))
        for session in observe(board, plays):
            row = recovery.compare_route(session, edge | dict(starts=[first]))
            self.assertEqual((row["visible_after"], row["status"], row["stop"]), (1, "visible_unused", "quit"))
            self.assertEqual(row["quit_limit"], LIMITS[session.persona])
            self.assertFalse(row["target_turns"])
            self.assertNotIn("outcome", row)
