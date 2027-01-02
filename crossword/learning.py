"""Only submitted attempts and the creator's own entries can change the state."""
from copy import deepcopy

from .contracts import LIMITS
from .creator.features import KEYS, WARNING_PATTERNS, features
from .observations import Session
from . import recovery


RULE = "accessibility-v3"
WEIGHT = 4  # parent strength and low-support reporting threshold
ANCHORS = dict(headline=.90, entity=.65, own_detail=.80, other_detail=.20, unknown=.50)


def anchor(tags):
    """Exposure is a prior for a query, never a recorded success or a reader lookup."""
    if tags.answer_type is None:
        return ANCHORS["unknown"]
    interest, exposure, _ = tags.group.split("/")
    if exposure == "detail":
        return ANCHORS[interest + "_detail"]
    return ANCHORS["entity" if tags.answer_type == "headline/entity" else "headline"]


def empty_state():
    return dict(version=RULE, observations=0, groups={}, types={}, cues={},
                retries={key: [0, 0] for key in recovery.GROUPS}, warnings={})


def checked_state(counts):
    """Only {} denotes a cold start. Never reinterpret an older run's flat counts."""
    if counts == {}:
        return empty_state()
    if (not isinstance(counts, dict) or counts.get("version") != RULE
            or counts.keys() != empty_state().keys()):
        raise ValueError("incompatible learning rule")
    for table, keys in (KEYS | {"retries": set(recovery.GROUPS)}).items():
        if not isinstance(counts[table], dict) or not counts[table].keys() <= keys:
            raise ValueError("unknown learning category")
        for pair in counts[table].values():
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(type(n) is not int or n < 0 for n in pair)):
                raise ValueError("invalid outcome counts")
    if (type(counts["observations"]) is not int
            or counts["observations"] != sum(map(sum, counts["groups"].values()))):
        raise ValueError("observation total differs from parent counts")
    if (set(counts["retries"]) != set(recovery.GROUPS)
            or any(sum(row[i] for row in counts["retries"].values())
                   > sum(row[i] for row in counts["groups"].values()) for i in (0, 1))):
        raise ValueError("invalid retry counts")
    warnings = counts["warnings"]
    if (not isinstance(warnings, dict) or not warnings.keys() <= WARNING_PATTERNS
            or any(type(n) is not int or n < 1 for n in warnings.values())
            or 2 * sum(warnings.values()) > counts["observations"]):
        raise ValueError("invalid ambiguity counts")
    for table, axis in (("types", 1), ("cues", 0)):
        # Even with unsupported tags, neither projection can invent successes
        # or failures in any headline exposure or interest bucket.
        for bucket in {key.split("/")[0] for key in counts[table]}:
            for outcome in (0, 1):
                available = sum(pair[outcome] for key, pair in counts["groups"].items()
                                if key.split("/")[axis] == bucket)
                used = sum(pair[outcome] for key, pair in counts[table].items()
                           if key.split("/")[0] == bucket)
                if used > available:
                    raise ValueError("child counts exceed available outcomes")
    return counts


def estimate(groups, key):
    successes, failures = groups.get(key, (0, 0))
    return (2 + successes) / (4 + successes + failures)


def accessibility(counts, tags):
    """Report all three views. A shared child shrinks to this query's own parent."""
    parent = estimate(counts["groups"], tags.group)

    def view(table, key, is_parent=False):
        hits, misses = counts[table].get(key, (0, 0))
        n = hits + misses
        p = parent if is_parent or not n else (hits + WEIGHT * parent) / (n + WEIGHT)
        support = ("unsupported" if key is None else "unseen" if not n
                   else "sparse" if n < WEIGHT else "observed")
        return dict(key=key, counts=[hits, misses], p=p, support=support)

    group = view("groups", tags.group, True)
    family = view("types", tags.answer_type)
    cue = view("cues", tags.cue)
    base = (parent if family["p"] == cue["p"] == parent
            else (parent + family["p"] + cue["p"]) / 3)
    # Recenter just the prior still present in the three views. Each child
    # inherits only 4/(4+n_child) of the parent. Preserve the raw estimates.
    def remaining(view):
        return WEIGHT / (WEIGHT + sum(view["counts"]))

    share = remaining(group) * (1 + remaining(family) + remaining(cue)) / 3
    start = anchor(tags)
    return dict(group=group, answer_type=family, cue=cue, raw=base,
                anchor=start, prior_share=share, base=base + (start - .5) * share)


def profile(counts, board):
    """Record estimates for the selected board only, including unsupported tags."""
    current = checked_state(counts)
    return {f"{name}/{slot.id}": accessibility(current, features(entry, name))
            for name in LIMITS
            for slot, entry in zip(board.slots, board.entries, strict=True)}


def update(before, board, sessions: tuple[Session, ...], plan):
    """Consume the verified final outcome per reader and word, never individual misses."""
    entries = {s.id: e for s, e in zip(board.slots, board.entries, strict=True)}
    if (type(sessions) is not tuple or any(type(s) is not Session for s in sessions)
            or tuple(s.persona for s in sessions) != tuple(LIMITS)
            or any(tuple(w.word for w in s.words) != tuple(entries) for s in sessions)):
        raise ValueError("expected one verified session per reader on the same slots")
    before = checked_state(before)
    after = deepcopy(before)
    grouped = {}
    readers = {}
    for session in sessions:
        name = session.persona
        readers[name] = session.summary()
        for word in sorted(session.words, key=lambda w: w.word):
            if word.solved is None:
                continue
            key = word.word
            tags = features(entries[key], name)
            outcome = int(not word.solved)
            after["observations"] += 1
            for table, label in (("groups", tags.group), ("types", tags.answer_type),
                                 ("cues", tags.cue)):
                if label is not None:
                    after[table].setdefault(label, [0, 0])[outcome] += 1
            grouped.setdefault(tags.group, [[], []])[outcome].append(f"{name}/{key}")
    changes = []
    for key, (hits, misses) in sorted(grouped.items()):
        old, new = estimate(before["groups"], key), estimate(after["groups"], key)
        direction = "higher" if new > old else "lower" if new < old else "unchanged"
        changes.append(dict(group=key, successes=hits, failures=misses,
                            previous_counts=before["groups"].get(key, [0, 0]),
                            new_counts=after["groups"][key],
                            previous_p=old, new_p=new,
                            effect=f"{direction} parent estimate for matching entries"))
    report = recovery.measure(board, sessions, plan)
    recovery.accumulate(after, report)
    report.update(before=recovery.summary(before["retries"]),
                  after=recovery.summary(after["retries"]))
    return after, readers, changes, report


def contributions(number, board, sessions, report):
    """Index only attempted words. Turn references resolve to public plays in earlier rounds."""
    retries = {(r["reader"], r["word"]): r["category"] for r in report["retries"]}
    return [dict(round=number, reader=s.persona, word=w.word, turns=list(w.turns),
                 success=w.solved, retry=retries.get((s.persona, w.word)),
                 **features(e, s.persona)._asdict())
            for s in sessions for w, e in zip(s.words, board.entries, strict=True)
            if w.solved is not None]
