from dataclasses import asdict, replace
import unittest
from crossword.contracts import LIMITS
from crossword.creator.grid import generate
from crossword.game import play, play_all, sessions
from crossword.player.reader import view
from crossword.player.solver import suggest, choose
from test_grid import fixture


class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = fixture()
        cls.puzzle = generate(cls.entries, 5, 10000, 1)[0][0]

    def test_hidden_fact_and_positive_control(self):
        a = replace(self.entries[0].article, title="Last ball decides the match",
                    topic="sports", body="Bowler Smith sealed dramatic victory")
        b = replace(a, body="Bowler Jones sealed dramatic victory")
        first, second = sessions([a]), sessions([b])
        for persona in ("entertainment_fan", "current_affairs_fan"):
            self.assertEqual(first[persona], second[persona])
            self.assertEqual(play(self.puzzle, first[persona], persona),
                             play(self.puzzle, second[persona], persona))
            self.assertEqual(set(asdict(view([a], persona)[0])), {"id", "title"})
        for memory, word in [(first, "SMITH"), (second, "JONES")]:
            _, options = suggest("Bowler ____ sealed dramatic victory", ".....",
                                 memory["sports_fan"])
            self.assertEqual(options[0]["word"], word)

    def test_crossing_and_grounding(self):
        clue = "Performer on a stage tour"
        def names(pattern):
            return {c["word"] for c in suggest(clue, pattern, ())[1]}
        self.assertEqual(names(".....R"), {"SINGER", "DANCER"})
        self.assertEqual(names("S....R"), {"SINGER"})
        self.assertFalse(names("X....."))

    def test_limits_and_reset(self):
        for persona, limit in LIMITS.items():
            valid = self.puzzle.entries[1].answer
            scripted = iter([dict(word=s.id, guess=valid if i == 1 else "")
                             for i, s in enumerate(self.puzzle.slots)])
            result, trace = play(self.puzzle, (), persona, lambda *_: next(scripted, None))
            self.assertTrue(result["gave_up"])
            self.assertEqual(result["words_solved"], 1)
            self.assertEqual(len(trace), 2 + limit)
            self.assertEqual(trace[1]["streak"], 0)

    def test_reset_and_exhaustion(self):
        memories = sessions([e.article for e in self.entries])
        first = play_all(self.puzzle, memories)
        sessions([])
        self.assertEqual(first, play_all(self.puzzle, sessions([e.article for e in self.entries])))
        finished, trace = play(self.puzzle, (), "sports_fan", lambda *_: None)
        self.assertFalse(finished["gave_up"])
        self.assertFalse(trace)

    def test_retry_and_solution_isolation(self):
        p = self.puzzle
        self.assertEqual(set(asdict(p.masked())), {"grid", "slots"})
        self.assertFalse(any("answer" in asdict(s) for s in p.slots))
        altered = replace(p, grid=tuple("".join("#" if c == "#" else "Z" for c in row)
                                        for row in p.grid),
                          entries=tuple(replace(e, answer="Z"*len(e.answer),
                                        article=replace(e.article, url="https://fixture.test/changed"))
                                        for e in p.entries))
        self.assertEqual(choose(p.masked(), (), {}), choose(altered.masked(), (), {}))
        move = dict(word=p.slots[0].id, guess="")
        with self.assertRaisesRegex(ValueError, "ineligible retry"):
            play(p, (), "sports_fan", lambda *_: move)
        for i, one in enumerate(p.slots):
            for j, two in enumerate(p.slots):
                if i != j and set(one.cells()) & set(two.cells()):
                    steps = iter([dict(word=one.id, guess=""),
                                  dict(word=two.id, guess=p.entries[j].answer),
                                  dict(word=one.id, guess=p.entries[i].answer)])
                    result, trace = play(p, (), "sports_fan", lambda *_: next(steps, None))
                    self.assertEqual(result["words_solved"], 2)
                    self.assertNotEqual(trace[0]["pattern"], trace[2]["pattern"])
                    return
        self.fail("No crossing")
