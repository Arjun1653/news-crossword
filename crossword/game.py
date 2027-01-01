"""Only this referee compares guesses with the hidden solution."""
from collections import defaultdict
from dataclasses import replace
from .contracts import LIMITS
from .player.reader import read, view
from .player.solver import choose


def play(puzzle, memory, persona, decide=choose):
    board = puzzle.masked()
    secret = {s.id: (s, entry.answer)
              for s, entry in zip(puzzle.slots, puzzle.entries, strict=True)}
    history = defaultdict(list)
    trace, attempts = [], []
    streak = solved = 0
    limit = LIMITS[persona]
    while streak < limit and solved < len(board.slots):
        move = decide(board, memory, dict(history))
        if move is None:
            break
        key, guess = move["word"], move["guess"]
        slot, answer = secret[key]
        pattern = "".join(board.grid[r][c] for r, c in slot.cells())
        past = history[key]
        if past and (past[-1]["correct"] or len(past) >= 2 or past[-1]["pattern"] == pattern):
            raise ValueError("ineligible retry")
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
        event = dict(move, pattern=pattern, correct=correct, streak=streak, solved=solved,
                     visible=board.grid)
        trace.append(event)
        history[key].append(event)
    return dict(persona=persona, attempts=attempts, gave_up=streak == limit,
                words_solved=solved), trace


def sessions(pool):
    return {p: read(view(pool, p)) for p in LIMITS}


def play_all(puzzle, memories):
    results = [play(puzzle, memories[p], p) for p in LIMITS]
    return [p for p, _ in results], {p["persona"]: trace for p, trace in results}
