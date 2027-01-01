"""Replay public submissions against the creator's board. No player imports."""
from dataclasses import dataclass
import re
from typing import Literal

from .contracts import LIMITS


@dataclass(frozen=True, slots=True)
class Crossing:
    """One newly confirmed letter in another slot. Turns and positions start at one."""
    source_turn: int
    source_word: str
    word: str
    position: int
    letter: str


@dataclass(frozen=True, slots=True)
class Attempt:
    turn: int
    word: str
    guess: str
    pattern: str  # immediately before submitting
    previous_turn: int | None
    new_letters: tuple[Crossing, ...]  # since last attempt, or since opening
    outcome: Literal["correct", "wrong", "blank"]
    streak: int  # after submitting
    solved: int


@dataclass(frozen=True, slots=True)
class WordOutcome:
    word: str
    turns: tuple[int, ...]
    solved: bool | None  # None means never submitted, even if crossings exposed letters


@dataclass(frozen=True, slots=True)
class Session:
    persona: str
    attempts: tuple[Attempt, ...]
    crossings: tuple[Crossing, ...]  # includes opportunities never taken
    words: tuple[WordOutcome, ...]
    stop: Literal["solved", "quit", "exhausted"]

    def summary(self):
        return dict(solved=sum(w.solved is True for w in self.words),
                    misses=sum(a.outcome != "correct" for a in self.attempts),
                    quit=self.stop == "quit",
                    unattempted=sum(w.solved is None for w in self.words))


def observe(board, plays):
    """Check all three sessions on a structurally validated Puzzle before counting any."""
    if type(plays) is not list or len(plays) != len(LIMITS):
        raise ValueError("reader mismatch")
    by_reader = {}
    for play in plays:
        if (type(play) is not dict or set(play) != {"persona", "attempts", "words_solved", "gave_up"}
                or type(play["attempts"]) is not list):
            raise ValueError("expected only public play fields")
        name = play["persona"]
        if type(name) is not str or name not in LIMITS or name in by_reader:
            raise ValueError("reader mismatch")
        by_reader[name] = play

    cells = {slot.id: tuple(slot.cells()) for slot in board.slots}
    answers = {slot.id: entry.answer
               for slot, entry in zip(board.slots, board.entries, strict=True)}
    return tuple(_session(by_reader[name], cells, answers) for name in LIMITS)


def _session(play, cells, answers):
    persona = play["persona"]
    limit = LIMITS[persona]
    history = {key: [] for key in cells}
    events, crossings = [], []
    visible = {}
    solved = set()
    streak = 0

    def since(key, previous):
        return tuple(c for c in crossings if c.word == key and c.source_turn > previous)

    for turn, move in enumerate(play["attempts"], 1):
        if (type(move) is not dict or set(move) != {"word", "guess"}
                or type(move["word"]) is not str or type(move["guess"]) is not str):
            raise ValueError("expected only public attempt fields")
        key, guess = move["word"], move["guess"]
        if key not in cells or key in solved or streak >= limit:
            raise ValueError(f"ineligible play at {persona} turn {turn}")
        pattern = "".join(visible.get(cell, ".") for cell in cells[key])
        if guess and (len(guess) != len(pattern) or not re.fullmatch("[A-Z]+", guess)
                      or any(a not in (".", b) for a, b in zip(pattern, guess))):
            raise ValueError(f"impossible guess at {persona} turn {turn}")
        past = history[key]
        previous = past[-1] if past else None
        new = since(key, previous or 0)
        if past and (len(past) >= 2 or not new or (guess and guess == events[previous-1].guess)):
            raise ValueError(f"ineligible retry at {persona} turn {turn}")

        if guess == answers[key]:
            outcome = "correct"
            streak = 0
            solved.add(key)
            # Publish only previously empty intersections. A second correct
            # answer through the same square cannot supply another new letter.
            fresh = {cell: ch for cell, ch in zip(cells[key], guess, strict=True)
                     if cell not in visible}
            visible.update(fresh)
            for other, positions in cells.items():
                if other not in solved:
                    crossings.extend(Crossing(turn, key, other, i, fresh[cell])
                                     for i, cell in enumerate(positions, 1) if cell in fresh)
        else:
            outcome = "wrong" if guess else "blank"
            streak += 1
        past.append(turn)
        events.append(Attempt(turn, key, guess, pattern, previous, new, outcome, streak, len(solved)))

    quit_now = streak == limit
    if (type(play["words_solved"]) is not int or play["words_solved"] != len(solved)
            or play["gave_up"] is not quit_now):
        raise ValueError(f"incorrect result for {persona}")
    if not quit_now:
        for key, past in history.items():
            if not past or (key not in solved and len(past) == 1 and since(key, past[0])):
                raise ValueError(f"player stopped early at {persona} with {key} available")
    words = tuple(WordOutcome(key, tuple(past), key in solved if past else None)
                  for key, past in history.items())
    stop = "quit" if quit_now else "solved" if len(solved) == len(cells) else "exhausted"
    return Session(persona, tuple(events), tuple(crossings), words, stop)
