"""Tentative words influence which clue to try, never which squares are confirmed."""
from collections import defaultdict
from itertools import combinations

THRESHOLD = .35
CLOSE = .12
PENCIL_LIMIT = 5


def pencil(options):
    """Keep near competitors, never pad a list with weak guesses."""
    return [c["word"] for c in options[:PENCIL_LIMIT]
            if options[0]["score"] - c["score"] <= CLOSE]


def opportunities(board, moves):
    """How often would the intersection separate a pair of plausible words?

    A neighbour has to be answerable. Its likely letters must include at
    least one plausible value at the intersection. No letter is committed.
    """
    cells = defaultdict(list)
    for slot in board.slots:
        if slot.id in moves and moves[slot.id]["pencil"]:
            for i, cell in enumerate(slot.cells()):
                if board.grid[cell[0]][cell[1]] == ".":
                    cells[cell].append((slot.id, i))
    result = defaultdict(list)
    for pair in cells.values():
        if len(pair) != 2:
            continue
        for (source, i), (target, j) in (pair, pair[::-1]):
            alternatives = moves[target]["pencil"]
            if len(alternatives) < 2:
                continue
            letters = [word[j] for word in alternatives]
            if len(set(letters)) < 2 or not any(word[i] in letters for word in moves[source]["pencil"]):
                continue
            pairs = list(combinations(letters, 2))
            split = sum(a != b for a, b in pairs) / len(pairs)
            result[source].append(dict(target=target, position=j+1, letters=letters,
                                       alternatives=alternatives, separation=split))
    return {key: sorted(values, key=lambda x: x["target"]) for key, values in result.items()}


def select(board, moves):
    """Try reliable entries first. With none left, take the strongest supported risk."""
    if not moves:
        return None
    routes = opportunities(board, moves)
    for move in moves.values():
        move["opportunities"] = routes.get(move["word"], [])
        move["utility"] = max((r["separation"] for r in move["opportunities"]), default=0.)
    confident = [m for m in moves.values()
                 if m["confidence"] >= THRESHOLD and len(m["pencil"]) == 1
                 and m["recall"] != "associated"]
    supported = [m for m in moves.values() if m["pencil"]]
    pool = confident or supported or list(moves.values())

    def order(m):
        return -m["confidence"], int(m["word"][:-1]), m["word"][-1]

    # A safe crossing may break a near tie. At a dead end confidence alone
    # decides which calculated risk to take. Each call commits exactly once.
    def priority(m):
        bonus = CLOSE * m["utility"] if confident else 0.
        return (-(m["confidence"] + bonus), *order(m))

    best = min(pool, key=priority)
    if not supported:
        strategy = "blank"
    elif not confident:
        strategy = "best remaining guess"
        best["reason"] = "no clear entry left, a supported guess costs the same as a blank"
    elif best["utility"]:
        strategy = "seek crossing"
        best["reason"] = "a confirmed letter could distinguish tentative answers"
    else:
        strategy = "clear answer"
    best["strategy"] = strategy
    best["confidence_leader"] = min(moves.values(), key=order)["word"]
    best["deferred"] = []
    for move in sorted(moves.values(), key=order):
        if move is best:
            continue
        reason = move["reason"]
        if len(move["pencil"]) > 1:
            reason = "competing answers"
        elif move["pencil"]:
            reason = "lower priority" if move["confidence"] >= THRESHOLD else "tentative"
        best["deferred"].append(dict(word=move["word"], pattern=move["pattern"],
                                     confidence=move["confidence"], pencil=move["pencil"],
                                     reason=reason))
    return best
