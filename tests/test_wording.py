"""T02/T21. Review a single supported edit without playing any proposals."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from crossword.contracts import LIMITS
from crossword.creator.clues import extract, terms
from crossword.creator.features import warning_pattern
from crossword.creator.grid import generate, reconstruct
from crossword.creator.select import layout_id, variants
from crossword.creator.wording import Wording, conflict, verify_rendering
from crossword.learning import empty_state
from test_creator import article
from test_grid import fixture


def transfer(first="Vera", last="Plum", club="Albion", i=0):
    return article(f"{first} {last} leaves {club} for Ravens in £4m deal",
                   f"{first} {last} joined Ravens from {club}. Another club paid £9m.",
                   "sports", i)


def controlled(mixed=False):
    grid = generate(fixture(), 5, 10000, 1)[0][0]
    firsts = ("Vera", "Lena", "Mika", "Josh", "Anders", "Jack", "Mira", "Glen")
    stories = [transfer(firsts[i], e.answer.title(), i=i) for i, e in enumerate(grid.entries)]
    if mixed:
        stories[:2] = [replace(a, topic="entertainment") for a in stories[:2]]
    pairs = {}
    candidates, _ = extract(stories, pairs=pairs)
    direct = [pairs[a.url, e.answer].direct for a, e in zip(stories, grid.entries)]
    return reconstruct(grid.grid, direct), candidates, pairs


def feedback():
    # All eight stories are sports. Shorter wording helps an over-target reader
    # while making the projected gap worse for both readers starting just above five.
    return empty_state() | dict(observations=25, groups={
        "own/headline/direct": [4, 1], "other/headline/direct": [4, 4],
        "own/headline/indirect": [0, 4], "other/headline/indirect": [0, 8]})


class WordingTests(TestCase):
    def test_evidence_changes_which_two_edits_are_constructed(self):
        board, cs, pairs = controlled(mixed=True)
        key = layout_id(board)
        def render(state):
            audit = {}
            boards = variants([board], cs, audit, state=state, pairs=pairs)
            return {e.answer for b in boards.values() for e in b.entries if e.style == "indirect"}, audit

        cold, _ = render({})
        state = empty_state() | dict(observations=17, groups={
            "own/headline/direct": [8, 0], "other/headline/direct": [3, 1],
            "own/headline/indirect": [0, 4], "other/headline/indirect": [0, 1]})
        guided, audit = render(state)
        self.assertEqual(cold, {e.answer for e in board.entries[:2]})
        self.assertEqual(guided, {e.answer for e in board.entries[2:4]})
        verify_rendering(audit, {key}, set(), {})
        row = audit["decisions"][key]["edits"][2]
        row["closer"] = ["current_affairs_fan"]
        with self.assertRaisesRegex(ValueError, "cue effect"):
            verify_rendering(audit, {key}, set(), {})

    def test_swap_deal_is_not_a_fee(self):
        a = transfer()
        a = replace(a, title=a.title.replace("£4m", "swap"), body=a.body + " A deal was signed.")
        pairs = {}
        extract([a], pairs=pairs)
        self.assertIn((a.url, "PLUM"), pairs)
        self.assertNotIn((a.url, "DEAL"), pairs)

    def test_one_edit_and_three_predictions_before_ranking(self):
        board, cs, pairs = controlled()
        audit = {}
        with (patch("crossword.game.play", side_effect=AssertionError("played")),
              patch("crossword.creator.select.rank", side_effect=AssertionError("ranked"))):
            options = variants([board], cs, audit, state=feedback(), pairs=pairs)
        self.assertEqual(len(options), 3)
        trace = audit["decisions"][layout_id(board)]
        self.assertEqual(trace["parent"]["order"], 3)
        edit = trace["edits"][0]
        self.assertEqual(edit["order"], 1)
        self.assertEqual(edit["closer"], ["sports_fan"])
        self.assertEqual(edit["farther"], ["entertainment_fan", "current_affairs_fan"])
        self.assertEqual(set(edit["change"]), set(LIMITS))
        self.assertAlmostEqual(edit["projected"]["sports_fan"], 7*7.6/9 + 3.6/8)
        self.assertAlmostEqual(edit["worst"], 7*7.6/9 + 3.6/8 - 6)
        self.assertAlmostEqual(edit["total"], edit["worst"] + 2*(5 - 7*7.6/12 - .3))
        for name in ("entertainment_fan", "current_affairs_fan"):
            self.assertAlmostEqual(edit["change"][name], .3 - 7.6/12)
        ref = audit["pairs"][edit["pair"]]
        self.assertEqual(ref["removed"]["value"], "Albion")
        self.assertEqual(ref["location"], "headline")
        self.assertEqual([c["value"] for c in ref["retained"]], ["Vera", "Ravens"])
        self.assertEqual(ref["direct"].replace(ref["removed"]["span"], ""), ref["indirect"])
        for key, choice in options.items():
            self.assertEqual(choice.grid, board.grid)
            self.assertEqual(reconstruct(choice.grid, choice.entries), choice)
            changed = [i for i, (a, b) in enumerate(zip(board.entries, choice.entries)) if a != b]
            self.assertEqual(len(changed), int(key != trace["parent"]["candidate"]))

    def test_ambiguity_warning_protects_context_and_neutral_is_independent(self):
        board, cs, pairs = controlled()
        parent = board.entries[0]
        state = feedback()
        state["warnings"][warning_pattern(pairs[parent.article.url, parent.answer].indirect)] = 1
        audit = {}
        self.assertEqual(list(variants([board], cs, audit, state=state, pairs=pairs).values()), [board])
        trace = audit["decisions"][layout_id(board)]
        self.assertTrue(all(row["skipped"] == "retain_context" for row in trace["edits"]))
        self.assertEqual(audit["unused"], 2)
        cold, learned = {}, {}
        for evidence, log in (({}, cold), (state, learned)):
            variants([board], cs, log, state=evidence, pairs=pairs, neutral={layout_id(board)})
        self.assertEqual(cold, learned)
        self.assertEqual(cold["decisions"][layout_id(board)]["parent"]["order"], 1)

    def test_unsupported_relationship_and_unverified_short_are_rejected(self):
        board, cs, pairs = controlled()
        key = board.entries[0].article.url, board.entries[0].answer
        pair = pairs[key]
        forged = replace(pair.indirect, clue="Vera who moved to Albion")
        audit = {}
        options = variants([board], [*board.entries, forged], audit, pairs=pairs)
        self.assertEqual(list(options.values()), [board])
        self.assertEqual(audit["rejected_edits"], {"unverified_edit": 1})
        # Both clubs occur in the same title. Swapping direction still fabricates a move.
        reversed_pair = replace(pair, direct=replace(pair.direct, clue="Vera who moved from Ravens to Albion"),
                                indirect=forged, edit=replace(pair.edit, value="Ravens",
                                    fragment=" from Ravens", retained=("Vera", "Albion")))
        with self.assertRaisesRegex(ValueError, "unsupported_relation"):
            reversed_pair.evidence()

    def test_same_length_rival_only_after_removal_keeps_both_direct_clues(self):
        articles = [transfer(), transfer(last="Lake", club="Birch", i=1)]
        audit, pairs = [], {}
        cs, _ = extract(articles, audit, pairs)
        subjects = [c for c in cs if c.answer in {"PLUM", "LAKE"}]
        self.assertEqual({(c.answer, c.style) for c in subjects},
                         {("PLUM", "direct"), ("LAKE", "direct")})
        self.assertTrue(all((c.article.url, c.answer) not in pairs for c in subjects))
        self.assertEqual(sum(row["reason"] == "ambiguous" and
                             row["clue"] == "Vera who moved to Ravens" for row in audit), 2)

    def test_unsupported_single_and_split_disclosure(self):
        a = article("Birch wins the Valley exhibition", "Birch won on Saturday.")
        pairs = {}
        cs, _ = extract([a], pairs=pairs)
        self.assertFalse(pairs)
        self.assertEqual([c.style for c in cs if c.answer == "BIRCH"], ["direct"])
        board, _, _ = controlled()
        first, second = board.entries[:2]
        for glue in (" ", ".", "’", "-"):
            own = replace(first, clue="Player called " + glue.join(first.answer))
            spill = replace(first, clue="Teammate of " + glue.join(second.answer))
            self.assertEqual(conflict((own, second)), "leak")
            self.assertEqual(conflict((spill, second)), "cross_clue")
        self.assertEqual(conflict((first, replace(second, clue=first.clue))), "duplicate_clue")

    def test_one_word_omission_must_not_create_a_hidden_answer(self):
        # Removing "actor" joins "of" to "Fern" and discloses OFFER.
        a = article("Sparks review – a new adventure",
                    "The film actor Fern Offer plays a role in Sparks.", "entertainment")
        audit = []
        cs, _ = extract([a], audit)
        self.assertEqual([c.style for c in cs if c.answer == "OFFER"], ["direct"])
        self.assertTrue(any(r["reason"] == "leak" and "of Fern" in r["clue"] for r in audit))

    def test_body_and_headline_sources_stay_attached(self):
        item = article("Sparks review – a new adventure",
                       "The film by writer-director Anna North opens today.", "entertainment")
        pairs = {}
        cs, _ = extract([item], pairs=pairs)
        pair = pairs[item.url, "NORTH"]
        evidence = pair.evidence()
        self.assertEqual(evidence["location"], "paragraph 1")
        self.assertEqual(evidence["removed"]["location"], "paragraph 1")
        self.assertEqual(evidence["retained"][0]["location"], "headline")
        self.assertTrue(all(c.answer in terms(c.evidence) for c in cs))
        self.assertEqual(pair.indirect.clue, "Director of “Sparks”, by surname")
        self.assertIn("Anna", pair.direct.clue)
        self.assertTrue(Wording(cs, pairs, empty_state()).evidence)
