"""Controlled reader, decision and referee experiments on invented examples."""
from dataclasses import asdict, replace
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from crossword.contracts import Article, Board, Candidate, Puzzle, Slot, LIMITS, TOPICS
from crossword.game import play, play_all, public_board, sessions
from crossword.player.reader import FullStory, read, remember, view
from crossword.player.solver import choose, confidence, suggest
from crossword.player_audit import run
from crossword.player_probe import probe
from crossword.validation import validate
from test_runner import create_fixture


def story(topic, body, title="Local event brings crowds"):
    return Article(title, "https://news.fixture.org/hidden-secret", "2010-01-01T10:00:00Z",
                   topic, body)


def miniature():
    # Two entries suffice to isolate a post-miss retry. This is not a submission board.
    a = story("other", "No relevant information")
    clues = ("Performer on a stage tour", "Familiar melody")
    slots = (Slot("1A", "across", 1, 1, 6, clues[0]), Slot("1D", "down", 1, 1, 4, clues[1]))
    entries = tuple(Candidate(w, clue, "direct", a, "") for w, clue in zip(("SINGER", "SONG"), clues))
    return Puzzle(("SINGER", "O#####", "N#####", "G#####"), entries, slots)


class AccessTests(TestCase):
    def test_forbidden_fields_are_never_read(self):
        class Trap:
            title = "Cup draws record audience"
            topic = "other"

            def __getattr__(self, key):
                raise AssertionError(f"read forbidden field {key}")

        for persona in LIMITS:
            self.assertEqual(set(asdict(view([Trap()], persona)[0])), {"title", "id"})
            self.assertTrue(remember([Trap()], persona).facts)
        with self.assertRaises(TypeError):
            read([story("sports", "Raw body")])
        with self.assertRaises(ValueError):
            view([], "other_fan")

    def test_every_topic_positive_and_negative_controls(self):
        for topic in TOPICS:
            original = story(topic, "Mira Verran announced the result.")
            altered = replace(original, body="Nora Verran announced the result.")
            for person in LIMITS:
                memories = [remember([a], person) for a in (original, altered)]
                answers = [[c["word"] for c in suggest("First name of Verran", "....", m)[1]]
                           for m in memories]
                if person == topic + "_fan":
                    self.assertEqual(answers, [["MIRA"], ["NORA"]])
                    self.assertTrue(isinstance(view([original], person)[0], FullStory))
                else:
                    self.assertEqual(memories[0], memories[1])
                    self.assertEqual(answers, [[], []])
                    self.assertFalse(hasattr(view([original], person)[0], "body"))

    def test_visible_headline_is_shared_even_for_other(self):
        a = story("other", "Nora Verran won instead.", "Mira Verran wins a prize")
        for persona in LIMITS:
            m = remember([a], persona)
            choices = suggest("Verran’s given name", "....", m)[1]
            self.assertEqual([c["word"] for c in choices], ["MIRA"])
            self.assertEqual(choices[0]["sentence"], 0)

    def test_no_accidental_cross_session_routing(self):
        pool = [story("sports", "Mira Verran won the race.")]
        memories = sessions(pool)
        with self.assertRaisesRegex(ValueError, "different reader"):
            play(miniature(), memories["sports_fan"], "current_affairs_fan")
        with self.assertRaises(ValueError):
            play(miniature(), memories["sports_fan"].facts, "sports_fan")
        self.assertFalse(remember([], "sports_fan").facts)

    def test_input_order_and_hidden_metadata_do_not_move_the_player(self):
        pool = [story(TOPICS[i % 4], f"Rider Nuna reported result {i}.",
                      f"Festival round {i} opens") for i in range(12)]
        expected = sessions(pool)
        for seed in range(8):
            random.Random(seed).shuffle(pool)
            renamed = (replace(a, url=str(i), published_at="redacted") for i, a in enumerate(pool))
            observed = sessions(renamed)
            self.assertEqual(observed, expected)
            self.assertEqual(play_all(miniature(), expected), play_all(miniature(), observed))

    def test_reader_and_solver_run_offline(self):
        a = story("sports", "Mira Verran was at the venue.")
        with (patch("builtins.open", side_effect=AssertionError("file read")),
              patch("pathlib.Path.open", side_effect=AssertionError("file read")),
              patch("socket.socket", side_effect=AssertionError("network call"))):
            memories = sessions([a])
            play_all(miniature(), memories)
            self.assertEqual(suggest("First name of Verran", "....", memories["sports_fan"])
                             [1][0]["word"], "MIRA")

    def test_discarded_caption_and_hidden_url(self):
        a = story("sports", "Photograph: Mira Verran celebrates.\nNo guest is identified.",
                  "Festival announces new events")
        a = replace(a, url="https://news.fixture.org/Mira-Verran")
        for m in sessions([a]).values():
            self.assertNotIn("mira", repr(m))
            self.assertFalse(suggest("First name of Verran", "....", m)[1])

    def test_blind_to_answers_and_creator_fields(self):
        p = miniature()
        changed = replace(p, grid=tuple("".join("X" if c != "#" else "#" for c in row)
                                        for row in p.grid),
                          entries=tuple(replace(e, answer="X"*len(e.answer), style="secret",
                                                article=story("sports", "private")) for e in p.entries))
        inputs = []
        def inspect(board, memory, feedback):
            inputs.append((asdict(board), asdict(memory), feedback))
            return None
        for puzzle in (p, changed):
            play(puzzle, (), "sports_fan", inspect)
        self.assertEqual(inputs[0], inputs[1])
        self.assertEqual(set(inputs[0][0]), {"slots", "grid"})
        self.assertFalse(any(term in str(inputs) for term in ("SINGER", "private", "secret", "SONG")))


