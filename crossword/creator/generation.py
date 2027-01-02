"""Allocate a fixed search budget before selection or play."""
from math import fsum

from ..contracts import LIMITS, WORDS
from ..learning import accessibility, checked_state
from .features import answer_type, features
from .grid import fact_bank, place
from .select import digest, distance, layout_id, variants
from .wording import verify_rendering


LAYOUT_LIMIT = 72
RESERVE_DIVISOR = 4


def allocation(seed, budget):
    """Keep any indivisible remainder in guided search. Never transfer unused attempts."""
    if type(seed) is not int or type(budget) is not int or budget < 1:
        raise ValueError("expected integer seed and positive placement budget")
    reserve = budget // RESERVE_DIVISOR
    neutral_limit = LAYOUT_LIMIT // RESERVE_DIVISOR
    return dict(guided=dict(seed=seed, budget=budget-reserve, limit=LAYOUT_LIMIT-neutral_limit),
                neutral=dict(seed=f"{seed}/neutral", budget=reserve, limit=neutral_limit))


class Guidance:
    """Forecast a partial board using only eligible facts and previous outcomes."""

    def __init__(self, entries, state):
        self.entries = entries
        self.base = [{reader: accessibility(state, features(e, reader))["base"]
                      for reader in LIMITS} for e in entries]
        self.opening = [None] * len(entries)
        self.uniform = all(row == self.base[0] for row in self.base)

    def __call__(self, chosen, unavailable, missing):
        # Equal estimates cannot break ties. Preserve the seeded order.
        if self.uniform and len(chosen) > 1:
            return ()
        slots = WORDS - len(chosen)
        remaining = []
        if slots:
            remaining = [i for i, e in enumerate(self.entries) if i not in unavailable
                         and (slots > len(missing) or e.article.topic in missing)]
        if len(remaining) < slots:
            # No completion is possible even before testing geometry.
            return (float("inf"), float("inf"))
        projected = {}
        for reader in LIMITS:
            fixed = fsum(self.base[i][reader] for i in chosen)
            mean = fsum(self.base[i][reader] for i in remaining) / len(remaining) if slots else 0.
            projected[reader] = fixed + slots * mean
        gaps = [distance(value) for value in projected.values()]
        key = round(max(gaps), 12), round(sum(gaps), 12)
        if len(chosen) == 1:
            self.opening[chosen[0]] = dict(projected=projected, eligible=len(remaining),
                                           worst=key[0], total=key[1])
        return key


def construct(candidates, seed, budget, counts, *, pairs=None):
    """Build one pool. No selector, referee or reader is involved."""
    state = checked_state(counts)
    settings_by_name = allocation(seed, budget)
    try:
        entries = fact_bank(candidates)
    except ValueError as exc:
        raise ValueError(f"Fact bank failed before search (0/{budget} placements). {exc}") from exc
    guide = Guidance(entries, state)
    layouts, arms = {}, {}
    for name, settings in settings_by_name.items():
        boards, trace = place(entries, **settings, guide=guide if name == "guided" else None)
        ids = []
        for board in boards:
            key = layout_id(board)
            layouts.setdefault(key, board)
            ids.append(key)
        arms[name] = trace | dict(seed=settings["seed"], layout_ids=ids)
    used = sum(a["attempts"] for a in arms.values())
    if not layouts:
        raise ValueError(f"No legal grid within {used}/{budget} placements. Expand same-day coverage")
    rendering = {}
    try:
        boards = variants(list(layouts.values()), candidates, rendering, state=state, pairs=pairs,
                          neutral=set(arms["neutral"]["layout_ids"]))
    except ValueError as exc:
        raise ValueError(f"Clue rendering failed after {used}/{budget} placements. {exc}") from exc
    bank = [dict(answer=e.answer, url=e.article.url, topic=e.article.topic,
                 family=answer_type(e), base=guide.base[i], opening=guide.opening[i])
            for i, e in enumerate(entries)]
    trace = dict(state=digest(state), bank=bank, arms=arms, seed=seed, budget=budget, unused=budget-used,
                 layout_duplicates=sum(a["layouts"] for a in arms.values()) - len(layouts),
                 rendering=rendering, candidate_layouts={k: layout_id(b) for k, b in boards.items()})
    search = dict(placements=used, layouts=len(layouts), candidates=len(boards),
                  pool_digest=digest(sorted(boards)), search_exhausted=used == budget,
                  generation=trace)
    verify_search(search, counts, boards)
    return boards, search


def _verify_arm(name, arm, settings, facts):
    n, size = arm["attempts"], arm["layouts"]
    counts = arm["attempts_by_fact"]
    if not (arm["seed"] == settings["seed"] and arm["budget"] == settings["budget"]
            and 0 <= n <= arm["budget"] and n + arm["unused"] == arm["budget"]
            and arm["exhausted"] is (n == arm["budget"])
            and arm["layout_limit"] == settings["limit"] and 0 <= size <= settings["limit"]
            and (arm["exhausted"] or size == settings["limit"])
            and len(counts) == facts and all(type(v) is int and v >= 0 for v in counts)
            and sum(counts) == n and min(arm["blocked"], arm["backtracked"]) >= 0
            and arm["blocked"] + arm["backtracked"] + size*WORDS == n):
        raise ValueError(f"{name} search budget mismatch")
    if not (size == len(arm["paths"]) == len(set(arm["layout_ids"])) == len(arm["layout_ids"])
            and all(len(set(path)) == len(path) == WORDS for path in arm["paths"])
            and all(0 <= i < facts and counts[i] for path in arm["paths"] for i in path)):
        raise ValueError(f"{name} layout paths do not reconcile")


def verify_search(search, counts, candidate_ids, config=None):
    """Reconcile a saved allocation without generating or playing another pool."""
    trace = search["generation"]
    seed, budget = trace["seed"], trace["budget"]
    if config and (seed, budget) != (config.seed, config.search_budget):
        raise ValueError("search differs from configured allocation")
    if trace["state"] != digest(checked_state(counts)) or set(trace["arms"]) != {"guided", "neutral"}:
        raise ValueError("wrong generation state or search allocations")
    used = produced = 0
    ids = set()
    for name, settings in allocation(seed, budget).items():
        arm = trace["arms"][name]
        _verify_arm(name, arm, settings, len(trace["bank"]))
        used += arm["attempts"]
        produced += arm["layouts"]
        ids.update(arm["layout_ids"])
    rendered = trace["rendering"]
    kept = trace["candidate_layouts"]
    if not (search["placements"] == used and used + trace["unused"] == budget
            and search["search_exhausted"] is (used == budget)
            and search["layouts"] == len(ids) == produced - trace["layout_duplicates"]
            and all(type(v) is int and v >= 0 for v in rendered["rejected"].values())
            and rendered["attempts"] + rendered["unused"] == 3*len(ids)
            and rendered["attempts"] == len(kept) + sum(rendered["rejected"].values())
            and set(kept.values()) <= ids and sorted(kept) == sorted(candidate_ids)
            and len(kept) == rendered["kept"] == search["candidates"]
            and search["pool_digest"] == digest(sorted(kept))):
        raise ValueError("generation pool does not reconcile")
    verify_rendering(rendered, ids, set(trace["arms"]["neutral"]["layout_ids"]), kept)
