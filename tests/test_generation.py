"""T20. Fixed fiction, public feedback and a bounded search, with no solver calls."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.contracts import LIMITS
from crossword.creator.crossings import opportunities
from crossword.creator.generation import Guidance, allocation, construct, layout_id, verify_search
from crossword.creator.grid import fact_bank, positions, reconstruct
from crossword.creator.select import digest, rank
from crossword.engine import build, prepare
from crossword.learning import contributions, empty_state, update
from crossword.observations import observe
from test_accessibility import with_clues
from test_grid import fixture
from test_observations import comb, public
from test_runner import create_fixture


def label(i):
    return f"Winner of the fictional exhibition {i}" if i % 2 == 0 else f"Surname of Vera (show {i})"


def bank():
    return [replace(e, clue=label(i)) for i, e in enumerate(fixture())]


def feedback(reverse=False, *, single=False):
    # Same number of successes, misses, readers and words. Only the successful
    # category changes. Avoid a new crossing after the last unsuccessful move.
    board = with_clues(comb(), [label(0), label(2), label(1), label(3)])
    moves = ([("2D", "NEST"), ("3D", "ROAD"), ("1D", ""), ("1A", "")] if reverse else
             [("1A", "SINGER"), ("1D", "SONG"), ("2D", ""), ("3D", "")])
    if single:
        # A single hit leaves both calibrated alternatives below the target.
        moves[1] = (moves[1][0], "")
    sessions = observe(board, public(moves, 1 if single else 2, quit_sports=single))
    state, _, _, report = update({}, board, sessions, opportunities(board, []))
    return state, contributions(1, board, sessions, report)


def history(reverse=False):
    return feedback(reverse)[0]


class Generation(TestCase):
    def test_reversal_changes_expanded_facts_before_ranking(self):
        positive, reversed_state = history(), history(True)
        self.assertEqual(positive["groups"], reversed_state["groups"])
        original = deepcopy(positive)
        with (patch("crossword.game.play", side_effect=AssertionError("played")),
              patch("crossword.creator.select.rank", side_effect=AssertionError("ranked")),
              patch("crossword.creator.decision.rank", side_effect=AssertionError("ranked"))):
            a, sa = construct(bank(), 47, 120, positive)
            b, sb = construct(bank(), 47, 120, reversed_state)
            self.assertEqual((a, sa), construct(bank()[::-1], 47, 120, positive))
        self.assertEqual(positive, original)
        self.assertNotEqual(set(a), set(b))
        ga, gb = sa["generation"], sb["generation"]
        self.assertEqual(ga["arms"]["neutral"], gb["arms"]["neutral"])
        self.assertEqual(ga["arms"]["neutral"]["attempts"], 30)
        def touched(g, expected):
            arm = g["arms"]["guided"]
            self.assertEqual(arm["attempts"], 90)
            first = arm["starts"][0]
            self.assertEqual(g["bank"][first]["family"], expected)
            self.assertEqual(first, arm["opening"][0])
            self.assertEqual(first, arm["paths"][0][0])
            return {i for i, n in enumerate(arm["attempts_by_fact"]) if n}
        self.assertNotEqual(touched(ga, "entity"), touched(gb, "surname"))

    def test_reader_forecast_respects_mandatory_topics_and_exclusions(self):
        state = empty_state() | dict(groups={"own/headline/direct": [8, 0],
                                            "other/headline/direct": [0, 8]}, observations=16)
        entries = bank()
        guide = Guidance(entries, state)
        # Six sports entries. Reserve the two free slots for the other interests.
        sports = [i for i, e in enumerate(entries) if e.article.topic == "sports"][:6]
        excluded = set(sports) | {1, 2}
        missing = {"current_affairs", "entertainment"}
        key = guide(sports, excluded, missing)
        allowed = [e for i, e in enumerate(entries) if i not in excluded and e.article.topic in missing]
        expected = []
        for name in LIMITS:
            topic = name.removesuffix("_fan")
            def expected_base(e):
                hits = 8 if e.article.topic == topic else 0
                prior = .65 if e.clue.startswith("Winner") else .90
                return (hits + 4 * prior) / 12
            placed = sum(expected_base(entries[i]) for i in sports)
            score = placed + 2 * sum(map(expected_base, allowed)) / len(allowed)
            expected.append(max(5-score, 0, score-6))
        self.assertAlmostEqual(key[0], max(expected))
        self.assertAlmostEqual(key[1], sum(expected))
        self.assertGreater(guide(sports, set(range(len(entries))), missing), key)

    def test_overly_easy_projection_prefers_a_detail(self):
        items = bank()
        items[1] = replace(items[1], article=replace(items[1].article, title="Other news"))
        entries = [items[0], items[1], *items[2:]]
        for pair, prefer_detail in (([16, 0], True), ([4, 4], False)):
            state = empty_state() | dict(groups={f"{k}/headline/direct": pair
                                                for k in ("own", "other")}, observations=2*sum(pair))
            guide = Guidance(entries, state)
            ordinary = guide([0], {0}, set())
            detail = guide([1], {1}, set())
            self.assertEqual(detail < ordinary, prefer_detail)
            if prefer_detail:
                self.assertAlmostEqual(guide.opening[1]["projected"]["sports_fan"],
                                       .2 + 7 * (13 * .93 + 11 * .98) / 24)

    def test_full_bounds_neutral_identity_and_unused_capacity(self):
        traces = []
        for counts in ({}, history(), history(True)):
            boards, stats = construct(bank(), 1703, 24000, counts)
            g = stats["generation"]
            arms = g["arms"]
            self.assertEqual([arms[k]["budget"] for k in ("guided", "neutral")], [18000, 6000])
            self.assertEqual(stats["placements"] + g["unused"], 24000)
            self.assertGreater(g["unused"], 0)
            self.assertLessEqual(g["rendering"]["attempts"], 216)
            self.assertEqual(sum(g["rendering"]["rejected"].values()) + len(boards),
                             g["rendering"]["attempts"])
            self.assertEqual(g["rendering"]["attempts"] + g["rendering"]["unused"],
                             3*stats["layouts"])
            for key, board in boards.items():
                self.assertEqual(reconstruct(board.grid, board.entries), board)
                self.assertEqual(len({e.article.url for e in board.entries}), 8)
                self.assertEqual(layout_id(board), g["candidate_layouts"][key])
            for arm in arms.values():
                self.assertEqual(arm["layouts"], arm["layout_limit"])
                self.assertEqual(sum(arm["attempts_by_fact"]), arm["attempts"])
                self.assertEqual(arm["attempts"] + arm["unused"], arm["budget"])
            traces.append(arms)
        self.assertEqual(traces[0]["neutral"], traces[1]["neutral"])
        self.assertEqual(traces[0]["neutral"], traces[2]["neutral"])
        self.assertNotEqual(traces[1]["guided"]["placement_digest"],
                            traces[2]["guided"]["placement_digest"])

    def test_duplicate_words_and_layouts_do_not_buy_extra_attempts(self):
        # No shared surname cues here. Even cold evidence can now distinguish
        # placements if the words admit rivals.
        entries = fixture()
        self.assertFalse(Guidance(entries, empty_state()).informative)
        extra = replace(entries[0], style="indirect", clue="Runner-up in the show")
        self.assertEqual(fact_bank([extra, *entries]), fact_bank(entries))
        # Give both independent searches the same seeds and cold preferences
        # so identical completed layouts reach the union.
        settings = allocation(1703, 24000)
        settings["neutral"]["seed"] = 1703
        with (patch("crossword.creator.generation.allocation", return_value=settings),
              patch("crossword.creator.grid.DIVERSITY_PERIOD", 25000),
              patch("crossword.creator.generation.DIVERSITY_PERIOD", 25000)):
            boards, stats = construct(entries, 1703, 24000, {})
        self.assertEqual(stats["generation"]["layout_duplicates"], 18)
        self.assertEqual(stats["layouts"], 54)
        self.assertEqual(len(boards), stats["generation"]["rendering"]["kept"])

    def test_bounds_and_corrupt_accounting(self):
        self.assertEqual(allocation(9, 7)["neutral"]["budget"], 1)
        for invalid in (True, 0, -10, 2.5):
            with self.assertRaisesRegex(ValueError, "budget"):
                allocation(9, invalid)
        with self.assertRaisesRegex(ValueError, "0/100 placements"):
            construct(bank()[:7], 9, 100, {})
        with self.assertRaisesRegex(ValueError, "1/1 placements"):
            construct(bank(), 9, 1, {})
        with patch("crossword.creator.grid.positions", wraps=positions) as calls:
            boards, stats = construct(bank(), 1703, 2400, history())
        self.assertEqual(calls.call_count, stats["placements"])
        verify_search(json.loads(json.dumps(stats)), history(), boards)
        with self.assertRaisesRegex(ValueError, "generation state"):
            verify_search(stats, history(True), boards)
        for field in ("budget", "attempts", "unused", "layouts", "blocked"):
            altered = deepcopy(stats)
            altered["generation"]["arms"]["neutral"][field] += 1
            with self.assertRaisesRegex(ValueError, "budget mismatch"):
                verify_search(altered, history(), boards)
        with self.assertRaisesRegex(ValueError, "pool"):
            verify_search(stats, history(), ["unrecorded"])

    def test_engine_keeps_selector_and_generation_inputs_separate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = create_fixture(root)
            state = history()
            with patch("crossword.game.play", side_effect=AssertionError("played")):
                _, cs, boards, evidence = prepare(cfg, cfg.development, root, generation_state=state)
                for selector in ({}, history(True)):
                    winner, _, search = build(cfg, cfg.development, root, selector, generation_state=state)
                    self.assertEqual(search["generation"], evidence["generation"])
                    self.assertEqual(winner, boards[rank(boards, cs, selector)[0]["id"]])

    def test_round_two_uses_verified_round_one_state_and_resume_checks_it(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = create_fixture(root)
            out = root / "runs" / "generation"
            original = runner.prepare
            def two(config, date, data, **kwargs):
                if date == cfg.training[2]:
                    raise InterruptedError
                return original(config, date, data, **kwargs)
            with (patch.object(runner, "prepare", two),
                  patch.object(runner, "_observed_trial", wraps=runner._observed_trial) as trial,
                  self.assertRaises(InterruptedError)):
                runner.train(cfg, root, out, out / "submission")
            self.assertEqual(trial.call_count, 2)
            first = runner.read(out / "rounds/1.json")["content"]
            second = runner.read(out / "rounds/2.json")
            content = second["content"]
            g = content["search"]["generation"]
            self.assertEqual(g["state"], digest(first["after"]))
            self.assertEqual(content["before"], first["after"])
            self.assertEqual(g, prepare(cfg, cfg.training[1], root,
                                        generation_state=first["after"])[3]["generation"])
            forged = deepcopy(second)
            forged["content"]["styles"][0] = "indirect"
            forged["digest"] = digest(forged["content"])
            with self.assertRaisesRegex(ValueError, "selected wording"):
                runner.checkpoint(forged, 2, cfg.training[1], first["after"], cfg,
                                  history=first["contributions"],
                                  previous=first["log"]["explanation"]["expectation"])
            forged = deepcopy(second)
            altered = forged["content"]["search"]["generation"]
            altered["arms"]["guided"]["routes"][0]["sports_fan"]["base"] = -1
            forged["content"]["log"]["generation_digest"] = digest(altered)
            forged["digest"] = digest(forged["content"])
            with self.assertRaisesRegex(ValueError, "placement route"):
                runner.checkpoint(forged, 2, cfg.training[1], first["after"], cfg,
                                  history=first["contributions"],
                                  previous=first["log"]["explanation"]["expectation"])
            g["arms"]["guided"]["unused"] += 1
            content["log"]["generation_digest"] = digest(g)
            second["digest"] = digest(content)
            with self.assertRaisesRegex(ValueError, "budget mismatch"):
                runner.checkpoint(second, 2, cfg.training[1], first["after"], cfg,
                                  history=first["contributions"],
                                  previous=first["log"]["explanation"]["expectation"])