class BehaviourTests(TestCase):
    def test_named_relation_beats_a_nearby_unrelated_person(self):
        a = story("entertainment", "Fred Anders praised June Walker at the festival.")
        m = remember([a], "entertainment_fan")
        choices = suggest("First name of Walker", "....", m)[1]
        self.assertEqual([c["word"] for c in choices], ["JUNE"])
        self.assertEqual(choices[0]["association"], ("june", "walker"))
        self.assertFalse(suggest("First name of Missing", "....", m)[1])
        self.assertFalse(suggest("First name of Missing (Walker)", "....", m)[1])
        self.assertEqual(suggest("First name of Walker (Anders)", "....", m)[1][0]["word"], "JUNE")
        self.assertFalse(suggest("First name of Walker", "F...", m)[1])

    def test_single_generic_cue_and_false_story_are_insufficient(self):
        m = remember([story("sports", "Harris played in a match for the club.")], "sports_fan")
        self.assertFalse(suggest("Unknown match", "......", m)[1])
        self.assertFalse(suggest("Surname of a stage performer", "......", m)[1])
        self.assertFalse(suggest("Player in Madrid match", "H.....", m)[1])

    def test_confirmed_word_is_transcription_not_knowledge(self):
        value, options = suggest("Unknown place", "ZEPHYR", ())
        self.assertEqual((value, options[0]["source"]), (1, "crossings"))
        self.assertFalse(suggest("Unknown place", "ZEPH.R", ())[1])
        self.assertFalse(suggest("Unknown place", "ZEPHYR", (), ["ZEPHYR"])[1])

    def test_use_discriminating_crossing_before_committing(self):
        result, trace = play(miniature(), (), "sports_fan")
        self.assertEqual([e["guess"] for e in trace], ["SONG", "SINGER"])
        self.assertEqual(trace[0]["strategy"], "seek crossing")
        self.assertEqual(trace[0]["opportunities"][0]["alternatives"], ["DANCER", "SINGER"])
        self.assertEqual(trace[0]["confidence_leader"], "1A")
        self.assertEqual(trace[1]["pattern"], "S.....")
        self.assertEqual(result["words_solved"], 2)

    def test_real_solver_makes_a_mistake_and_corrects_it(self):
        # The crossing itself is doubtful. With no clear move, the highest
        # confidence is the tie between two performers.
        p = miniature()
        second = replace(p.slots[1], clue="Familiar childhood melody")
        p = replace(p, slots=(p.slots[0], second))
        result, trace = play(p, (), "sports_fan")
        self.assertEqual([e["guess"] for e in trace], ["DANCER", "SONG", "SINGER"])
        self.assertEqual(trace[0]["visible"], public_board(p).grid)
        self.assertEqual(trace[2]["pattern"], "S.....")
        self.assertNotIn("DANCER", [x["word"] for x in trace[2]["candidates"]])
        self.assertEqual([e["streak"] for e in trace], [1, 0, 0])
        self.assertEqual(result["words_solved"], 2)
        self.assertFalse(result["gave_up"])
        self.assertEqual(len(trace[0]["deferred"]), 1)

    def test_referee_validates_without_leaking_feedback(self):
        p = miniature()
        for bad in ({"word": "7D", "guess": "SONG"}, {"word": "1A", "guess": "short"},
                    {"word": "1A", "guess": "DANC3R"}, {"word": "1A", "guess": 10}):
            with self.assertRaises(ValueError):
                play(p, (), "sports_fan", lambda *_: bad)
        def cheat(board, memory, past):
            if not past:
                return dict(word="1D", guess="SONG")
            self.assertEqual(set(past["1D"][0]), {"pattern", "correct", "guess"})
            past["1D"][0]["correct"] = False
            return dict(word="1A", guess="DANCER")
        with self.assertRaisesRegex(ValueError, "impossible guess"):
            play(p, (), "sports_fan", cheat)

    def test_retry_cannot_repeat_or_continue_indefinitely(self):
        p = miniature()
        # Even if the previous rejection fits a new crossing, it cannot reappear.
        scripted = iter([dict(word="1A", guess="SILVER"), dict(word="1D", guess="SONG"),
                         dict(word="1A", guess="SILVER")])
        with self.assertRaisesRegex(ValueError, "ineligible retry"):
            play(p, (), "sports_fan", lambda *_: next(scripted, None))
        history = {"1A": [{"correct": False, "pattern": "......", "guess": "DANCER"},
                          {"correct": False, "pattern": "S.....", "guess": "SILVER"}]}
        b = Board(("S....R",), (p.slots[0],))
        self.assertIsNone(choose(b, (), history))

    def test_tie_break_is_independent_of_slot_order(self):
        b = public_board(miniature())
        same = tuple(replace(s, clue="Mystery") for s in b.slots)
        for slots in (same, same[::-1]):
            move = choose(Board(b.grid, slots), (), {})
            self.assertEqual((move["word"], move["guess"]), ("1A", ""))
        self.assertAlmostEqual(confidence(.7, .5), .575)

    def test_offline_controls(self):
        rows, crossing = probe()
        self.assertEqual(rows[0][1:], ("MIRA -> NORA", "blank -> blank", "blank -> blank"))
        self.assertEqual(rows[-1][1:], ("MIRA",) * 3)
        self.assertEqual(crossing[0][1], crossing[1][1])
        self.assertEqual(crossing[-1][1], "SINGER")

    def test_full_audit_is_development_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = create_fixture(root)
            for d in (*cfg.training, *cfg.evaluation):
                (root / f"{d}.json").unlink()
            out = root / "results"
            run(cfg, root, out)
            validate(json.loads((out / "puzzle.json").read_text()))
            reports = json.loads((out / "trace.json").read_text())
            self.assertEqual(set(reports), set(LIMITS))
            self.assertTrue(all(r["hidden_swap_identical"] for r in reports.values()))
            self.assertFalse((out / "improvement.jsonl").exists())
            self.assertTrue((out / "review.html").is_file())
