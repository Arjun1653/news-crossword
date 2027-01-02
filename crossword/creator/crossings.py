"""Creator-side rivals and directed opportunities, fixed before any play."""
from collections import defaultdict
import re

from .clues import normal, terms
from .definitions import ROLE_RIVALS, SENSES
from .features import answer_type, clue_family


def facts(candidates):
    return [dict(answer=c.answer, clue=c.clue, topic=c.article.topic) for c in candidates]


def _anchors(clue):
    return set(re.findall(r"\b[A-Z][^\W\d_]{2,}\b", clue.partition(" ")[2])) - {
        "The", "First", "Film", "Surname", "Given", "Word"}


def rivals(entry, eligible):
    """Keep the strongest evidence per distinct answer, independent of pool order."""
    family = answer_type(entry)
    options = {}
    wording = normal(entry.clue)
    if family == "ordinary":
        sense = SENSES[entry.answer.lower()]
        reason = "dictionary" if wording == normal(sense.definition) else "related_sense"
        options.update({w.upper(): reason for w in sense.rivals})
    occupations, context = ROLE_RIVALS.get(wording[0] if wording else "", ((), set()))
    details = set(wording[1:]) - {"a", "an", "the", "on", "in", "at", "with"}
    if entry.answer in occupations and family is None and details <= context:
        options.update({w: "dictionary" for w in occupations})
    if family in {"given", "surname", "work"}:
        anchors = _anchors(entry.clue)
        for fact in eligible:
            word = fact["answer"]
            if (len(word) != len(entry.answer) or fact["topic"] != entry.article.topic
                    or not anchors.intersection(_anchors(fact["clue"]))):
                continue
            # Only the clue and answer are needed to recognise a candidate type.
            if clue_family(fact["clue"]) != family:
                continue
            if normal(fact["clue"]) == wording:
                options[word] = "matching_clue"
            else:
                options.setdefault(word, "shared_context")
    disclosed = terms(entry.clue)
    return {w: options[w] for w in sorted(options)
            if len(w) == len(entry.answer) and w != entry.answer and w not in disclosed}


def letter_value(options, pos, letter):
    """Zero-based offset into the original rival set, shared by search and replay."""
    eliminated = [w for w in options if w[pos] != letter]
    return eliminated, len(eliminated) / len(options) if options else None


def opportunities(board, eligible, cache=None):
    """A letter is tested against the original rivals, never solver candidates."""
    if cache is None:
        cache = {}
    bank = {}
    cells = defaultdict(list)
    for slot, entry in zip(board.slots, board.entries, strict=True):
        key = entry.answer, entry.clue, entry.article.topic
        if key not in cache:
            cache[key] = rivals(entry, eligible)
        bank[slot.id] = cache[key]
        for pos, cell in enumerate(slot.cells(), 1):
            cells[cell].append((slot.id, pos, entry.answer[pos-1]))
    edges = []
    for pair in cells.values():
        if len(pair) != 2:
            continue
        for (target, pos, letter), (source, _, _) in (pair, pair[::-1]):
            options = bank[target]
            eliminated, value = letter_value(options, pos-1, letter)
            edges.append(dict(source=source, target=target, position=pos, letter=letter,
                              eliminated=eliminated, value=value))
    return dict(rivals=bank, edges=edges)


def project(edges, base, coefficient):
    """Use the best single incoming edge. Adjusted scores never enter a neighbour."""
    best = {key: dict(h=0., source=None) for key in base}
    for edge in edges:
        row = best[edge["target"]]
        h = (edge["value"] or 0.) * base[edge["source"]]
        if h > row["h"]:
            row.update(h=h, source=edge["source"])
    for key, row in best.items():
        b = base[key]
        row.update(base=b, q=b + coefficient * (1-b) * row["h"])
    return best


def routes(edges, projection):
    """One leading opportunity per reader. Tied openings remain visible."""
    result = {}
    for reader, scores in projection.items():
        high = max(row["base"] for row in scores.values())
        starts = sorted(key for key, row in scores.items() if row["base"] == high)
        row = dict(starts=starts, base=high)
        useful = [e for e in edges if scores[e["target"]]["source"] == e["source"]]
        if useful:
            def gain(edge):
                target = scores[edge["target"]]
                return target["q"] - target["base"]
            edge = max(useful, key=gain)
            row.update(source=edge["source"], target=edge["target"], position=edge["position"],
                       letter=edge["letter"], value=edge["value"], gain=gain(edge),
                       source_base=scores[edge["source"]]["base"],
                       target_base=scores[edge["target"]]["base"])
        else:
            row["missing"] = ("shared_only" if any(e["value"] is not None for e in edges)
                              else "no_known_rival_at_crossings")
        result[reader] = row
    return result
