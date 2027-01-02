"""Pre-play score distributions and competing cues, independent of solver state."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from math import fsum, prod

from .features import identifiers


@lru_cache(maxsize=32)
def _stops(size, limit):
    """Conditional on k eventual solves, place those successes in random order."""
    table = []
    for k in range(size + 1):
        band = quits = total = 0
        for hits in combinations(range(size), k):
            solved = streak = 0
            for i in range(size):
                if i in hits:
                    solved += 1
                    streak = 0
                else:
                    streak += 1
                    if streak == limit:
                        quits += 1
                        break
            band += 5 <= solved <= 6
            total += 1
        table.append((band / total, quits / total))
    return table


def distribution(values, limit):
    """Independent slot probabilities, one outcome per word. A quit can still hit."""
    values = tuple(values)
    mass = [1.]
    for q in sorted(values):
        if not 0 <= q <= 1:
            raise ValueError("invalid accessibility")
        mass.append(0.)
        for k in range(len(mass)-1, 0, -1):
            mass[k] = mass[k]*(1-q) + mass[k-1]*q
        mass[0] *= 1-q
    stops = _stops(len(mass)-1, limit)
    return dict(band=fsum(p * row[0] for p, row in zip(mass, stops, strict=True)),
                quit=fsum(p * row[1] for p, row in zip(mass, stops, strict=True)),
                variance=fsum(q * (1-q) for q in values))


class Competition:
    """Other eligible same-length answers sharing a named or numeric clue anchor."""
    def __init__(self, candidates):
        self.by_anchor = defaultdict(set)
        for entry in candidates:
            for tag in identifiers(entry.clue):
                self.by_anchor[len(entry.answer), tag].add(entry.answer)

    def pressure(self, board, edges, projection):
        # A crossing helps only if its source is accessible AND its letter
        # distinguishes the rival. Count each distinct spelling once per slot.
        incoming = defaultdict(list)
        for edge in edges:
            incoming[edge["target"]].append(edge)
        residual = {}
        for slot, entry in zip(board.slots, board.entries, strict=True):
            words = set()
            for tag in identifiers(entry.clue):
                words.update(self.by_anchor.get((len(entry.answer), tag), ()))
            words.discard(entry.answer)
            def remaining(word):
                sources = [e["source"] for e in incoming[slot.id] if word[e["position"]-1] != e["letter"]]
                return max(prod(1 - row[s]["base"] for s in sources) for row in projection.values())
            if words:
                residual[slot.id] = dict(count=len(words), unresolved=fsum(map(remaining, sorted(words))))
        return residual
