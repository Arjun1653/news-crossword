"""Fictional, hand-checkable sequences and differential tests against the frozen referee."""
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict, replace
from random import Random
from unittest import TestCase
from unittest.mock import patch

from crossword.contracts import Article, Candidate, LIMITS, Puzzle, Slot
from crossword.creator.grid import generate
from crossword.game import play, play_all, sessions
from crossword.creator.crossings import opportunities
from crossword.learning import empty_state, estimate, update
from crossword.observations import Crossing, observe
from test_grid import fixture
from test_player import miniature


def comb():
    # Four slots suffice to isolate a three-letter crossing sequence.
    slots = (Slot("1A", "across", 1, 1, 6, "Performer on a stage tour"),
             Slot("1D", "down", 1, 1, 4, "Familiar melody"),
             Slot("2D", "down", 1, 3, 4, "Home for a bird"),
             Slot("3D", "down", 1, 6, 4, "Route"))
    entries = tuple(Candidate(word, s.clue, "direct",
                              Article(f"Report about {word}", "", "", "sports", ""), "")
                    for word, s in zip(("SINGER", "SONG", "NEST", "ROAD"), slots))
    return Puzzle(("SINGER", "O#E##O", "N#S##A", "G#T##D"), entries, slots)


def public(moves, solved, quit_sports=False):
    return [dict(persona=p, words_solved=solved, gave_up=quit_sports and p == "sports_fan",
                 attempts=[dict(word=word, guess=guess) for word, guess in moves])
            for p in LIMITS]


def retry(last="SINGER"):
    return public([("3D", "ROAD"), ("1A", "DANCER"), ("2D", "NEST"),
                   ("1D", "SONG"), ("1A", last)], 3 + int(last == "SINGER"))


