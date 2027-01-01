"""Rank legal boards using only creator-side features and learned counts."""
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
import json
import re
from ..contracts import LIMITS, INTERESTS
from .definitions import SENSES
from .clues import CAP, normal, terms


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def group(entry, persona):
    own = entry.article.topic == persona.removesuffix("_fan")
    headline = entry.answer in terms(entry.article.title)
    return "/".join(["own" if own else "other", "headline" if headline else "detail", entry.style])


def estimate(counts, key):
    successes, failures = counts.get(key, (0, 0))
    return (2 + successes) / (4 + successes + failures)


def distance(score):
    return max(5 - score, 0, score - 6)


def kind(entry):
    clue = entry.clue.lower()
    if "surname" in clue:
        return "surname"
    if "first name" in clue or "given name" in clue:
        return "given"
    if clue.startswith(("film ranked", "film reviewed", "word before", "word after")):
        return "work"
    return None


def variants(boards, candidates):
    """Offer the same layout with different levels of context where available."""
    lookup = {(c.article.url, c.answer, c.style): c for c in candidates}
    result = {}
    # Prefer two footholds per interest. Never fabricate another story to
    # reach the quota on a sparse date, and never consult player scores.
    def breadth(board):
        counts = Counter(e.article.topic for e in board.entries)
        # Limit repeated "first name of" prompts when a more varied
        # alternative offers the same topic coverage.
        names = Counter(k for e in board.entries if (k := kind(e)) in {"given", "surname"})
        repeat = sum(max(0, n - 2) for n in names.values())
        hooks = Counter(hook for e in board.entries for hook in set(
            re.findall(rf"\b{CAP} {CAP}\b", e.article.title)))
        reused = sum(n - 1 for n in hooks.values())
        return sum(min(counts[k], 2) for k in INTERESTS), -reused, -repeat

    for board in boards:
        direct = [lookup.get((e.article.url, e.answer, "direct")) for e in board.entries]
        if None in direct:
            continue
        for mode in ("direct", "indirect", "mixed"):
            entries = tuple(
                lookup.get((e.article.url, e.answer, "indirect"), e)
                if mode == "indirect" or (mode == "mixed" and i % 2 == 0) else e
                for i, e in enumerate(direct)
            )
            words = {e.answer for e in entries}
            if (any(words.intersection(terms(e.clue)) for e in entries)
                    or len({normal(e.clue) for e in entries}) != len(entries)):
                continue
            slots = tuple(replace(s, clue=e.clue) for s, e in zip(board.slots, entries))
            result[digest([board.grid, [(e.article.url, e.clue) for e in entries]])] = (
                replace(board, slots=slots, entries=entries))
    if not result:
        raise ValueError("No board passed the cross-clue disclosure checks")
    best = max(map(breadth, result.values()))
    return {key: board for key, board in result.items() if breadth(board) == best}


def alternatives(entry, candidates):
    """Require a matching topic and a shared named cue or a sense-specific rival."""
    sense = SENSES.get(entry.answer.lower())
    choices = {w.upper() for w in sense.rivals} if sense else set()
    # Shared names alone do not make two things interchangeable. Require
    # the same answer type and length, e.g. two surnames in the same event.
    family = kind(entry)
    if family:
        def cues(c):
            return set(re.findall(r"\b[A-Z][^\W\d_]{2,}\b", c.clue.partition(" ")[2]))
        anchors = cues(entry) - {"The", "First", "Film", "Surname", "Given", "Word"}
        for c in candidates:
            if (len(c.answer) == len(entry.answer) and c.article.topic == entry.article.topic
                    and kind(c) == family and anchors.intersection(cues(c))):
                choices.add(c.answer)
    return {w for w in choices if len(w) == len(entry.answer)
            and w != entry.answer and w not in terms(entry.clue)}


def links(board, candidates, cache=None):
    if cache is None:
        cache = {}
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
            key = (entry.article.url, entry.answer, entry.clue)
            if key not in cache:
                cache[key] = alternatives(entry, candidates)
            options = cache[key]
            eliminated = sum(w[pos] != entry.answer[pos] for w in options)
            edges.append((i, j, eliminated / len(options) if options else 0, len(options)))
    return edges


def rank(boards, candidates, counts):
    records = []
    cache = {}
    for key, board in boards.items():
        edges = links(board, candidates, cache)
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
