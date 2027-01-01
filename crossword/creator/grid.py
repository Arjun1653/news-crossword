"""Bounded placement over a sparse board. Validate independently by scanning runs."""
from collections import defaultdict
import random
import re
from ..contracts import Puzzle, Slot, SIZE, WORDS

DIRECTIONS = ((0, 1, "across"), (1, 0, "down"))


def reconstruct(grid, entries):
    if len(grid) != SIZE or any(not re.fullmatch("[A-Z#]{9}", row) for row in grid):
        raise ValueError("invalid board size or alphabet")
    by_word = {entry.answer: entry for entry in entries}
    if len(by_word) != WORDS or len(entries) != WORDS:
        raise ValueError("need eight unique answers")
    cells = {(r, c) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch != "#"}
    todo = [min(cells)] if cells else []
    seen = set()
    while todo:
        r, c = todo.pop()
        if (r, c) in cells and (r, c) not in seen:
            seen.add((r, c))
            todo.extend([(r-1,c), (r+1,c), (r,c-1), (r,c+1)])
    if not cells or seen != cells:
        raise ValueError("disconnected board")
    slots, ordered = [], []
    number = 0
    for r, c in sorted(cells):
        start = False
        for dr, dc, direction in DIRECTIONS:
            if (r-dr, c-dc) in cells or (r+dr, c+dc) not in cells:
                continue
            if not start:
                number += 1
                start = True
            y, x, word = r, c, ""
            while (y, x) in cells:
                word += grid[y][x]
                y, x = y+dr, x+dc
            if len(word) < 3 or word not in by_word:
                raise ValueError(f"unexpected run at {r+1},{c+1}")
            entry = by_word.pop(word)
            ordered.append(entry)
            slots.append(Slot(f"{number}{direction[0].upper()}", direction,
                              r+1, c+1, len(word), entry.clue))
    if by_word:
        raise ValueError("missing listed answer")
    return Puzzle(tuple(grid), tuple(ordered), tuple(slots))


def positions(word, r, c, dr, dc, board):
    end = (r + dr * len(word), c + dc * len(word))
    if (r < 0 or c < 0 or end[0]-dr >= SIZE or end[1]-dc >= SIZE
            or (r-dr, c-dc) in board or end in board):
        return
    fresh = {}
    for i, letter in enumerate(word):
        y, x = r + dr*i, c + dc*i
        if (y, x) in board:
            if board[y, x] != letter:
                return
        elif (y-dc, x-dr) in board or (y+dc, x+dr) in board:
            return
        else:
            fresh[y, x] = letter
    return fresh


def generate(candidates, seed, budget, limit=72):
    """Diversify by restarting with different anchors. Count attempted placements."""
    rng = random.Random(seed)
    index = defaultdict(list)
    for entry in candidates:
        for i, ch in enumerate(entry.answer):
            index[ch].append((entry, i))
    if len({e.article.url for e in candidates}) < WORDS:
        raise ValueError("need candidates from at least eight independent stories")
    puzzles, signatures = [], set()
    attempts = 0

    def search(board, placed, stop):
        nonlocal attempts
        if len(placed) == WORDS:
            grid = tuple("".join(board.get((y, x), "#") for x in range(SIZE)) for y in range(SIZE))
            if grid not in signatures:
                puzzle = reconstruct(grid, placed)
                signatures.add(grid)
                puzzles.append(puzzle)
                return True
            return False
        used = {x.answer for x in placed}
        sources = {x.article.url for x in placed}
        anchors = list(board.items())
        rng.shuffle(anchors)
        for (y, x), letter in anchors:
            # A new crossing must run perpendicular to the existing word.
            horizontal = (y,x-1) in board or (y,x+1) in board
            vertical = (y-1,x) in board or (y+1,x) in board
            if horizontal and vertical:
                continue
            dr, dc = int(horizontal), int(vertical)
            options = list(index[letter])
            rng.shuffle(options)
            options.sort(key=lambda t: abs(len(t[0].answer) - 5) + rng.randrange(4))
            for entry, i in options:
                if attempts >= stop:
                    return False
                if entry.answer in used or entry.article.url in sources:
                    continue
                start = (y if dr else x) - i
                if start < 0 or start + len(entry.answer) > SIZE:
                    continue
                attempts += 1
                fresh = positions(entry.answer, y-dr*i, x-dc*i, dr, dc, board)
                if fresh and search(board | fresh, placed + [entry], stop):
                    return True
        return False

    while attempts < budget and len(puzzles) < limit:
        anchor = rng.choice(candidates)
        dr, dc, _ = rng.choice(DIRECTIONS)
        offset = rng.randrange(SIZE - len(anchor.answer) + 1)
        axis = rng.randrange(SIZE)
        board = positions(anchor.answer, axis*dc+offset*dr, axis*dr+offset*dc, dr, dc, {})
        attempts += 1
        search(board, [anchor], min(budget, attempts + 420))
    if not puzzles:
        raise ValueError(f"No legal grid within {attempts} placements. Expand same-day coverage")
    return puzzles, attempts
