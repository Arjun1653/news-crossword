"""Rank legal boards using only creator-side features and learned counts."""
from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
import json
from ..clues import tokens
from ..contracts import LIMITS, INTERESTS
from .clues import COMMON, STOP


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def group(entry, persona):
    own = entry.article.topic == persona.removesuffix("_fan")
    headline = entry.answer.lower() in tokens(entry.article.title)
    return "/".join(["own" if own else "other", "headline" if headline else "detail", entry.style])


def estimate(counts, key):
    successes, failures = counts.get(key, (0, 0))
    return (2 + successes) / (4 + successes + failures)


def distance(score):
    return max(5 - score, 0, score - 6)


def variants(boards, candidates):
    """Offer the same layout with different levels of context where available."""
    lookup = {(c.article.url, c.answer, c.style): c for c in candidates}
    result = {}
    for board in boards:
        for mode in (None, "direct", "indirect"):
            entries = tuple(lookup.get((e.article.url, e.answer, mode), e) for e in board.entries)
            slots = tuple(replace(s, clue=e.clue) for s, e in zip(board.slots, entries))
            result[digest([board.grid, [(e.article.url, e.clue) for e in entries]])] = (
                replace(board, slots=slots, entries=entries))
    return result


def alternatives(entry, candidates):
    """Use same-topic terms with matching length and shared context, plus common nouns."""
    cues = set(tokens(entry.clue)) - STOP
    choices = {c.answer for c in candidates
               if c.article.topic == entry.article.topic and len(c.answer) == len(entry.answer)
               and (cues & set(tokens(c.evidence)))}
    if entry.answer.lower() in COMMON:
        choices.update(w.upper() for w in COMMON if len(w) == len(entry.answer))
    return choices - {entry.answer}


def links(board, candidates):
    cells = defaultdict(list)
    for i, slot in enumerate(board.slots):
        for pos, cell in enumerate(slot.cells()):
            cells[cell].append((i, pos))
    edges = []
    for pair in cells.values():
        if len(pair) != 2:
            continue
        for (i, pos), (j, _) in (pair, pair[::-1]):
            entry = board.entries[i]
            options = alternatives(entry, candidates)
            eliminated = sum(w[pos] != entry.answer[pos] for w in options)
            edges.append((i, j, eliminated / len(options) if options else 0, len(options)))
    return edges


def rank(boards, candidates, counts):
    records = []
    for key, board in boards.items():
        edges = links(board, candidates)
        predicted = {}
        for persona in LIMITS:
            base = [estimate(counts, group(e, persona)) for e in board.entries]
            help_score = [0.] * len(base)
            for i, j, value, _ in edges:
                help_score[i] = max(help_score[i], value * base[j])
            predicted[persona] = round(sum(p + .25*(1-p)*h for p, h in zip(base, help_score)), 6)
        gaps = [distance(x) for x in predicted.values()]
        coverage = len(set(INTERESTS) & {e.article.topic for e in board.entries})
        score = (max(gaps), sum(gaps), -coverage, -sum(v for _, _, v, _ in edges),
                 -len({e.article.url for e in board.entries}), key)
        records.append(dict(id=key, score=score, predicted=predicted, edges=edges))
    return sorted(records, key=lambda rec: rec["score"])
