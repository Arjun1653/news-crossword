"""T19. Use public moves, fictional creator evidence and the real checkpoint path."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import recovery, runner
from crossword.contracts import LIMITS
from crossword.creator.crossings import facts, opportunities, project, rivals
from crossword.creator.grid import generate
from crossword.creator.select import digest, rank
from crossword.learning import checked_state, empty_state, update
from crossword.observations import observe
from test_grid import fixture
from test_observations import comb, public, retry
from test_runner import create_fixture


def learn(plays, board=None, candidates=(), before=None):
    board = board or comb()
    plan = opportunities(board, facts(candidates))
    sessions = observe(board, plays)
    after, _, _, report = update(before or {}, board, sessions, plan)
    checked_state(after)
    return after, report


class Recovery(TestCase):
    def test_role_needs_compatible_wording_and_context_is_weaker(self):
        first = comb().entries[0]
        self.assertFalse(rivals(replace(first, clue="Performer singing the final verse"), []))
        generic = replace(first, answer="GOAL", clue="Score that crosses the line")
        self.assertEqual(rivals(generic, []), {"SHOT": "dictionary"})
        specific = replace(generic, clue="Decisive score for the home club")
        self.assertEqual(rivals(specific, []), {"SHOT": "related_sense"})
        disclosed = replace(generic, clue="Score following the shot")
        self.assertEqual(rivals(disclosed, []), {})

    def test_two_directions_and_original_rivals(self):
        plan = opportunities(comb(), [])
        self.assertEqual(plan["rivals"]["1A"], {"DANCER": "dictionary"})
        edges = {(e["source"], e["target"]): e for e in plan["edges"]}
        self.assertEqual(len(edges), 6)
        self.assertEqual(edges["1D", "1A"]["eliminated"], ["DANCER"])
        self.assertEqual(edges["1D", "1A"]["value"], 1.)
        self.assertEqual(edges["3D", "1A"]["value"], 0.)
        self.assertIsNone(edges["1A", "3D"]["value"])

    def test_fraction_distinct_answers_and_context_only(self):
        first = comb().entries[0]
        entry = replace(first, clue="First name of Lane (Oak Cup)")
        other = replace(entry, answer="SANDER", clue="First name of Rose (Oak Cup)")
        third = replace(entry, answer="BANNER", clue="First name of Pond (Oak Cup)")
        pool = [other, third, third, replace(other, answer="MOSS"),
                replace(other, answer="WINTER", clue="Surname of Rose (Oak Cup)"),
                replace(other, answer="CANARY", article=replace(other.article, topic="other")),
                replace(other, answer="FLOWER", clue="First name of Jim (River Games)")]
        board = replace(comb(), entries=(entry,) + comb().entries[1:])
        self.assertEqual(rivals(entry, facts(pool)),
                         {"SANDER": "shared_context", "BANNER": "shared_context"})
        self.assertEqual(opportunities(board, facts(pool)),
                         opportunities(board, facts(reversed(pool))))
        edge = next(e for e in opportunities(board, facts(pool))["edges"]
                    if e["target"] == "1A" and e["source"] == "1D")
        self.assertEqual(edge["value"], .5)
        self.assertEqual(edge["eliminated"], ["BANNER"])
        _, report = learn(retry("SANDER"), board, pool)
        warning = next(w for w in report["warnings"] if w["guess"] == "SANDER")
        self.assertFalse(warning["plausible"])
        self.assertEqual(warning["evidence"], "shared_context")

    def test_reversal_changes_only_distinguishing_coefficient(self):
        for last, counts, a in (("SINGER", [3, 0], 5/14), ("", [0, 3], 1/7)):
            after, report = learn(retry(last))
            self.assertEqual(after["observations"], 12)
            self.assertEqual(after["retries"]["distinguishing"], counts)
            self.assertEqual(report["before"]["coefficient"], .25)
            self.assertEqual(report["after"]["coefficient"], a)
            self.assertEqual(len(report["retries"]), 3)
            for row in report["retries"]:
                self.assertEqual(row["source_turns"], [3, 4])
                self.assertEqual(row["eliminated"], ["DANCER"])
                self.assertEqual((row["missed"], row["retried"]), (2, 5))
            self.assertEqual(report["after"]["groups"]["distinguishing"]["rate"], counts[0]/3)
            self.assertIsNone(report["after"]["groups"]["shared"]["rate"])
            # Remove only retry evidence. Group, type and cue estimates stay fixed.
            no_retries = after | {"retries": empty_state()["retries"]}
            def prediction(state):
                return rank({"x": comb()}, [], state)[0]["predicted"]["sports_fan"]
            self.assertEqual(prediction(after) > prediction(no_retries), bool(last))
            self.assertNotEqual(prediction(after), prediction(no_retries))

    def test_old_distinguishing_letter_new_shared_letter_and_no_rival(self):
        for last in ("SINGER", ""):
            plays = public([("1D", "SONG"), ("1A", ""), ("3D", "ROAD"),
                            ("1A", last), ("2D", "NEST")], 3 + bool(last))
            after, report = learn(plays)
            self.assertEqual(report["after"]["coefficient"], .25)
            self.assertEqual(report["after"]["groups"]["shared"]["rate"], float(bool(last)))
            self.assertEqual(report["retries"][0]["source_turns"], [3])
            self.assertEqual(report["retries"][0]["eliminated"], [])
            self.assertFalse(report["warnings"])
            plays = public([("3D", ""), ("1A", "SINGER"), ("3D", "ROAD"),
                            ("2D", "NEST"), ("1D", "SONG")], 4)
            combined, second = learn(plays, before=after)
            self.assertEqual(second["before"], report["after"])
            self.assertEqual(combined["retries"]["unknown"], [3, 0])
            self.assertEqual(second["after"]["coefficient"], .25)
            self.assertIsNone(second["after"]["groups"]["distinguishing"]["rate"])

    def test_quit_after_new_letter_without_retry(self):
        board = generate(fixture(), 5, 10000, 1)[0][0]
        target = board.slots[0]
        source = next(s for s in board.slots[1:] if set(s.cells()) & set(target.cells()))
        solved = [dict(word=s.id, guess=e.answer) for s, e in zip(board.slots, board.entries)]
        plays = [dict(persona=p, attempts=solved, gave_up=False, words_solved=8) for p in LIMITS]
        wrong = [dict(word=s.id, guess="") for s in board.slots[1:] if s != source]
        plays[0].update(words_solved=1, gave_up=True, attempts=[
            dict(word=target.id, guess=""), solved[board.slots.index(source)], *wrong[:3]])
        after, report = learn(plays, board)
        self.assertTrue(any(l["target"] == target.id and l["reader"] == "sports_fan"
                            for l in report["letters"]))
        self.assertEqual(report["retries"], [])
        self.assertEqual(after["retries"], empty_state()["retries"])
        self.assertEqual(report["before"], report["after"])

    def test_distinct_readers_same_slot_nonblank_and_no_difficulty_reward(self):
        plays = retry("")
        plays[2]["attempts"][1]["guess"] = ""
        after, report = learn(plays)
        warning, = report["warnings"]
        self.assertTrue(warning["plausible"])
        self.assertEqual(warning["turns"], {"sports_fan": 2, "entertainment_fan": 2})
        self.assertEqual(sum(after["warnings"].values()), 1)
        self.assertNotIn("DANCER", json.dumps(after))
        self.assertNotIn("DANCER", json.dumps(recovery.log_entry(report)))
        self.assertEqual(sum(pair[1] for pair in after["groups"].values()), 3)
        # A different wrong guess leaves the same final failures and retry history.
        plays[1]["attempts"][1]["guess"] = "BANNER"
        other, different = learn(plays)
        self.assertFalse(different["warnings"])
        self.assertEqual(after | {"warnings": {}}, other)
        self.assertEqual(rank({"x": comb()}, [], after), rank({"x": comb()}, [], other))
        plays[0]["attempts"][1]["guess"] = "BANNER"
        _, repeated = learn(plays)
        self.assertEqual(repeated["warnings"][0]["evidence"], "no_supported_rival")
        self.assertFalse(repeated["warnings"][0]["plausible"])

    def test_best_single_neighbour_and_no_feedback(self):
        edges = [dict(source="a", target="b", value=.5), dict(source="c", target="b", value=1.),
                 dict(source="b", target="a", value=1.), dict(source="b", target="c", value=None)]
        base = dict(a=.9, b=.4, c=.3)
        result = project(edges, base, .25)
        self.assertEqual(result, project(reversed(edges), base, .25))
        self.assertEqual(result["b"]["source"], "a")
        self.assertAlmostEqual(result["b"]["q"], .4 + .25*.6*.45)
        self.assertAlmostEqual(result["a"]["q"], .9 + .25*.1*.4)
        self.assertEqual(result["c"]["q"], .3)

    def test_invalid_history_and_resealed_reports(self):
        state, _ = learn(retry())
        for key, value in (("retries", {}), ("warnings", {"direct/SINGER/role": 1}),
                           ("retries", state["retries"] | {"shared": [0, 1]})):
            with self.assertRaises(ValueError):
                checked_state(state | {key: value})
        with TemporaryDirectory() as folder:
            data = Path(folder)
            cfg = create_fixture(data)
            out = data / "runs" / "check"
            original = runner.prepare
            def once(config, date, root, **kwargs):
                if date != cfg.training[0]:
                    raise InterruptedError
                return original(config, date, root, **kwargs)
            with patch.object(runner, "prepare", once), self.assertRaises(InterruptedError):
                runner.train(cfg, data, out, out / "submission")
            record = runner.read(out / "rounds/1.json")
            for section, key in (("plan", "routes"), ("observed", "routes"),
                                 ("plan", "rivals"), ("observed", "retries"),
                                 ("observed", "warnings"), ("plan", "coefficient")):
                forged = deepcopy(record)
                forged["content"]["crossings"][section][key] = "altered"
                forged["digest"] = digest(forged["content"])
                with self.assertRaisesRegex(ValueError, "crossing evidence"):
                    runner.checkpoint(forged, 1, cfg.training[0], {})
