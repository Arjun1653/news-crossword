"""Only submitted attempts and the creator's own entries can change the state."""
from .creator.select import estimate, group


def update(before, board, plays):
    entries = {s.id: e for s, e in zip(board.slots, board.entries, strict=True)}
    after = {key: list(pair) for key, pair in before.items()}
    observations = {}
    readers = {}
    for play in plays:
        name = play["persona"]
        attempted, solved = set(), set()
        for move in play["attempts"]:
            key = move["word"]
            attempted.add(key)
            if entries[key].answer == move["guess"]:
                solved.add(key)
        readers[name] = dict(solved=len(solved), misses=len(play["attempts"])-len(solved),
                             quit=play["gave_up"], unattempted=len(entries)-len(attempted))
        for key in sorted(attempted):
            feature = group(entries[key], name)
            outcome = int(key not in solved)
            after.setdefault(feature, [0, 0])[outcome] += 1
            observations.setdefault(feature, [[], []])[outcome].append(f"{name}/{key}")
    changes = []
    for key, (hits, misses) in sorted(observations.items()):
        old, new = estimate(before, key), estimate(after, key)
        direction = "higher" if new > old else "lower" if new < old else "unchanged"
        changes.append(dict(group=key, successes=hits, failures=misses,
                            previous_counts=before.get(key, [0, 0]), new_counts=after[key],
                            previous_p=old, new_p=new,
                            effect=f"{direction} predicted solve rate for matching entries"))
    return after, readers, changes


def explain(records, reference):
    winner, old = records[0], reference[0]
    runner = records[1] if len(records) > 1 else None
    reason = "only legal option"
    if runner:
        fields = ["worst reader distance", "total distance", "interest coverage",
                  "informative crossings", "source diversity", "stable ID"]
        reason = next(f for f, a, b in zip(fields, winner["score"], runner["score"])
                      if a != b)
    return dict(selected=winner["id"], initial_choice=old["id"],
                changed=winner["id"] != old["id"], reason=reason,
                prediction=winner["predicted"], initial_prediction=old["predicted"],
                runner_up=runner["id"] if runner else None,
                original_choice_rescored=next(r["score"] for r in records if r["id"] == old["id"]))
