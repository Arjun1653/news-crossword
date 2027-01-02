"""Bounded placement over a sparse board. Validate independently by scanning runs."""
from collections import Counter, defaultdict
from hashlib import sha256
import random
import re
from .clues import terms
from ..contracts import INTERESTS, Puzzle, Slot, SIZE, WORDS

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


def positions(word, r, c, dr, dc, board, movable=False):
    end = (r + dr * len(word), c + dc * len(word))
    if ((not movable and (r < 0 or c < 0 or end[0]-dr >= SIZE or end[1]-dc >= SIZE))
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


def fact_bank(candidates):
    """One stable index per source and answer, regardless of wording count."""
    unique = {}
    for entry in sorted(candidates, key=lambda e: (e.article.url, e.answer, e.style, e.clue)):
        if not re.fullmatch("[A-Z]{3,9}", entry.answer):
            raise ValueError("invalid candidate answer")
        unique.setdefault((entry.article.url, entry.answer), entry)
    entries = list(unique.values())
    if len({e.article.url for e in entries}) < WORDS or len({e.answer for e in entries}) < WORDS:
        raise ValueError("need eight distinct answers from eight independent stories")
    return entries


def generate(candidates, seed, budget, limit=72):
    """The standalone, seeded layout search used by the structural tests."""
    boards, trace = place(fact_bank(candidates), seed, budget, limit)
    if not boards:
        raise ValueError(f"No legal grid within {trace['attempts']} placements. Expand same-day coverage")
    return boards, trace["attempts"]


def place(entries, seed, budget, limit, guide=None):
    """Search one allocation on movable coordinates. A second allocation may still succeed."""
    rng = random.Random(seed)
    index = defaultdict(list)
    for n, entry in enumerate(entries):
        for i, ch in enumerate(entry.answer):
            index[ch].append((n, i))
    # Keep style choices out of the sampling distribution. Enforce global
    # conflicts again on each rendered variant because the wording may change.
    clues = [terms(e.clue) for e in entries]
    conflicts = [{j for j, other in enumerate(entries) if (
        e.answer.removesuffix("S") == other.answer.removesuffix("S") or e.article.url == other.article.url
        or e.answer in clues[j] or other.answer in clues[i]
        or e.clue.casefold() == other.clue.casefold())} for i, e in enumerate(entries)]
    required = set(INTERESTS) & {e.article.topic for e in entries}
    puzzles, signatures = [], set()
    attempted = [0] * len(entries)
    attempts = blocked = duplicates = 0
    sequence = sha256()
    paths, opening, starts = [], [], []

    def charge(n, r, c, dr, dc, depth):
        nonlocal attempts
        attempts += 1
        attempted[n] += 1
        sequence.update(f"{depth},{n},{r},{c},{dr},{dc}\n".encode())

    def priority(placed, used, missing, n):
        if guide is None:
            return ()
        return guide(placed + [n], used | conflicts[n], missing - {entries[n].article.topic})

    def search(board, placed, used, bounds, stop):
        nonlocal blocked, duplicates
        top, left, bottom, right = bounds
        if len(placed) == WORDS:
            dy = (SIZE - 1 - bottom + top) // 2 - top
            dx = (SIZE - 1 - right + left) // 2 - left
            grid = tuple("".join(board.get((y-dy, x-dx), "#") for x in range(SIZE))
                         for y in range(SIZE))
            # The same fill can be supported by different news stories.
            signature = grid, tuple(sorted(placed))
            if signature not in signatures:
                puzzles.append(reconstruct(grid, [entries[i] for i in placed]))
                paths.append(placed)
                signatures.add(signature)
                return True
            duplicates += 1
            return False
        counts = Counter(entries[i].article.topic for i in placed)
        missing = required - counts.keys()
        priorities = {}
        anchors = list(board.items())
        rng.shuffle(anchors)
        for (y, x), letter in anchors:
            horizontal = (y,x-1) in board or (y,x+1) in board
            vertical = (y-1,x) in board or (y+1,x) in board
            if horizontal and vertical:
                continue
            dr, dc = int(horizontal), int(vertical)
            options = []
            if attempts >= stop:
                return False
            for n, i in index[letter]:
                if n in used:
                    continue
                entry = entries[n]
                needed = entry.article.topic in missing
                if not needed and len(missing) == WORDS - len(placed):
                    continue
                r, c = y-dr*i, x-dc*i
                last = len(entry.answer)-1
                lo, le = min(top, r), min(left, c)
                hi, ri = max(bottom, r+dr*last), max(right, c+dc*last)
                if hi-lo >= SIZE or ri-le >= SIZE:
                    continue
                deficit = max(0, 2 - counts[entry.article.topic]) if entry.article.topic in required else 0
                if n not in priorities:
                    priorities[n] = priority(placed, used, missing, n)
                tie = rng.random() + .13 * last - .29 * deficit
                options.append((priorities[n], tie, n, r, c, (lo, le, hi, ri)))
            for _, _, n, r, c, span in sorted(options):
                if attempts >= stop:
                    return False
                charge(n, r, c, dr, dc, len(placed))
                entry = entries[n]
                fresh = positions(entry.answer, r, c, dr, dc, board, movable=True)
                if not fresh:
                    blocked += 1
                elif search(board | fresh, placed + [n], used | conflicts[n], span, stop):
                    return True
        return False

    order = []
    first = [priority([], set(), required, i) for i in range(len(entries))]
    while attempts < budget and len(puzzles) < limit:
        if not order:
            order = list(range(len(entries)))
            rng.shuffle(order)
            order.sort(key=first.__getitem__, reverse=True)
            if not opening:
                opening = list(reversed(order))
        n = order.pop()
        starts.append(n)
        anchor = entries[n]
        dr, dc, _ = rng.choice(DIRECTIONS)
        charge(n, 0, 0, dr, dc, 0)
        board = positions(anchor.answer, 0, 0, dr, dc, {})
        last = len(anchor.answer) - 1
        search(board, [n], conflicts[n], (0, 0, last*dr, last*dc), min(budget, attempts+240))
    return puzzles, dict(budget=budget, attempts=attempts, unused=budget-attempts,
                         exhausted=attempts == budget, layout_limit=limit, layouts=len(puzzles),
                         opening=opening, starts=starts, attempts_by_fact=attempted,
                         blocked=blocked, backtracked=attempts-blocked-WORDS*len(paths),
                         duplicate_layouts=duplicates, paths=paths,
                         placement_digest=sequence.hexdigest())
