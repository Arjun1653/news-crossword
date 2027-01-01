"""Adversarial checks on invented news. No external files or live publisher."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from crossword.clues import leaks
from crossword.contracts import INTERESTS
from crossword.creator.clues import extract, terms, word
from crossword.creator.grid import generate, reconstruct
from crossword.creator.review import render, review
from crossword.creator.select import alternatives, variants
from crossword.engine import prepare, support
from crossword.news import inspect_pool, parse
from stories import story
from test_grid import fixture
from test_runner import create_fixture


DATE = "2010-01-01"


def article(headline, lead, topic="sports", i=0):
    row = story("Cedar", i, DATE)
    return parse(row | dict(title=headline, body=lead+"\n"+row["body"], topic=topic), DATE)


class Sources(unittest.TestCase):
    def test_boilerplate_wall_and_cutoff(self):
        row = story("Cedar", 0, DATE)
        for bad in ("Subscribe for more articles and stories. " * 30,
                    row["body"] + " Subscribe to <b>continue</b> reading",
                    row["body"] + "..."):
            with self.subTest(bad=bad[:10]), self.assertRaises(ValueError):
                parse(row | dict(body=bad), DATE)
        clean = parse(row | dict(body=row["body"] + "\nPhotograph: The launch"), DATE)
        self.assertEqual(clean.body, row["body"])

    def test_canonical_and_publication_guards(self):
        row = story("Stone", 2, DATE)
        for url in ("https://www.theguardian.com/sport/2010/jan/02/story",
                    "https://www.theguardian.com/sport/live/2010/jan/01/story",
                    "https://news.example.com/path", "https://user@press.org/page",
                    "https://press.org/a?tracking=yes", "https://press.org/../post"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse(row | dict(url=url), DATE)
        self.assertEqual(parse(row | dict(published_at=DATE+"T00:01:00+09:00"), DATE)
                         .published_at[:10], DATE)

    def test_syndication_deterministic(self):
        row = story("Cedar", 0, DATE)
        other = row | dict(url="https://other.fixture.org/report", title="Local exhibition results",
                           body="A slightly different opening.\n" + row["body"])
        first, skipped = inspect_pool([row, other], DATE)
        self.assertEqual(first, inspect_pool([other, row], DATE)[0])
        self.assertEqual(len(first), 1)
        self.assertEqual(skipped[0][1], "duplicate story")


class Editorial(unittest.TestCase):
    def test_relations_keep_score_direction_and_alternative(self):
        a = article("Ravens beat Otters 3-1 in the Winter final",
                    "The Ravens beat the Otters by two goals in the final.")
        cs, _ = extract([a])
        self.assertEqual({c.style for c in cs if c.answer == "RAVENS"}, {"direct", "indirect"})
        self.assertTrue(any(c.answer == "OTTERS" and "beaten" in c.clue for c in cs))
        for c in cs:
            self.assertFalse(leaks(c.answer, c.clue))
            self.assertNotIn("_", c.clue)
            self.assertIn(c.answer, terms(a.body))
            self.assertEqual(support(c)["location"], "headline")
        for title in (a.title+"?", a.title.replace("3-1", "1-3")):
            cs, _ = extract([replace(a, title=title)])
            self.assertFalse({"RAVENS", "OTTERS"} & {c.answer for c in cs})

    def test_conflicting_reports_and_hypotheticals(self):
        items = [article(f"{name} wins the Winter festival", f"{name} drew crowds.", i=i)
                 for i, name in enumerate(("Birch", "Aspen"))]
        cs, counts = extract(items)
        self.assertFalse(cs)
        self.assertEqual(counts["ambiguous"], 2)
        self.assertEqual(extract(items[::-1]), (cs, counts))
        self.assertFalse(extract([replace(items[0], title="What if Birch wins the Winter festival?")])[0])

    def test_name_guards(self):
        a = article("Manchester United claims victory in Milan",
                    "Manchester United scored twice. United won despite the rain.")
        self.assertFalse({"MANCHESTER", "UNITED"} & {c.answer for c in extract([a])[0]})
        self.assertEqual(word("Martínez"), "MARTINEZ")
        self.assertEqual(word("O’Neil"), "")
        self.assertEqual(word("Łódź"), "")
        self.assertIn("BMW", terms("BMW’s annual results"))
        self.assertNotIn("TEA", terms("tea-time"))

    def test_detail_support_and_cross_type_rival(self):
        a = article("Sparks review – a new adventure", "The film by writer-director Anna North opens today.",
                    "entertainment")
        cs, _ = extract([a])
        e = next(c for c in cs if c.answer == "NORTH" and c.style == "direct")
        self.assertEqual(support(e)["location"], "paragraph 1")
        actor = replace(e, answer="GLASS", clue="Film reviewed with Anna North")
        self.assertNotIn("GLASS", alternatives(e, [e, actor]))

    def test_amount_attached_to_correct_fact(self):
        a = article("Alder raises banker pay and bonuses after 42% surge in annual profit",
                    "Alder banker pay and bonuses rose. Annual profit increased by 42%.",
                    "current_affairs")
        cs, _ = extract([a])
        self.assertTrue(any("42%" in c.clue for c in cs if c.answer == "PROFIT"))
        self.assertFalse(any("42%" in c.clue for c in cs if c.answer in {"PAY", "BONUSES"}))

    def test_spill_and_no_rival(self):
        board = generate(fixture(), 11, 5000, 1)[0][0]
        bad = replace(board.entries[0], clue=f"Look up {board.entries[1].answer}’s rival")
        with self.assertRaisesRegex(ValueError, "disclosure"):
            variants([board], [bad, *board.entries[1:]])
        self.assertFalse(alternatives(board.entries[0], fixture()))

    def test_grid_order_and_budget(self):
        items = fixture()
        result = generate(items, 17, 2400, 4)
        self.assertEqual(result, generate(items[::-1], 17, 2400, 4))
        boards, attempts = result
        self.assertLessEqual(attempts, 2400)
        for b in boards:
            self.assertEqual(reconstruct(b.grid, b.entries), b)
            self.assertEqual(len({e.article.url for e in b.entries}), 8)
            self.assertEqual(set(INTERESTS), {e.article.topic for e in b.entries})
        with self.assertRaises(ValueError):
            generate([replace(c, answer="PLUM") for c in items], 10, 100)

    def test_private_proof_untrusted_text_and_replay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = create_fixture(root)
            for day in (*cfg.training, *cfg.evaluation):
                (root / f"{day}.json").unlink()
            info = review(cfg, root, root / "review")
            trace = json.loads(Path(info["evidence"]).read_text())
            self.assertEqual(len(trace["selected_entries"]), 8)
            self.assertEqual(trace["initial_state"], {})
            self.assertEqual(trace["selection"]["selected"], info["selected"])
            masked = json.loads(Path(info["masked"]).read_text())
            self.assertEqual(set(masked), {"grid", "slots"})
            self.assertEqual(set("".join(masked["grid"])), {"#", "."})
            self.assertFalse({"answer", "source", "topic"} & set(masked["slots"][0]))
            _, cs, boards, stats = prepare(cfg, cfg.development, root)
            self.assertEqual(stats["pool_digest"], info["pool_digest"])
            board = boards[info["selected"]]
            e = board.entries[0]
            hostile = replace(e.article, title="<script>alert(1)</script>")
            changed = replace(e, article=hostile, evidence=hostile.title)
            view = render(replace(board, entries=(changed, *board.entries[1:])), cs, stats, DATE)
            self.assertNotIn("<script>", view)
            self.assertIn("&lt;script&gt;", view)
            self.assertEqual(view.count("<details>"), 8)
