"""Compare two selectors on one fixed pool, with no reader or referee inputs."""
from ..contracts import LIMITS
from ..learning import VIEWS, checked_state, profile
from ..recovery import summary
from .crossings import facts, project
from .grid import reconstruct
from .select import candidate_id, digest, rank, totals
from .wording import conflict

CRITERIA = ("worst_distance", "total_distance", "worst_miss_probability",
            "mean_miss_probability", "worst_quit_probability", "topic_coverage",
            "informative_crossings", "source_diversity", "unresolved_competitors")


def components(row):
    values = dict(zip(CRITERIA, row["score"][:-1], strict=True))
    for key in ("topic_coverage", "informative_crossings", "source_diversity"):
        values[key] = -values[key]
    return values


def result(row):
    return dict(id=row["id"], predicted=row["predicted"], distances=row["distances"],
                components=components(row), risk=row["risk"])


def margin(winner, other):
    """Positive differences favour the winner. Later criteria cannot override earlier ones."""
    gaps = {key: round(b - a, 12) for key, a, b in
            zip(CRITERIA, winner["score"][:-1], other["score"][:-1], strict=True)}
    first = next((k for k, v in gaps.items() if v), "stable_id")
    readers = {p: round(other["distances"][p] - winner["distances"][p], 12)
               for p in LIMITS}
    return dict(criterion=first, advantage=gaps, distance_reduction=readers,
                tied=first == "stable_id")


def podium(rows, state):
    winner = rows[0]
    runner = rows[1] if len(rows) > 1 else None
    tied = [r["id"] for r in rows if r["score"][:-1] == winner["score"][:-1]]
    return dict(state=digest(state), coefficient=summary(state["retries"])["coefficient"],
                winner=result(winner), runner_up=result(runner) if runner else None,
                margin=margin(winner, runner) if runner else None,
                tied_leaders=tied if len(tied) > 1 else [])


def explain(current, initial, counts):
    ids = sorted(row["id"] for row in current)
    if not ids or len(set(ids)) != len(ids) or ids != sorted(row["id"] for row in initial):
        raise ValueError("selectors need one identical nonempty pool of unique candidates")
    winner, original = current[0], initial[0]
    position = next(i for i, r in enumerate(current, 1) if r["id"] == original["id"])
    old = current[position-1]
    new = podium(current, checked_state(counts))
    reason = new["margin"]["criterion"].replace("_", " ") if new["margin"] else "only retained option"
    return dict(kind="predictions_only", pool_digest=digest(ids), candidates=len(ids),
                selected=winner["id"], changed=position != 1, reason=reason,
                status="single_option" if len(ids) == 1 else "changed" if position != 1 else "unchanged",
                initial=podium(initial, checked_state({})), current=new,
                original_choice_rescored=result(old) | dict(rank=position),
                margin_over_original=margin(winner, old) if position != 1 else None)


def _effects(board, row, original, state, decision, used, support):
    """Expose the inputs to both scores, including indirect changes via a crossing source."""
    initial = profile({}, board, support)
    estimates = profile(state, board, support)
    slots = {}
    for name in LIMITS:
        details = {s.id: estimates[f"{name}/{s.id}"] for s in board.slots}
        base = {key: value["base"] for key, value in details.items()}
        cold = {s.id: initial[f"{name}/{s.id}"]["base"] for s in board.slots}
        before = project(row["edges"], cold, decision["initial"]["coefficient"])
        after = project(row["edges"], base, decision["current"]["coefficient"])
        if (totals({name: before})[name] != original["predicted"][name]
                or totals({name: after})[name] != row["predicted"][name]):
            raise ValueError("decision projections do not reconcile")
        for key, values in details.items():
            for field in VIEWS:
                view = values[field]
                if sum(view["counts"]):
                    used.add((field, view["key"]))
            slots[f"{name}/{key}"] = dict(estimates=values, initial=before[key], current=after[key],
                                          delta=after[key]["q"] - before[key]["q"])
    return slots


def compare_selectors(boards, candidates, counts, *, history=None):
    """Generate neither boards nor observations. History only documents already scored choices."""
    candidates = tuple(candidates)
    eligible = set(candidates)
    for key, board in boards.items():
        if (key != candidate_id(board) or not set(board.entries) <= eligible
                or reconstruct(board.grid, board.entries) != board or conflict(board.entries)):
            raise ValueError("invalid candidate in selector pool")
    initial = rank(boards, candidates, {})
    current = rank(boards, candidates, counts)
    decision = explain(current, initial, counts)
    if decision["pool_digest"] != digest(sorted(boards)):
        raise ValueError("rankings differ from the supplied candidate pool")
    state = checked_state(counts)
    used = set()
    effects = {}
    if state["observations"]:
        originals = {r["id"]: r for r in initial}
        for row in current:
            key = row["id"]
            if key in (initial[0]["id"], current[0]["id"]):
                effects[key] = _effects(boards[key], row, originals[key], state, decision, used, facts(candidates))
    links = None
    if history is not None:
        links = [item for item in history if item["retry"] == "distinguishing"
                 or any(item[field] == key for field, key in used)]
        # Each projection reuses outcomes. Reconcile each view separately.
        for field, table in (VIEWS | {"retry": "retries"}).items():
            for key, counts_pair in state[table].items():
                if (field, key) in used or (field == "retry" and key == "distinguishing"):
                    actual = [sum(r[field] == key and r["success"] is outcome for r in links)
                              for outcome in (True, False)]
                    if actual != counts_pair:
                        raise ValueError("prior attempt references do not support selector counts")
    return dict(initial_ranking=initial, ranking=current, selection=decision,
                evidence=dict(effects=effects, prior_attempts=links))
