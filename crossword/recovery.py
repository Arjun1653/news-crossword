"""Compare observable retries with pre-play rivals. Timing cannot establish causation."""
from collections import defaultdict

from .creator.features import warning_pattern
from .contracts import LIMITS


GROUPS = ("distinguishing", "shared", "unknown")


def summary(retries):
    rates = {}
    for category in GROUPS:
        recovered, failed = retries[category]
        n = recovered + failed
        rates[category] = dict(recovered=recovered, failed=failed, retries=n,
                               rate=recovered / n if n else None)
    helpful = rates["distinguishing"]
    a = .5 * (2 + helpful["recovered"]) / (4 + helpful["retries"])
    return dict(groups=rates, coefficient=a)


def _category(options, eliminated):
    if not options:
        return "unknown"
    return "distinguishing" if eliminated else "shared"


def _warnings(board, wrong, bank):
    entries = {s.id: e for s, e in zip(board.slots, board.entries, strict=True)}
    warnings = []
    for (word, guess), readers in sorted(wrong.items()):
        if len(readers) < 2:
            continue
        entry = entries[word]
        evidence = bank[word].get(guess)
        pattern = warning_pattern(entry)
        same_length = len(guess) == len(entry.answer)
        warnings.append(dict(word=word, guess=guess, turns=dict(readers),
                             length_matches=same_length,
                             evidence=evidence or "no_supported_rival",
                             plausible=same_length and evidence in ("dictionary", "matching_clue"),
                             pattern=pattern, action="review identifying context"))
    return warnings


def compare_route(session, route):
    """Report chronology only. A visible letter cannot establish the reason for a guess."""
    first = session.attempts[0].word
    row = dict(first=first, among_top_starts=first in route["starts"],
               stop=session.stop, quit_limit=LIMITS[session.persona])
    if "missing" in route:
        return row | dict(status=route["missing"])
    source, target = route["source"], route["target"]
    crossing = next((c for c in session.crossings if c.source_word == source
                     and c.word == target), None)
    moves = [a for a in session.attempts if a.word == target]
    row.update(source=source, target=target, target_turns=[a.turn for a in moves],
               source_turns=[a.turn for a in session.attempts if a.word == source])
    if crossing is None:
        solved = any(a.outcome == "correct" for a in moves)
        return row | dict(status="target_already_solved" if solved else "source_unsolved")
    if (crossing.position, crossing.letter) != (route["position"], route["letter"]):
        raise ValueError("route differs from visible crossing")
    row.update(visible_after=crossing.source_turn, position=crossing.position, letter=crossing.letter)
    attempt = next((a for a in moves if crossing in a.new_letters), None)
    if attempt is None:
        return row | dict(status="visible_unused")
    return row | dict(status="retry" if attempt.previous_turn else "first_attempt",
                      turn=attempt.turn, pattern=attempt.pattern, outcome=attempt.outcome)


def measure(board, sessions, plan):
    """Count only a second submission. Unused letters remain visible for inspection."""
    bank = plan["rivals"]
    edges = {(e["source"], e["target"]): e for e in plan["edges"]}
    wrong = defaultdict(dict)
    retries, letters = [], []
    for session in sessions:
        for crossing in session.crossings:
            edge = edges[crossing.source_word, crossing.word]
            if (edge["position"], edge["letter"]) != (crossing.position, crossing.letter):
                raise ValueError("observed crossing differs from pre-play edge")
            letters.append(dict(reader=session.persona, turn=crossing.source_turn,
                                source=crossing.source_word, target=crossing.word,
                                category=_category(bank[crossing.word], edge["eliminated"])))
        for attempt in session.attempts:
            if attempt.outcome == "wrong" and attempt.guess:
                wrong[attempt.word, attempt.guess][session.persona] = attempt.turn
            if attempt.previous_turn is None:
                continue
            eliminated = {w for c in attempt.new_letters
                          for w in edges[c.source_word, c.word]["eliminated"]}
            retries.append(dict(reader=session.persona, word=attempt.word,
                                missed=attempt.previous_turn, retried=attempt.turn,
                                source_turns=[c.source_turn for c in attempt.new_letters],
                                eliminated=sorted(eliminated),
                                category=_category(bank[attempt.word], eliminated),
                                recovered=attempt.outcome == "correct"))
    report = dict(letters=letters, retries=retries, warnings=_warnings(board, wrong, bank))
    if "routes" in plan:
        report["routes"] = {s.persona: compare_route(s, plan["routes"][s.persona]) for s in sessions}
    return report


def accumulate(after, report):
    for retry in report["retries"]:
        after["retries"][retry["category"]][int(not retry["recovered"])] += 1
    # One caution per slot even if several alternatives are ever flagged.
    for _, pattern in sorted({(w["word"], w["pattern"]) for w in report["warnings"]}):
        after["warnings"][pattern] = after["warnings"].get(pattern, 0) + 1


def log_entry(report):
    """Keep the guesses and rival lists in the private checkpoint."""
    warnings = [{k: value for k, value in w.items() if k != "guess"}
                for w in report["warnings"]]
    return dict(before=report["before"], after=report["after"], warnings=warnings,
                retries=[{k: v for k, v in r.items() if k != "eliminated"}
                         for r in report["retries"]])
