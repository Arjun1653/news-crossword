"""Choose which one-cue edits to render before ranking any completed puzzle."""
from collections import Counter
from math import fsum
import re

from ..clues import ascii_text, leaks
from ..contracts import LIMITS
from ..learning import accessibility, empty_state
from .clues import CueEdit, normal, terms
from .crossings import facts, rivals
from .features import evidence, warning_pattern


def distance(score):
    return max(5 - score, 0, score - 6)


def conflict(entries):
    """Whole answers, including those split across punctuation or spaces."""
    clues = set()
    words = {e.answer for e in entries}
    for e in entries:
        if leaks(e.answer, e.clue):
            return "leak"
        clue = normal(e.clue)
        if clue in clues:
            return "duplicate_clue"
        clues.add(clue)
        if words.intersection(terms(e.clue)):
            return "cross_clue"
        text = ascii_text(re.sub(r"[^\w]", " ", e.clue)).upper()
        for other in entries:
            if other.answer == e.answer:
                continue
            pattern = r"(?<![A-Z])" + r"[^A-Z]*".join(other.answer) + r"(?![A-Z])"
            if re.search(pattern, text):
                return "cross_clue"
    return None


def forecast(totals):
    gaps = [distance(totals[p]) for p in LIMITS]
    return dict(projected=totals, worst=round(max(gaps), 12), total=round(fsum(gaps), 12))


def effect(totals, delta):
    projected = {p: totals[p] + delta[p] for p in LIMITS}
    gaps = {p: round(distance(projected[p]) - distance(totals[p]), 12) for p in LIMITS}
    return dict(change=delta, distance_change=gaps,
                closer=[p for p in LIMITS if gaps[p] < 0],
                farther=[p for p in LIMITS if gaps[p] > 0], **forecast(projected))


def verify_rendering(trace, layouts, neutral, kept):
    """Reconcile recorded cue deletions, reader effects and render slots without play."""
    for pair in trace["pairs"]:
        cue = pair["removed"]
        edit = CueEdit(cue["kind"], cue["value"], cue["span"],
                       tuple(c["value"] for c in pair["retained"]))
        if edit.shorten(pair["direct"]) != pair["indirect"]:
            raise ValueError("inconsistent cue deletion")
    decisions = trace["decisions"]
    if set(decisions) != layouts:
        raise ValueError("missing layout decisions")
    attempts = 0
    proposed = {}
    for layout, plan in decisions.items():
        if "rejected" in plan:
            attempts += 1
            continue
        parent = plan["parent"]
        totals = parent["projected"]
        if plan["neutral"] != (layout in neutral) or not forecast(totals).items() <= parent.items():
            raise ValueError("inconsistent wording parent")
        choices = [parent]
        for row in plan["edits"]:
            if not (0 <= row["pair"] < len(trace["pairs"]) and set(row["change"]) == set(LIMITS)
                    and effect(totals, row["change"]).items() <= row.items()):
                raise ValueError("inconsistent cue effect")
            if "skipped" not in row:
                choices.append(row)
        if len(choices) > 3 or sorted(r["order"] for r in choices) != list(range(1, len(choices)+1)):
            raise ValueError("inconsistent render order")
        attempts += len(choices)
        proposed.update((row["candidate"], layout) for row in choices)
    if attempts != trace["attempts"] or not kept.items() <= proposed.items():
        raise ValueError("rendered candidates do not reconcile")


class Wording:
    def __init__(self, candidates, pairs, state):
        self.state = state
        self.cold = empty_state()
        self.scores = {}
        self.eligible = facts(candidates)
        self.pairs = {}
        self.evidence = []
        self.rejected = Counter()
        lookup = {(c.article.url, c.answer, c.style): c for c in candidates}
        for key, entry in sorted(lookup.items()):
            if entry.style != "indirect":
                continue
            fact = key[:2]
            pair = pairs.get(fact)
            if (pair is None or pair.indirect != entry
                    or pair.direct != lookup.get((*fact, "direct"))):
                self.rejected["unverified_edit"] += 1
                continue
            try:
                evidence = pair.evidence()
            except ValueError as error:
                self.rejected[str(error)] += 1
                continue
            self.pairs[fact] = (len(self.evidence), pair)
            self.evidence.append(evidence)

    def score(self, entry, neutral):
        key = entry, neutral
        if key not in self.scores:
            state = self.cold if neutral else self.state
            contested = bool(rivals(entry, self.eligible))
            self.scores[key] = {p: accessibility(state, evidence(entry, p, contested))["base"]
                                for p in LIMITS}
        return self.scores[key]

    def plan(self, direct, neutral):
        """Always reserve the original. Compare each edit to this same parent."""
        base = [self.score(e, neutral) for e in direct]
        totals = {p: fsum(row[p] for row in base) for p in LIMITS}
        parent = forecast(totals)
        edits, choices = [], []
        for i, entry in enumerate(direct):
            match = self.pairs.get((entry.article.url, entry.answer))
            if not match:
                continue
            index, pair = match
            short = pair.indirect
            values = self.score(short, neutral)
            delta = {p: values[p] - base[i][p] for p in LIMITS}
            warnings = {} if neutral else {
                pattern: self.state["warnings"][pattern]
                for pattern in (warning_pattern(entry), warning_pattern(short))
                if pattern in self.state["warnings"]}
            row = dict(pair=index, slot_index=i, warnings=warnings, **effect(totals, delta))
            edits.append(row)
            if warnings:
                # Removing context cannot resolve an existing ambiguity warning.
                row["skipped"] = "retain_context"
                continue
            entries = direct[:i] + (short,) + direct[i+1:]
            reason = conflict(entries)
            if reason:
                row["skipped"] = reason
                continue
            choices.append((row, entries))

        def priority(option):
            row = option[0]
            return row["worst"], row["total"], row.get("slot_index", -1)

        choices.sort(key=priority)
        for row, _ in choices[2:]:
            row["skipped"] = "render_limit"
        selected = sorted([(parent, direct), *choices[:2]], key=priority)
        return selected, dict(neutral=neutral, parent=parent, edits=edits)
