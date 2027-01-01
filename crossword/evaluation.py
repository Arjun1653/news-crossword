from statistics import mean
from .contracts import LIMITS
from .creator.select import distance


def summary(rows):
    if not rows:
        raise ValueError("no results")
    gaps = [distance(r["words_solved"]) for r in rows]
    return dict(hits=gaps.count(0), total=len(rows), mean_distance=mean(gaps),
                worst_distance=max(gaps), quits=sum(r["gave_up"] for r in rows),
                unattempted=sum(8-len({a["word"] for a in r["attempts"]}) for r in rows),
                by_reader={p: mean(distance(r["words_solved"]) for r in rows if r["persona"] == p)
                           for p in LIMITS if any(r["persona"] == p for r in rows)})


def compare(pairs):
    results = []
    for date, old, new in pairs:
        for name in LIMITS:
            a, b = (next(r["words_solved"] for r in version if r["persona"] == name)
                    for version in (old, new))
            gain = distance(a) - distance(b)
            results.append(dict(date=date, persona=name, initial=a, learned=b,
                                outcome="closer" if gain > 0 else "further" if gain < 0 else "same"))
    return dict(pairs=results, initial=summary([p for _, group, _ in pairs for p in group]),
                learned=summary([p for _, _, group in pairs for p in group]))
