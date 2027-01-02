"""Rank legal boards using only creator-side features and learned counts."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from math import fsum
import json
import re
from ..contracts import LIMITS, INTERESTS
from ..learning import accessibility, checked_state
from ..recovery import summary
from .crossings import facts, opportunities, project, rivals
from .clues import CAP
from .features import features, kind
from .wording import Wording, conflict, distance, forecast


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def layout_id(board):
    return digest([board.grid, [e.article.url for e in board.entries]])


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


def candidate_id(board):
    return digest([board.grid, [(e.article.url, e.clue) for e in board.entries]])


def variants(boards, candidates, audit=None, *, state=None, pairs=None, neutral=()):
    """Offer the same layout with different levels of context where available."""
    lookup = {(c.article.url, c.answer, c.style): c for c in candidates}
    result = {}
    rejected = Counter()
    wording = Wording(candidates, pairs or {}, checked_state({} if state is None else state))
    decisions = {}
    attempts = 0
    for board in boards:
        layout = layout_id(board)
        direct = tuple(lookup.get((e.article.url, e.answer, "direct")) for e in board.entries)
        reason = "missing_direct" if None in direct else conflict(direct)
        if reason:
            decisions[layout] = dict(rejected=reason)
            attempts += 1
            rejected[reason] += 1
            continue
        choices, decisions[layout] = wording.plan(direct, layout in neutral)
        for edit in decisions[layout]["edits"]:
            edit["slot"] = board.slots[edit["slot_index"]].id
        for order, (row, entries) in enumerate(choices, 1):
            attempts += 1
            slots = tuple(replace(s, clue=e.clue) for s, e in zip(board.slots, entries))
            variant = replace(board, slots=slots, entries=entries)
            key = candidate_id(variant)
            row.update(order=order, candidate=key)
            if key in result:
                rejected["duplicate"] += 1
                continue
            result[key] = variant
    if not result:
        raise ValueError("No board passed the cross-clue disclosure checks")
    best = max(map(breadth, result.values()))
    kept = {key: board for key, board in result.items() if breadth(board) == best}
    if audit is not None:
        rejected["editorial"] = len(result) - len(kept)
        audit.update(attempts=attempts, unused=3*len(boards)-attempts, rejected=dict(rejected),
                     kept=len(kept), pairs=wording.evidence, decisions=decisions,
                     rejected_edits=dict(wording.rejected))
    return kept


def alternatives(entry, candidates):
    """Expose the same rival set for the editorial proof."""
    return set(rivals(entry, facts(candidates)))


def totals(projection):
    return {reader: fsum(row["q"] for row in scores.values())
            for reader, scores in projection.items()}


def objective(predicted, coverage, information, sources, key):
    # Match the search precision. Never quantize individual reader forecasts
    # before measuring distances or add rounded per-reader gaps.
    gaps = forecast(predicted)
    return (gaps["worst"], gaps["total"], -coverage, -round(information, 12), -sources, key)


def rank(boards, candidates, counts):
    records = []
    cache = {}
    current = checked_state(counts)
    coefficient = summary(current["retries"])["coefficient"]
    eligible = facts(candidates)
    bases = {}

    def score_entry(entry, persona):
        key = (entry.answer, entry.clue, entry.article.title, entry.article.topic, entry.style, persona)
        if key not in bases:
            bases[key] = accessibility(current, features(entry, persona))["base"]
        return bases[key]

    for key, board in boards.items():
        edges = opportunities(board, eligible, cache)["edges"]
        projection = {}
        for persona in LIMITS:
            base = {s.id: score_entry(e, persona)
                    for s, e in zip(board.slots, board.entries, strict=True)}
            projection[persona] = project(edges, base, coefficient)
        predicted = totals(projection)
        coverage = len(set(INTERESTS) & {e.article.topic for e in board.entries})
        information = fsum(e["value"] or 0 for e in edges)
        sources = len({e.article.url for e in board.entries})
        score = objective(predicted, coverage, information, sources, key)
        records.append(dict(id=key, score=score, predicted=predicted, edges=edges,
                            distances={p: distance(v) for p, v in predicted.items()}))
    return sorted(records, key=lambda rec: rec["score"])
