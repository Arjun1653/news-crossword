"""Trusted referee. Only a masked board, one memory and public feedback leave it."""
from collections import defaultdict
from dataclasses import replace
import re

from .contracts import LIMITS, Board, Slot
from .player.reader import Memory, remember
from .player.solver import choose


def public_board(puzzle):
    """Construct fresh allowlisted values even if internal records grow more fields."""
    slots = tuple(Slot(s.id, s.direction, s.row, s.col, s.length, s.clue) for s in puzzle.slots)
    return Board(tuple("".join("#" if c == "#" else "." for c in row)
                       for row in puzzle.grid), slots)


def play(puzzle, memory, persona, decide=choose):
    if persona not in LIMITS:
        raise ValueError("unknown persona")
    # An empty tuple is the no-news control used by scripted referee tests.
    if memory == ():
        memory = Memory(persona, ())
    if type(memory) is not Memory or memory.persona != persona:
        raise ValueError("memory belongs to a different reader")
    board = public_board(puzzle)
    secret = {s.id: (s, entry.answer)
              for s, entry in zip(board.slots, puzzle.entries, strict=True)}
    history = defaultdict(list)
    trace, attempts = [], []
    streak = solved = 0
    limit = LIMITS[persona]
    while streak < limit and solved < len(board.slots):
        # Never share mutable referee state or the private decision trace.
        feedback = {key: tuple(item.copy() for item in past) for key, past in history.items()}
        move = decide(board, memory, feedback)
        if move is None:
            break
        if not isinstance(move, dict) or not isinstance(move.get("word"), str):
            raise ValueError("malformed move")
        key, guess = move["word"], move.get("guess")
        if key not in secret:
            raise ValueError("unknown slot")
        slot, answer = secret[key]
        pattern = "".join(board.grid[r][c] for r, c in slot.cells())
        past = history[key]
        if past and (past[-1]["correct"] or len(past) >= 2 or past[-1]["pattern"] == pattern
                     or (guess and guess == past[-1]["guess"])):
            raise ValueError("ineligible retry")
        if type(guess) is not str or (guess and (
                len(guess) != slot.length or not re.fullmatch("[A-Z]+", guess) or
                any(old not in (".", new) for old, new in zip(pattern, guess)))):
            raise ValueError("impossible guess")
        correct = guess == answer
        if correct:
            rows = [list(row) for row in board.grid]
            for (r, c), ch in zip(slot.cells(), guess, strict=True):
                rows[r][c] = ch
            board = replace(board, grid=tuple("".join(row) for row in rows))
            streak = 0
            solved += 1
        else:
            streak += 1
        attempts.append(dict(word=key, guess=guess))
        trace.append(dict(move, pattern=pattern, correct=correct, streak=streak, solved=solved,
                          visible=board.grid))
        past.append(dict(pattern=pattern, guess=guess, correct=correct))
    return dict(persona=persona, attempts=attempts, gave_up=streak == limit,
                words_solved=solved), trace


def sessions(pool):
    articles = tuple(pool)
    return {persona: remember(articles, persona) for persona in LIMITS}


def play_all(puzzle, memories):
    results = [play(puzzle, memories[p], p) for p in LIMITS]
    return [p for p, _ in results], {p["persona"]: trace for p, trace in results}