class Observations(TestCase):
    def test_new_letters_exclude_old_crossings_and_future_answers(self):
        report = observe(comb(), retry())[0]
        first, wrong, third, fourth, last = report.attempts
        self.assertEqual(report.stop, "solved")
        self.assertEqual([x.pattern for x in report.attempts],
                         ["....", ".....R", "....", "....", "S.N..R"])
        self.assertEqual([x.streak for x in report.attempts], [0, 1, 0, 0, 0])
        self.assertEqual([x.solved for x in report.attempts], [1, 1, 2, 3, 4])
        self.assertEqual(wrong.outcome, "wrong")
        self.assertIsNone(wrong.previous_turn)
        self.assertEqual(wrong.new_letters, (Crossing(1, "3D", "1A", 6, "R"),))
        self.assertEqual(last.previous_turn, 2)
        self.assertEqual(last.new_letters, (Crossing(3, "2D", "1A", 3, "N"),
                                            Crossing(4, "1D", "1A", 1, "S")))
        self.assertEqual(report.crossings, wrong.new_letters + last.new_letters)
        self.assertFalse(first.new_letters or third.new_letters or fourth.new_letters)
        self.assertEqual(report.words[0].turns, (2, 5))
        self.assertTrue(report.words[0].solved)

    def test_unresolved_retry_is_one_failure_and_two_misses(self):
        for last, outcome in (("", "blank"), ("SANDER", "wrong")):
            with self.subTest(outcome=outcome):
                reports = observe(comb(), retry(last))
                report = reports[0]
                self.assertEqual(report.stop, "exhausted")
                self.assertEqual(report.attempts[-1].outcome, outcome)
                self.assertIs(report.words[0].solved, False)
                self.assertEqual(report.summary(), dict(solved=3, misses=2, quit=False, unattempted=0))
                state, _, _, _ = update({}, comb(), reports, opportunities(comb(), []))
                self.assertEqual(state["groups"]["own/headline/direct"], [3, 1])
                self.assertEqual(state["groups"]["other/headline/direct"], [6, 2])
                self.assertEqual(estimate(state["groups"], "own/headline/direct"), .625)

    def test_reversed_evidence_and_quit_at_exact_limit(self):
        plays = public([("1A", "SINGER"), ("1D", ""), ("2D", ""), ("3D", "")], 1, True)
        before = empty_state() | dict(groups={"other/headline/direct": [1, 2]}, observations=3)
        original = deepcopy(before)
        reports = observe(comb(), plays[::-1])
        self.assertEqual([r.stop for r in reports], ["quit", "exhausted", "exhausted"])
        state, _, _, _ = update(before, comb(), reports, opportunities(comb(), []))
        self.assertEqual(before, original)
        self.assertEqual(state["groups"]["own/headline/direct"], [1, 3])
        self.assertEqual(estimate(state["groups"], "own/headline/direct"), .375)
        self.assertEqual(reports, observe(comb(), plays))

    def test_quit_keeps_partly_revealed_and_unseen_words_unknown(self):
        board = generate(fixture(), 5, 10000, 1)[0][0]
        first = board.slots[0]
        target = next(s for s in board.slots[1:] if set(first.cells()) & set(s.cells()))
        plays = []
        for name, limit in LIMITS.items():
            others = [s for s in board.slots[1:] if s != target]
            attempts = [dict(word=first.id, guess=board.entries[0].answer)]
            attempts.extend(dict(word=s.id, guess="") for s in others[:limit])
            plays.append(dict(persona=name, attempts=attempts, gave_up=True, words_solved=1))
        reports = observe(board, plays)
        state, _, changes, _ = update({}, board, reports, opportunities(board, []))
        self.assertEqual(sum(map(sum, state["groups"].values())), 3 + sum(LIMITS.values()))
        self.assertEqual(state["observations"], 3 + sum(LIMITS.values()))
        for report in reports:
            self.assertEqual(report.stop, "quit")
            self.assertTrue(any(c.word == target.id for c in report.crossings))
            unknown = [w for w in report.words if w.solved is None]
            self.assertEqual(len(unknown), 7 - LIMITS[report.persona])
            self.assertIn(target.id, [w.word for w in unknown])
            for word in unknown:
                self.assertFalse(word.turns)
                key = f"{report.persona}/{word.word}"
                self.assertFalse(any(key in c["successes"] + c["failures"] for c in changes))

    def test_real_solver_retry_replays_offline_without_private_fields(self):
        board = miniature()
        clue = "Familiar childhood melody"
        board = replace(board, slots=(board.slots[0], replace(board.slots[1], clue=clue)),
                        entries=(board.entries[0], replace(board.entries[1], clue=clue)))
        plan = opportunities(board, [])
        plays, traces = play_all(board, sessions([]))
        original = deepcopy(plays)
        with (patch("builtins.open", side_effect=AssertionError("unexpected file access")),
              patch("crossword.game.play", side_effect=AssertionError("solver invoked"))):
            reports = observe(board, plays)
            expected = update({}, board, reports, plan)
            traces.clear()
            self.assertEqual(update({}, board, observe(board, plays), plan), expected)
        state, _, _, measurements = expected
        self.assertEqual(state["observations"], 6)
        self.assertEqual(state["retries"]["distinguishing"], [3, 0])
        self.assertEqual(measurements["after"]["coefficient"], 5/14)
        self.assertTrue(measurements["warnings"][0]["plausible"])
        self.assertEqual(plays, original)
        for report in reports:
            self.assertEqual([a.guess for a in report.attempts], ["DANCER", "SONG", "SINGER"])
            self.assertEqual(report.attempts[-1].new_letters, (Crossing(2, "1D", "1A", 1, "S"),))
            self.assertEqual(report.summary(), dict(solved=2, misses=1, quit=False, unattempted=0))
        plays[0]["attempts"][0]["guess"] = "FORGED"
        self.assertEqual(reports[0].attempts[0].guess, "DANCER")
        with self.assertRaises(FrozenInstanceError):
            reports[0].attempts[0].guess = "FORGED"
        self.assertFalse(set(asdict(reports[0].attempts[0])) &
                         {"confidence", "pencil", "reason", "memory", "candidates", "deferred"})

    def test_reject_fabricated_or_premature_histories(self):
        good = retry()
        changes = [dict(persona="entertainment_fan"), dict(persona="other_fan"),
                   dict(words_solved=4.0), dict(words_solved=3), dict(gave_up=0),
                   dict(gave_up=True), dict(attempts=None), dict(memory=[])]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                observe(comb(), [good[0] | change, *good[1:]])
        for bad in (None, good[:2], good + good[:1], [None, *good[1:]]):
            with self.assertRaises(ValueError):
                observe(comb(), bad)
        for change in (dict(guess="DANCES"), dict(guess="dancer"), dict(guess=42),
                       dict(word="9D"), dict(word="3D", guess="ROAD"), dict(confidence=.99)):
            plays = retry()
            plays[0]["attempts"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                observe(comb(), plays)
        for moves, solved, reason in (
            ([("1A", ""), ("1A", "SINGER")], 1, "ineligible retry"),
            ([("1A", "DANCER"), ("3D", "ROAD"), ("1A", "DANCER")], 1, "ineligible retry"),
            ([("1A", ""), ("3D", "ROAD"), ("1A", ""), ("1D", "SONG"),
              ("1A", "SINGER")], 3, "ineligible retry"),
            ([("1A", ""), ("1D", "SONG"), ("2D", "NEST"), ("3D", "ROAD")], 3, "stopped early"),
            ([("1A", ""), ("1D", ""), ("2D", ""), ("3D", "ROAD")], 1, "ineligible play"),
        ):
            with self.subTest(moves=moves), self.assertRaisesRegex(ValueError, reason):
                observe(comb(), public(moves, solved))

    def test_learner_rejects_raw_or_duplicate_records(self):
        reports = observe(comb(), retry())
        duplicate = replace(reports[0], words=reports[0].words[:1] * 4)
        for bad in (retry(), reports[:-1], reports + reports[:1],
                    (reports[1], *reports[1:]), (duplicate, *reports[1:])):
            with self.assertRaisesRegex(ValueError, "verified session"):
                update({}, comb(), bad, opportunities(comb(), []))

    def test_differential_replay_against_referee(self):
        # Scripted legal submissions stress the referee contract, never the player policy.
        rng = Random(1703)
        boards, _ = generate(fixture(), 5, 10000, 4)
        for board in boards:
            key = {s.id: e.answer for s, e in zip(board.slots, board.entries)}
            def decide(view, memory, feedback):
                options = []
                for slot in view.slots:
                    pattern = "".join(view.grid[y][x] for y, x in slot.cells())
                    past = feedback.get(slot.id, ())
                    if past and (len(past) == 2 or past[-1]["correct"] or past[-1]["pattern"] == pattern):
                        continue
                    choices = ["", key[slot.id]]
                    wrong = pattern.replace(".", "Z")
                    if wrong != key[slot.id] and not any(a["guess"] == wrong for a in past):
                        choices.append(wrong)
                    options.append(dict(word=slot.id, guess=rng.choice(choices)))
                return rng.choice(options) if options else None

            for _ in range(10):
                results = [play(board, (), name, decide) for name in LIMITS]
                reports = observe(board, [p for p, _ in results])
                for report, (p, trace) in zip(reports, results, strict=True):
                    self.assertEqual(report.summary()["quit"], p["gave_up"])
                    self.assertEqual(report.summary()["solved"], p["words_solved"])
                    for event, ref in zip(report.attempts, trace, strict=True):
                        self.assertEqual((event.pattern, event.outcome == "correct",
                                          event.solved, event.streak),
                                         (ref["pattern"], ref["correct"], ref["solved"], ref["streak"]))
