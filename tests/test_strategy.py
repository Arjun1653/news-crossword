"""Player-only controls. Deliberately fictional names, unrelated to the real corpus."""
from dataclasses import replace
import unittest

from crossword.contracts import Article, Board, Slot, LIMITS
from crossword.game import play
from crossword.player.reader import remember, view
from crossword.player.solver import choose, suggest
from crossword.player.strategy import opportunities
from crossword.player_probe import event_probe
from crossword.player_audit import evidence
from test_player import miniature


def packet(title, body, topic="sports"):
    return Article(title, "", "", topic, body)


class AssociativeRecall(unittest.TestCase):
    def test_explicit_event_outranks_association(self):
        loose, explicit = event_probe()
        self.assertEqual(loose["sports_fan"], [("MARSH", "associated"), ("STONE", "associated")])
        self.assertEqual(explicit["sports_fan"], [("STONE", "explicit"), ("MARSH", "associated")])
        for p in ("entertainment_fan", "current_affairs_fan"):
            self.assertEqual(loose[p], [])
            self.assertEqual(explicit[p], [])

    def test_evidence_requires_both_the_role_and_the_same_headline(self):
        item = packet("Cedar Cup final goes to extra time", "Forward Leon Marsh played.")
        memory = remember([item], "sports_fan")
        visible = {s.id: s for s in view([item], "sports_fan")}
        clue = "Surname of the scorer in the Cedar Cup final"
        choice = suggest(clue, ".....", memory)[1][0]
        self.assertEqual(evidence(choice, memory, visible, "....."), "article 1, sentence 1")
        for change in (dict(role="scorer"), dict(headline_cues=["birch"])):
            with self.assertRaises(ValueError):
                evidence(choice | change, memory, visible, ".....")
        with self.assertRaisesRegex(ValueError, "forbidden body"):
            restricted = {s.id: s for s in view([item], "entertainment_fan")}
            evidence(choice, memory, restricted, ".....")

    def test_associations_are_tied_to_one_visible_event(self):
        clue = "Surname of the scorer in the Cedar Cup final"
        unrelated = packet("Birch Cup final ends in a draw", "Striker Milo Stone scored.")
        event = packet("Cedar Cup final ends in a draw", "Forward Leon Marsh played.")
        for pool in ([unrelated], [event, unrelated], [unrelated, event]):
            _, options = suggest(clue, ".....", remember(pool, "sports_fan"))
            self.assertNotIn("STONE", [x["word"] for x in options])
            if len(pool) > 1:
                self.assertEqual(options[0]["word"], "MARSH")
                self.assertIn("cedar", options[0]["headline_cues"])
                self.assertEqual(options[0]["role"], "forward")
        self.assertFalse(suggest(clue, "S....", remember([event], "sports_fan"))[1])
        self.assertFalse(suggest(clue, ".....", remember([event], "sports_fan"), ["MARSH"])[1])

    def test_swaps_for_every_persona_and_other(self):
        for topic, participant, sought in (("sports", "Striker", "scorer"),
                                            ("entertainment", "Actor", "director"),
                                            ("current_affairs", "Senator", "mayor"),
                                            ("other", "Senator", "mayor")):
            clue = f"Surname of the {sought} at Cedar"
            slot = Slot("1A", "across", 1, 1, 5, clue)
            b = Board((".....",), (slot,))
            for p in LIMITS:
                moves = []
                for last in ("Marsh", "Stone"):
                    a = packet("Cedar hosts a meeting", f"{participant} Mira {last} arrived.", topic)
                    moves.append(choose(b, remember([a], p), {}))
                if p == topic + "_fan":
                    self.assertEqual([x["guess"] for x in moves], ["MARSH", "STONE"])
                    self.assertTrue(all(x["recall"] == "associated" for x in moves))
                else:
                    self.assertEqual(moves[0], moves[1])
                    self.assertEqual(moves[0]["pencil"], [])
                    self.assertEqual(moves[0]["guess"], "")

    def test_weak_association_cannot_replace_a_named_link(self):
        m = remember([packet("Cedar Cup final", "Striker Milo Stone played.")], "sports_fan")
        self.assertFalse(suggest("Surname of Liam (Cedar Cup)", ".....", m)[1])

    def test_body_support_is_stronger_than_headline_familiarity(self):
        a = packet("Mira Verran takes the prize", "Mira Verran spoke about her prize.")
        outcome = []
        for p in ("sports_fan", "current_affairs_fan"):
            options = suggest("First name of Verran", "....", remember([a], p))[1]
            self.assertEqual(options[0]["word"], "MIRA")
            outcome.append(options[0])
        self.assertEqual([x["recall"] for x in outcome], ["explicit", "headline"])
        self.assertGreater(outcome[0]["score"], outcome[1]["score"])


class PencilAndRisk(unittest.TestCase):
    def test_only_discriminating_positions_help(self):
        slots = (Slot("1A", "across", 1, 1, 6, "Performer"),
                 Slot("1D", "down", 1, 1, 4, "Melody"),
                 Slot("2D", "down", 1, 6, 4, "Route"))
        b = Board(("......", ".####.", ".####.", ".####."), slots)
        moves = {"1A": {"pencil": ["DANCER", "SINGER"]},
                 "1D": {"pencil": ["SONG"]}, "2D": {"pencil": ["ROAD"]}}
        routes = opportunities(b, moves)
        self.assertEqual(list(routes), ["1D"])
        self.assertEqual(routes["1D"][0]["position"], 1)
        self.assertEqual(routes["1D"][0]["separation"], 1)
        moves["1D"]["pencil"] = ["TUNE"]
        self.assertFalse(opportunities(b, moves))

    def test_tentative_letters_never_enter_board_or_wrong_feedback(self):
        p = miniature()
        second = replace(p.slots[1], clue="Familiar childhood melody")
        _, trace = play(replace(p, slots=(p.slots[0], second)), (), "sports_fan")
        self.assertEqual(trace[0]["strategy"], "best remaining guess")
        self.assertEqual(trace[0]["pencil"], ["DANCER", "SINGER"])
        self.assertEqual(trace[0]["visible"], p.masked().grid)
        self.assertEqual(trace[1]["pattern"], "....")
        self.assertEqual(trace[2]["pattern"], "S.....")
        self.assertEqual(trace[2]["pencil"], ["SINGER"])

    def test_risk_before_blank_without_lowering_certainty(self):
        slots = (Slot("1A", "across", 1, 1, 4, "Mystery"),
                 Slot("2A", "across", 2, 1, 4, "Familiar childhood melody"))
        b = Board(("....", "...."), slots)
        decision = choose(b, (), {})
        self.assertLess(decision["confidence"], .35)
        self.assertEqual(decision["strategy"], "best remaining guess")
        self.assertEqual(decision["guess"], "SONG")
        self.assertEqual(decision["word"], "2A")
        past = {"2A": [dict(pattern="....", guess="SONG", correct=True)]}
        self.assertEqual(choose(b, (), past)["strategy"], "blank")

    def test_safe_answer_before_weak_guess(self):
        b = Board(("....", "...."), (Slot("1A", "across", 1, 1, 4, "Familiar childhood melody"),
                                     Slot("2A", "across", 2, 1, 4, "Familiar melody")))
        self.assertEqual(choose(b, (), {})["word"], "2A")
