"""Paired comparisons and a separate, equally date-weighted candidate census."""
from random import Random
from statistics import mean

from .contracts import LIMITS
from .creator.select import digest, distance


ARMS = {"initial": ("A", "C"), "learned": ("B", "D")}
CONTRASTS = ("B-A", "D-C", "C-A", "D-B", "D-A")
RATES = ("all_in_band", "two_or_more", "above_six", "below_five", "any_quit")


def summary(rows):
    if not rows:
        raise ValueError("no results")
    gaps = [distance(r["words_solved"]) for r in rows]
    return dict(hits=gaps.count(0), total=len(rows), mean_distance=mean(gaps),
                worst_distance=max(gaps), quits=sum(r["gave_up"] for r in rows),
                unattempted=sum(8-len({a["word"] for a in r["attempts"]}) for r in rows),
                by_reader={p: mean(distance(r["words_solved"]) for r in rows if r["persona"] == p)
                           for p in LIMITS if any(r["persona"] == p for r in rows)})


def compare(days):
    """Each day's four choices have already been scored on fresh sessions."""
    totals = {}
    outcomes = {}
    for arm in "ABCD":
        rows = []
        outcomes[arm] = {}
        dates = {}
        for date, choices in days.items():
            plays = choices[arm]["plays"]
            if sorted(p["persona"] for p in plays) != sorted(LIMITS):
                raise ValueError("expected exactly one result per reader")
            dates[date] = summary(plays)
            for p in plays:
                name = p["persona"]
                outcomes[arm][date, name] = p
                rows.append(p)
        totals[arm] = summary(rows) | dict(dates=dates, perfect_dates=sum(
            row["hits"] == len(LIMITS) for row in dates.values()))

    contrasts = {}
    for key in CONTRASTS:
        new, old = key.split("-")
        pairs = []
        for (date, name), after in outcomes[new].items():
            before = outcomes[old][date, name]
            a, b = before["words_solved"], after["words_solved"]
            gain = distance(a) - distance(b)
            pairs.append(dict(date=date, persona=name, initial=a, learned=b,
                              outcome="closer" if gain > 0 else "further" if gain < 0 else "same",
                              quit_change=int(after["gave_up"]) - int(before["gave_up"])))
        same = [date for date, c in days.items() if c[new]["visible"] == c[old]["visible"]]
        contrasts[key] = dict(pairs=pairs, same_boards=same, **{
            field: totals[new][field] - totals[old][field]
            for field in ("hits", "mean_distance", "quits", "unattempted", "perfect_dates")})
    return dict(results=days, totals=totals, contrasts=contrasts, primary="D-A",
                pairs=contrasts["D-A"]["pairs"])


def visible(board):
    # Ignore article identity and entry order. Include position, answer and exact clue.
    words = sorted((s.row, s.col, s.direction, e.answer, e.clue)
                   for s, e in zip(board.slots, board.entries, strict=True))
    return digest([board.grid, words])


def samples(pools, seed, cap=None):
    """Use every distinct board by default. A capped design must match sizes."""
    if cap is not None and (type(cap) is not int or cap < 1):
        raise ValueError("expected a positive sample cap")
    ids = {}
    for name in ARMS:
        pool = pools[name]
        unique = {}
        for key in sorted(pool):
            unique.setdefault(visible(pool[key]), key)
        if not unique:
            raise ValueError("empty diagnostic pool")
        sets = {tuple(sorted(e.answer for e in b.entries)) for b in pool.values()}
        ids[name] = dict(valid=len(pool), unique=len(unique), answer_sets=len(sets),
                         ids=sorted(unique.values()))
    if cap is not None:
        size = min(cap, *(row["unique"] for row in ids.values()))
        for name, row in ids.items():
            row["ids"] = sorted(Random(f"{seed}/{name}").sample(row["ids"], size))
    return ids


def flags(plays):
    hits = sum(5 <= p["words_solved"] <= 6 for p in plays)
    return dict(all_in_band=hits == 3, two_or_more=hits >= 2,
                above_six=any(p["words_solved"] > 6 for p in plays),
                below_five=any(p["words_solved"] < 5 for p in plays),
                any_quit=any(p["gave_up"] for p in plays))


def audit_summary(days):
    """Diagnostic plays are not additional final dates."""
    rates = {}
    for date, pools in days.items():
        row = {}
        for name in ARMS:
            entries = pools[name]
            if not entries:
                raise ValueError("no audited candidates")
            row[name] = dict(n=len(entries), **{
                key: mean(item[key] for item in entries.values()) for key in RATES})
        row["difference"] = {k: row["learned"][k] - row["initial"][k] for k in RATES}
        rates[date] = row
    return dict(dates=rates, mean_by_date={
        name: {k: mean(r[name][k] for r in rates.values()) for k in RATES}
        for name in (*ARMS, "difference")})
