"""Only submitted attempts and the creator's own entries can change the state."""
from .contracts import LIMITS
from .creator.select import estimate, group
from .observations import Session


def update(before, board, sessions: tuple[Session, ...]):
    """Consume the verified final outcome per reader and word, never individual misses."""
    entries = {s.id: e for s, e in zip(board.slots, board.entries, strict=True)}
    if (type(sessions) is not tuple or any(type(s) is not Session for s in sessions)
            or tuple(s.persona for s in sessions) != tuple(LIMITS)
            or any(tuple(w.word for w in s.words) != tuple(entries) for s in sessions)):
        raise ValueError("expected one verified session per reader on the same slots")
    after = {key: list(pair) for key, pair in before.items()}
    grouped = {}
    readers = {}
    for session in sessions:
        name = session.persona
        readers[name] = session.summary()
        for word in sorted(session.words, key=lambda w: w.word):
            if word.solved is None:
                continue
            key = word.word
            feature = group(entries[key], name)
            outcome = int(not word.solved)
            after.setdefault(feature, [0, 0])[outcome] += 1
            grouped.setdefault(feature, [[], []])[outcome].append(f"{name}/{key}")
    changes = []
    for key, (hits, misses) in sorted(grouped.items()):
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
