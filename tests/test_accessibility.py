"""Fictional T10/T18 examples. No reader state or news snapshots needed."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword import runner
from crossword.creator.features import Features, features, primary_cue
from crossword.creator.select import digest, rank
from crossword.creator.crossings import opportunities
from crossword.learning import RULE, accessibility, checked_state, empty_state, profile, update
from crossword.observations import observe
from test_observations import comb, public, retry
from test_runner import create_fixture


def with_clues(board, clues):
    return replace(board, entries=tuple(replace(e, clue=c) for e, c in zip(board.entries, clues)),
                   slots=tuple(replace(s, clue=c) for s, c in zip(board.slots, clues)))


class Accessibility(TestCase):
    def test_fixed_primary_cue_and_type_per_variant(self):
        entry = comb().entries[0]
        for clue, family, cue in (
            ("Surname of actor Vera (Festival)", "surname", "person"),
            ("Vera who directed 'Sunrise'", "surname", "person"),
            ("Director of 'Sunrise', by surname", "surname", "role"),
            ("Vera’s given name (City Cup)", "given", "person"),
            ("New manager at Albion United", "entity", "team"),
            ("Side that beat Albion 2-1 in the City Cup", "entity", "team"),
            ("Runner-up in the City Cup", "entity", "event"),
            ("Owner of the battery factory in York", "entity", "place"),
            ("Film ranked No. 3 on the UK list for 2001", "work", None),
            ("Word before 'Stone' in a film title", "work", None),
            ("Surname on the £3m move to Albion", "surname", "amount"),
            ("Company planning a $2m purchase of Indigo", "entity", "amount"),
            ("Some other wording", None, None),
        ):
            with self.subTest(clue=clue):
                e = replace(entry, clue=clue)
                self.assertEqual(features(e, "sports_fan"), Features(
                    "own/headline/direct", "headline/" + family if family else None,
                    "own/" + cue if cue else None))
                changed = replace(e, evidence="£2m", article=replace(e.article, body="1%"))
                self.assertEqual(features(changed, "sports_fan"), features(e, "sports_fan"))
        self.assertEqual(primary_cue("Surname of actor Vera in a 5% deal"), "amount")
        self.assertEqual(primary_cue("Devices for vehicles in the UK"), "place")
        for clue in ("In 1991 at age 94", "Shares in Indigo Bank", "Film with a 3-2 score"):
            self.assertIsNone(primary_cue(clue))

    def test_whole_word_exposure_and_independent_axes(self):
        entry = replace(comb().entries[0], answer="GROWTH", style="indirect",
                        clue="Expansion that slowed in York")
        for title, exposure in (("Regrowth", "detail"), ("growth-led", "detail"),
                                ("Growth's effect", "headline")):
            e = replace(entry, article=replace(entry.article, title=title))
            self.assertEqual(features(e, "sports_fan"), Features(
                f"own/{exposure}/indirect", exposure + "/ordinary", "own/place"))
            self.assertEqual(features(e, "entertainment_fan"), Features(
                f"other/{exposure}/indirect", exposure + "/ordinary", "other/place"))
        with self.assertRaisesRegex(ValueError, "style"):
            features(replace(entry, style=""), "sports_fan")

    def test_hand_calculation_reversal_and_empty_children(self):
        tags = Features("own/headline/direct", "headline/given", "own/person")
        for hits, misses, p, family, base in ((3, 1, .625, .7, 73/120),
                                              (1, 3, .375, .3, 47/120)):
            counts = empty_state() | dict(
                observations=4, groups={tags.group: [hits, misses]},
                types={tags.answer_type: [int(hits == 3), int(hits == 1)]},
                cues={tags.cue: [int(hits == 1), int(hits == 3)]})
            row = accessibility(checked_state(counts), tags)
            self.assertEqual(row["group"]["p"], p)
            self.assertEqual(row["answer_type"]["p"], family)
            self.assertEqual(row["cue"]["p"], .5)
            self.assertEqual(row["cue"]["support"], "sparse")
            self.assertAlmostEqual(row["raw"], base)
            fallback = accessibility(counts, Features(tags.group, "headline/work", None))
            self.assertEqual(fallback["answer_type"]["support"], "unseen")
            self.assertEqual(fallback["cue"]["support"], "unsupported")
            self.assertEqual(fallback["raw"], p)
            # The same observed child must shrink to a different, unseen parent.
            other = accessibility(counts, tags._replace(group="own/headline/indirect"))
            self.assertEqual(other["group"]["p"], .5)
            self.assertEqual(other["answer_type"]["p"], .6 if hits == 3 else .4)

    def test_reversed_actual_attempts_and_retry_count_once(self):
        board = with_clues(comb(), ("Director of 'Sunrise', by surname",
                                    "Winner of the winter fair", "Host of the spring show",
                                    "Runner-up in the Hill Cup"))
        for plays, p, family, cue in (
            (retry(""), .625, 2.5/7, .5),
            (public([("1A", "SINGER"), ("1D", ""), ("2D", ""), ("3D", "")], 1, True),
             .375, 4.5/7, .5),
        ):
            learned, _, _, _ = update({}, board, observe(board, plays), opportunities(board, []))
            self.assertEqual(learned["observations"], 12)
            for table in ("groups", "types", "cues"):
                self.assertEqual(sum(map(sum, learned[table].values())), 12)
            self.assertEqual(set(learned["types"]), {"headline/surname", "headline/entity"})
            self.assertEqual(set(learned["cues"]),
                             {"own/role", "other/role", "own/event", "other/event"})
            row = profile(json.loads(json.dumps(learned)), board)["sports_fan/1A"]
            self.assertEqual(sum(row["answer_type"]["counts"]), 3)
            self.assertEqual(sum(row["cue"]["counts"]), 1)
            self.assertEqual(row["group"]["p"], p)
            self.assertEqual(row["answer_type"]["p"], family)
            self.assertEqual(row["cue"]["p"], cue)
            self.assertAlmostEqual(row["raw"], (p + family + cue)/3)

    def test_unattempted_and_unsupported_do_not_create_child_counts(self):
        board = with_clues(comb(), ("Surname of actor Vera", "Tune", "Home", "Route"))
        plays = public([("1A", "SINGER"), ("1D", "SONG"), ("2D", "NEST"), ("3D", "ROAD")], 4)
        # The sports reader quits before reaching the only tagged entry.
        plays[0].update(attempts=[dict(word=s.id, guess="") for s in board.slots[1:]],
                        gave_up=True, words_solved=0)
        learned, _, _, _ = update({}, board, observe(board, plays), opportunities(board, []))
        self.assertEqual(learned["observations"], 11)
        self.assertEqual(learned["types"], {"headline/surname": [2, 0]})
        self.assertEqual(learned["cues"], {"other/person": [2, 0]})
        row = profile(learned, board)["sports_fan/1A"]
        self.assertEqual(row["cue"]["p"], 2/7)
        self.assertEqual(row["cue"]["support"], "unseen")

    def test_reversing_only_child_evidence_switches_ranking_without_play(self):
        board = comb()
        variants = {key: with_clues(board, (clue,) + tuple(s.clue for s in board.slots[1:]))
                    for key, clue in (("a", "Surname of actor Vera"),
                                      ("b", "Director of 'Sunrise', by surname"))}
        cold = rank(variants, [], {})
        self.assertEqual(cold[0]["id"], "a")
        self.assertEqual(cold[0]["predicted"], cold[1]["predicted"])
        for better, winner in (("person", "a"), ("role", "b")):
            counts = empty_state() | dict(
                observations=16, groups={f"{i}/headline/direct": [4, 4] for i in ("own", "other")},
                cues={f"{i}/{c}": [4, 0] if c == better else [0, 4]
                      for i in ("own", "other") for c in ("person", "role")})
            original = deepcopy(counts)
            result = rank(variants, [], counts)
            self.assertEqual(result[0]["id"], winner)
            self.assertAlmostEqual(result[0]["predicted"]["sports_fan"], 25/12 + .4 * (1 + 1 + .5)/9, places=14)
            self.assertEqual(counts, original)

    def test_version_and_impossible_counts_rejected(self):
        valid = empty_state() | dict(observations=1, groups={"own/detail/direct": [1, 0]})
        for invalid in ({"own/detail/direct": [1, 0]}, valid | dict(version="older"),
                        valid | dict(types={"detail/SINGER": [1, 0]}),
                        valid | dict(cues={"own/person": [True, 0]}),
                        valid | dict(observations=3), valid | dict(cues={"own/role": [1, 1]}),
                        valid | dict(types={"headline/entity": [1, 0]}),
                        valid | dict(types={"detail/entity": [-1, 0]})):
            with self.assertRaises(ValueError):
                checked_state(invalid)

    def test_preplay_snapshot_and_resealed_forgery(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            cfg = create_fixture(root)
            out = root / "runs" / "check"
            calls = []
            original = runner._observed_trial

            def play(board, *args):
                if calls:
                    raise InterruptedError
                self.assertTrue(snapshot.called)
                calls.append(board)
                return original(board, *args)

            with patch.object(runner, "profile", wraps=profile) as snapshot, \
                    patch.object(runner, "_observed_trial", play), self.assertRaises(InterruptedError):
                runner.train(cfg, root, out, out / "submission")
            record = runner.read(out / "rounds/1.json")
            evidence = record["content"]["accessibility"]
            self.assertEqual(evidence["version"], RULE)
            self.assertEqual(evidence["before"], profile({}, calls[0]))
            self.assertEqual(len(evidence["before"]), 24)
            self.assertEqual({r["raw"] for r in evidence["before"].values()}, {.5})
            self.assertEqual({r["base"] for r in evidence["before"].values()}, {.65})
            self.assertNotEqual(evidence["after"], evidence["before"])
            for stage, field, value in (("before", "key", "own/role"), ("after", "p", -1)):
                altered = deepcopy(record)
                rows = altered["content"]["accessibility"][stage]
                next(iter(rows.values()))["cue"][field] = value
                altered["digest"] = digest(altered["content"])
                with self.assertRaisesRegex(ValueError, "accessibility"):
                    runner.checkpoint(altered, 1, cfg.training[0], {})
