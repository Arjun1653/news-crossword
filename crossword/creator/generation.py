"""Allocate a fixed search budget before selection or play."""
from math import fsum

from ..contracts import Article, Candidate, LIMITS, WORDS
from ..learning import accessibility, checked_state
from ..recovery import summary
from .crossings import facts, letter_value, opportunities, project, rivals, routes
from .features import answer_type, evidence
from .grid import DIVERSITY_PERIOD, fact_bank, place, reconstruct, replay_layout, verify_steps
from .select import breadth, candidate_id, digest, distance, layout_id, variants
from .wording import conflict, verify_rendering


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

    def __init__(self, entries, state, eligible=None):
        self.entries = entries
        self.base = []
        self.opening = [None] * len(entries)
        self.coefficient = summary(state["retries"])["coefficient"]
        self.eligible = facts(entries) if eligible is None else eligible
        self.values = []
        for entry in entries:
            options = rivals(entry, self.eligible)
            self.base.append({p: accessibility(state, evidence(entry, p, bool(options)))["base"]
                              for p in LIMITS})
            self.values.append([letter_value(options, i, ch)[1]
                                for i, ch in enumerate(entry.answer)])
        self.uniform = all(row == self.base[0] for row in self.base)
        self.informative = any(any(row) for row in self.values)

    def __call__(self, chosen, unavailable, missing):
        # Equal estimates cannot break ties. Preserve the seeded order.
        if self.uniform and len(chosen) > 1:
            return ()
        projected = self.forecast(chosen, unavailable, missing)
        return self.priority(projected)

    @staticmethod
    def priority(projected):
        if projected is None:
            return (float("inf"), float("inf"))
        gaps = [distance(value) for value in projected.values()]
        return round(max(gaps), 12), round(fsum(gaps), 12)

    def forecast(self, chosen, unavailable, missing):
        slots = WORDS - len(chosen)
        remaining = []
        if slots:
            remaining = [i for i, e in enumerate(self.entries) if i not in unavailable
                         and (slots > len(missing) or e.article.topic in missing)]
        if len(remaining) < slots:
            # No completion is possible even before testing geometry.
            return None
        projected = {}
        for reader in LIMITS:
            fixed = fsum(self.base[i][reader] for i in chosen)
            mean = fsum(self.base[i][reader] for i in remaining) / len(remaining) if slots else 0.
            projected[reader] = fixed + slots * mean
        if len(chosen) == 1:
            key = self.priority(projected)
            self.opening[chosen[0]] = dict(projected=projected, eligible=len(remaining),
                                           worst=key[0], total=key[1])
        return projected

    def placement(self, forecast, best, edges):
        """Score both directions of every new crossing. Never propagate an assisted score."""
        updated = best.copy()
        for source, target, offset in edges:
            value = self.values[target][offset]
            if not value:
                continue
            prior = updated.get(target, {})
            updated[target] = {
                p: max(prior.get(p, 0.), self.coefficient * (1-self.base[target][p])
                       * value * self.base[source][p]) for p in LIMITS}
        totals = None if forecast is None else {
            p: forecast[p] + fsum(row[p] for row in updated.values()) for p in LIMITS}
        return self.priority(totals), updated


def layout_routes(board, eligible, bases, coefficient, neutral):
    edges = opportunities(board, eligible)["edges"]
    projection = {}
    for p in LIMITS:
        base = {s.id: .5 if neutral else bases[e][p]
                for s, e in zip(board.slots, board.entries, strict=True)}
        projection[p] = project(edges, base, .25 if neutral else coefficient)
    return routes(edges, projection)


def construct(candidates, seed, budget, counts, *, pairs=None):
    """Build one pool. No selector, referee or reader is involved."""
    state = checked_state(counts)
    settings_by_name = allocation(seed, budget)
    try:
        entries = fact_bank(candidates)
    except ValueError as exc:
        raise ValueError(f"Fact bank failed before search (0/{budget} placements). {exc}") from exc
    guide = Guidance(entries, state, facts(candidates))
    bases = dict(zip(entries, guide.base))
    layouts, arms = {}, {}
    for name, settings in settings_by_name.items():
        boards, trace = place(entries, **settings, guide=guide if name == "guided" else None)
        ids = []
        for board in boards:
            key = layout_id(board)
            layouts.setdefault(key, board)
            ids.append(key)
        plans = [layout_routes(b, guide.eligible, bases, guide.coefficient, name == "neutral")
                 for b in boards]
        arms[name] = trace | dict(seed=settings["seed"], layout_ids=ids, routes=plans)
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
                 coefficient=guide.coefficient, letter_values=guide.values,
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
    if len(arm["routes"]) != size or any(set(row) != set(LIMITS) for row in arm["routes"]):
        raise ValueError("missing layout routes")
    moves = verify_steps(arm)
    diverse = []
    if name == "guided" and facts > WORDS:
        starts = 0
        completed = False
        for step, outcome in zip(arm["steps"], arm["outcomes"], strict=True):
            depth = int(step.split(",", 1)[0])
            if depth == 0:
                starts += 1
                if completed and starts % DIVERSITY_PERIOD == 0:
                    diverse.append(starts)
            if depth == WORDS-1 and outcome == "K":
                completed = True
    if arm.get("diverse_starts") != diverse:
        raise ValueError("diversity schedule mismatch")
    return moves


