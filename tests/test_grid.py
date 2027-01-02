import unittest
from dataclasses import replace
from crossword.contracts import Article, Candidate, INTERESTS
from crossword.creator.grid import generate, positions, reconstruct
from crossword.creator.select import rank, variants
from crossword.clues import leaks


def fixture():
    vocabulary = "GARDEN HARVEST ORANGE PEAR APPLE PLUM GRAPE BERRY PEACH MELON TREE SEED " \
                 "SAGE LIME PARK MINT ROSE TULIP PEONY SOIL LAWN LEAF MOSS CANE GREEN"
    return [Candidate(word, f"Sample entry number {i}", "direct",
                      Article(f"Story about {word}", f"https://fixture.test/{i}",
                              "2024-07-15T00:00:00Z", INTERESTS[i % 3], word), word)
            for i, word in enumerate(vocabulary.split())]


class GridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = fixture()
        cls.boards, cls.steps = generate(cls.entries, 5, 10000, 5)
        cls.board = cls.boards[0]

    def test_reproducible_and_connected(self):
        self.assertEqual(generate(self.entries, 5, 10000, 5), (self.boards, self.steps))
        for board in self.boards:
            self.assertEqual(reconstruct(board.grid, board.entries), board)
            self.assertEqual(len(board.slots), 8)
            self.assertEqual(len(set(s.id for s in board.slots)), 8)
            self.assertEqual(set("".join(board.masked().grid)), set("#."))
            for entry, slot in zip(board.entries, board.slots):
                self.assertFalse(leaks(entry.answer, entry.clue))
                self.assertEqual("".join(board.grid[y][x] for y, x in slot.cells()), entry.answer)

    def test_crossings_do_not_extend_existing_runs(self):
        for dr, dc in ((1, 0), (0, 1)):
            sea = {(2+i*dr, 2+i*dc): letter for i, letter in enumerate("SEA")}
            self.assertIsNone(positions("SEALS", 2, 2, dr, dc, sea))
            self.assertIsNone(positions("ISEAL", 2-dr, 2-dc, dr, dc, sea))
            self.assertTrue(positions("SEALS", 2, 2, dc, dr, sea))
            crossings = {(2, 2): "S", (2+2*dr, 2+2*dc): "A"}
            self.assertEqual(len(positions("SEALS", 2, 2, dr, dc, crossings)), 3)

    def test_bad_boards(self):
        with self.assertRaises(ValueError):
            reconstruct(["AA#######", "#########","#####AAA#"] + ["#########"]*6,
                        self.board.entries)
        with self.assertRaises(ValueError):
            reconstruct(self.board.grid, self.board.entries[:1]*8)
        with self.assertRaises(ValueError):
            reconstruct(self.board.grid, (replace(self.board.entries[0], answer="ZZZ"),)
                        + self.board.entries[1:])
        with self.assertRaises(ValueError):
            generate(self.entries, 1, 1)

    def test_selection(self):
        options = variants(self.boards, self.entries)
        records = rank(options, self.entries, {})
        self.assertEqual(len(records), len(options))
        self.assertEqual(len(records[0]["predicted"]), 3)
        self.assertEqual(records, rank(options, self.entries, {}))
