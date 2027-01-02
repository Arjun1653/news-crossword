"""T22. Explain fixed public attempts and check each prediction on the next fictional day."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.contracts import LIMITS
from crossword.creator.crossings import opportunities
from crossword.creator.decision import compare_selectors
from crossword.creator.features import warning_pattern
from crossword.creator.select import digest, layout_id, variants
from crossword.explanation import diagnosis, observations, selection_check, wording_check
from crossword.learning import update
from crossword.observations import observe
from test_generation import feedback
from test_observations import comb, public, retry
from test_runner import create_fixture
from test_selection import layouts
from test_wording import controlled, feedback as wording_state


class Diagnosis(TestCase):
    def test_retry_ambiguity_and_unobserved_slots_are_distinct(self):
        board = comb()
        sessions = observe(board, retry(""))
        _, _, _, report = update({}, board, sessions, opportunities(board, []))
        facts = {s.persona: observations(s, 4.0) for s in sessions}
        notes = diagnosis(facts, report["warnings"])
        for name in LIMITS:
            self.assertEqual(facts[name]["wrong_turns"], [2])
            self.assertEqual(facts[name]["blank_turns"], [5])
            self.assertEqual(facts[name]["unresolved"], {"1A": [2, 5]})
            self.assertEqual(notes[name]["plausible_ambiguity"], ["1A"])
            self.assertEqual(notes[name]["possible_knowledge_or_clue_gaps"], [])
        recovered = observe(board, retry())[0]
        self.assertEqual(observations(recovered, 3.0)["unresolved"], {})
        plays = public([("1A", ""), ("1D", ""), ("2D", ""), ("3D", "")], 0, True)
        plays[0]["attempts"].pop()
        plays[1]["gave_up"] = True
        row = observations(observe(board, plays)[0], 3.5)
        self.assertEqual(row["stop"], "quit")
        self.assertEqual(row["miss_runs"], [[1, 2, 3]])
        self.assertEqual(row["unobserved"], ["3D"])
        result = diagnosis({"sports_fan": row}, [])["sports_fan"]
        self.assertEqual(result["possible_knowledge_or_clue_gaps"], ["1A", "1D", "2D"])
        self.assertEqual(result["plausible_ambiguity"], [])

    def test_real_reversal_and_unavailable_hypotheses(self):
        _, _, boards, candidates = layouts()
        counts, refs = feedback(False, single=True)
        comparison = compare_selectors(boards, candidates, counts, history=refs)
        for reader, direction, expected in (("sports_fan", "higher", "appeared"),
                                            ("sports_fan", "lower", "unavailable"),
                                            ("entertainment_fan", "higher", "appeared"),
                                            ("sports_fan", "in_band", "unavailable")):
            result = selection_check(dict(reader=reader, direction=direction), comparison)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["choice"], "changed")
            self.assertEqual(result["matching_options"], int(expected == "appeared"))

    def test_improvement_for_one_reader_can_lose_the_joint_decision(self):
        # Another reader would be left far below target on the alternative.
        original = dict(predicted=dict(sports_fan=4., entertainment_fan=5.))
        other = dict(predicted=dict(sports_fan=5., entertainment_fan=2.))
        comparison = dict(ranking=[original, other], selection=dict(
            candidates=2, original_choice_rescored=original, current=dict(winner=original),
            status="unchanged"))
        result = selection_check(dict(reader="sports_fan", direction="higher"), comparison)
        self.assertEqual((result["status"], result["matching_options"]), ("missed", 1))

    def test_caution_requires_a_matching_guided_edit(self):
        board, candidates, pairs = controlled()
        state = wording_state()
        pattern = warning_pattern(board.entries[0])
        state["warnings"][pattern] = 1

        def check(counts):
            rendering = {}
            variants([board], candidates, rendering, state=counts, pairs=pairs)
            return wording_check([pattern], rendering, candidates)[pattern]

        self.assertEqual(check(state), dict(status="appeared", guided_edits=8, retained=8))
        self.assertEqual(check(wording_state())["status"], "missed")
        rendering = {}
        variants([board], candidates, rendering, state=state, pairs=pairs,
                 neutral={layout_id(board)})
        self.assertEqual(wording_check([pattern], rendering, candidates)[pattern]["status"], "unavailable")


class ExplanationReplay(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.cfg = create_fixture(root)
        cls.out = root / "runs" / "fiction"
        runner.train(cls.cfg, root, cls.out, cls.out / "submission")
        cls.rounds = [runner.read(cls.out / "rounds" / f"{i}.json")["content"] for i in range(1, 6)]

    def test_every_reference_resolves_and_pooled_counts_reconcile(self):
        for c in self.rounds:
            log = c["log"]
            x = log["explanation"]
            lesson = x["update"]
            plays = {p["persona"]: p for p in c["puzzle"]["plays"]}
            key = lesson["reader"] + "/" + lesson["word"]
            for stage in ("before", "after"):
                self.assertEqual(lesson[stage], c["accessibility"][stage][key])
            refs = lesson["contributing_attempts"]
            self.assertEqual(len(refs), len({(r["reader"], r["word"]) for r in refs}))
            for ref in refs:
                events = plays[ref["reader"]]["attempts"]
                turns = [n for n, move in enumerate(events, 1) if move["word"] == ref["word"]]
                self.assertEqual(turns, ref["turns"])
                word = next(w for w in c["puzzle"]["words"] if w["id"] == ref["word"])
                self.assertEqual(events[turns[-1]-1]["guess"] == word["answer"], ref["success"])
            for field in ("group", "answer_type", "cue", "length", "context"):
                increments = [sum(field in r["views"] and r["success"] == hit for r in refs)
                              for hit in (True, False)]
                old = lesson["before"][field]["counts"]
                self.assertEqual([a+b for a, b in zip(old, increments)], lesson["after"][field]["counts"])
            for reader, play in plays.items():
                row = x["observed"][reader]
                self.assertEqual(row["solved"], play["words_solved"])
                self.assertEqual(row["stop"] == "quit", play["gave_up"])
                self.assertEqual(len(row["unobserved"]), log["readers"][reader]["unattempted"])

        # All five views of the first lesson are hand-checkable.
        example = self.rounds[0]["log"]["explanation"]["update"]
        self.assertTrue(example["success"])
        row = example["after"]
        self.assertEqual(row["group"]["counts"], [12, 4])
        self.assertEqual(row["length"]["counts"], [18, 0])
        self.assertEqual(row["context"]["counts"], [12, 4])
        parent = Fraction(14, 20)
        raw = float((parent + (18+4*parent)/28 + (12+4*parent)/20)/3)
        pooled = raw + .15 * 4/20 * (1+4/28+4/20)/3
        self.assertAlmostEqual(row["raw"], raw)
        self.assertAlmostEqual(row["pooled"], pooled)
        self.assertAlmostEqual(row["base"], ((18+12*pooled)/30 + (12+12*pooled)/28)/2)

    def test_chain_unavailable_miss_and_worse_play_despite_forecast(self):
        explanations = [c["log"]["explanation"] for c in self.rounds]
        self.assertIsNone(explanations[0]["follow_through"])
        for i, x in enumerate(explanations[1:], 1):
            follow = x["follow_through"]
            previous = explanations[i-1]["expectation"]
            lock = runner.read(self.out / "selections" / f"{i+1}.json")
            self.assertEqual(follow["round"], i)
            self.assertEqual(follow["expectation_digest"], digest(previous))
            self.assertEqual(lock["previous"], digest(previous))
            self.assertEqual(follow["group_play"]["previous"], previous["group_play"])
            self.assertEqual(follow["play"]["current"], x["observed"][previous["reader"]]["solved"])
        second = explanations[1]["follow_through"]
        self.assertEqual(second["selection"]["status"], "unavailable")
        self.assertEqual(second["selection"]["choice"], "changed")
        self.assertEqual(second["selection"]["matching_options"], 0)
        self.assertEqual(second["search"]["guided_attempts"], 3279)
        self.assertEqual(second["play"]["movement"], "farther")
        fourth = explanations[3]["follow_through"]
        self.assertEqual(fourth["selection"]["status"], "appeared")
        self.assertEqual(fourth["play"]["movement"], "same_distance")
        self.assertEqual(fourth["wording"]["direct/entity/event"]["status"], "unavailable")
        self.assertEqual(explanations[-1]["expectation"]["status"], "untested_final")
        self.assertEqual(explanations[-1]["follow_through"]["round"], 4)
        self.assertNotEqual(self.rounds[-1]["before"], self.rounds[-1]["after"])

    def test_export_has_only_verified_fields_and_no_private_input(self):
        original = (self.out / "improvement.jsonl").read_bytes()
        self.assertEqual(original, (self.out / "submission/improvement.jsonl").read_bytes())
        self.assertEqual([json.loads(x) for x in original.splitlines()], [c["log"] for c in self.rounds])
        for forbidden in (b'"confidence"', b'"traces"', b'"guess"', b'"pencil"', b'https://', b'"answer"'):
            self.assertNotIn(forbidden, original)
        first, second = self.rounds[:2]

        def check(c):
            return runner.checkpoint(dict(content=c, digest=digest(c)), 2, self.cfg.training[1],
                                     first["after"], self.cfg, history=first["contributions"],
                                     previous=first["log"]["explanation"]["expectation"])

        with (patch.object(runner, "sessions", side_effect=AssertionError("played")),
              patch.object(runner, "prepare", side_effect=AssertionError("regenerated"))):
            self.assertEqual(check(second | {"traces": None}), (second["after"], second["log"]))
            for path, value in ((("summary",), "invented"), (("expectation", "direction"), "lower"),
                                (("observed", "sports_fan", "solved"), 8),
                                (("diagnosis", "sports_fan", "difficulty"), "invented"),
                                (("update", "contributing_attempts"), []),
                                (("follow_through", "selection", "status"), "appeared"),
                                (("follow_through", "search", "guided_attempts"), -1),
                                (("follow_through", "play", "movement"), "closer")):
                forged = deepcopy(second)
                target = forged["log"]["explanation"]
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "explanation"):
                    check(forged)
            with self.assertRaisesRegex(ValueError, "log"):
                check(second | {"log": second["log"] | {"private": "injected"}})