def _replay_entries(trace, support):
    """Recover direct entries from the saved support table without loading news."""
    direct = {(s["url"], s["answer"]): s for s in support if s["style"] == "direct"}
    entries, bases = [], {}
    for fact, values in zip(trace["bank"], trace["letter_values"], strict=True):
        s = direct.get((fact["url"], fact["answer"]))
        if not s or s["topic"] != fact["topic"]:
            raise ValueError("missing placement evidence")
        article = Article(s["title"], s["url"], s["published_at"], s["topic"], "")
        entry = Candidate(s["answer"], s["clue"], "direct", article, "")
        options = rivals(entry, support)
        if values != [letter_value(options, j, c)[1] for j, c in enumerate(entry.answer)]:
            raise ValueError("placement values differ from supporting evidence")
        entries.append(entry)
        bases[entry] = fact["base"]
    return entries, bases


def verify_search(search, counts, candidate_ids, config=None):
    """Reconcile a saved allocation without generating or playing another pool."""
    trace = search["generation"]
    seed, budget = trace["seed"], trace["budget"]
    if config and (seed, budget) != (config.seed, config.search_budget):
        raise ValueError("search differs from configured allocation")
    state = checked_state(counts)
    if trace["state"] != digest(state) or set(trace["arms"]) != {"guided", "neutral"}:
        raise ValueError("wrong generation state or search allocations")
    coefficient = summary(state["retries"])["coefficient"]
    if trace["coefficient"] != coefficient:
        raise ValueError("wrong crossing coefficient")
    if "support" in search:
        entries, bases = _replay_entries(trace, search["support"])
    used = produced = 0
    layouts = {}
    ids = set()
    for name, settings in allocation(seed, budget).items():
        arm = trace["arms"][name]
        moves = _verify_arm(name, arm, settings, len(trace["bank"]))
        if "support" in search:
            for path, key, plan in zip(moves, arm["layout_ids"], arm["routes"], strict=True):
                board = replay_layout(path, entries)
                layouts[key] = board
                expected = layout_routes(board, search["support"], bases, coefficient, name == "neutral")
                if layout_id(board) != key or expected != plan:
                    raise ValueError("placement route differs from saved layout")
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
    if "support" in search:
        return _replay_pool(layouts, rendered, kept, search["support"])


def _replay_pool(layouts, rendered, kept, support):
    """Rebuild every rendered variant from its layout and optional one-slot deletion."""
    candidates = [Candidate(s["answer"], s["clue"], s["style"],
                            Article(s["title"], s["url"], s["published_at"], s["topic"], ""), "")
                  for s in support]
    edits = {(e.article.url, e.answer, e.clue): e for e in candidates if e.style == "indirect"}
    options = {}
    for key, board in layouts.items():
        plan = rendered["decisions"][key]
        if conflict(board.entries):
            if "rejected" not in plan:
                raise ValueError("unsafe rendered layout")
            continue
        if "rejected" in plan:
            raise ValueError("missing rendered layout")
        for row in (plan["parent"], *plan["edits"]):
            if "skipped" in row:
                continue
            variant = board
            if row is not plan["parent"]:
                pair = rendered["pairs"][row["pair"]]
                i = row["slot_index"]
                if type(i) is not int or not 0 <= i < WORDS:
                    raise ValueError("invalid edited slot")
                old = board.entries[i]
                new = edits.get((old.article.url, old.answer, pair["indirect"]))
                if (not new or new.article != old.article or row["slot"] != board.slots[i].id
                        or (pair["url"], pair["answer"], pair["direct"]) !=
                        (old.article.url, old.answer, old.clue)):
                    raise ValueError("unverified rendered wording")
                variant = reconstruct(board.grid, board.entries[:i] + (new,) + board.entries[i+1:])
                if conflict(variant.entries):
                    raise ValueError("unsafe rendered edit")
            if row["candidate"] != candidate_id(variant):
                raise ValueError("rendered candidate ID mismatch")
            options[row["candidate"]] = variant
    best = max(map(breadth, options.values()))
    boards = {k: b for k, b in options.items() if breadth(b) == best}
    if {k: layout_id(b) for k, b in boards.items()} != kept:
        raise ValueError("editorial pool differs from saved candidates")
    return boards, candidates
