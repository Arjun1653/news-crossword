"""Read-only diagnostic comparison. No play, regeneration or official date access."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import runner
from crossword.contracts import Config, LIMITS
from crossword.creator.generation import _replay_entries, _replay_pool
from crossword.creator.grid import replay_layout, verify_steps
from crossword.creator.select import digest, distance, rank
from crossword.evaluation import visible
from crossword.freeze import ANALYSIS, PLAYER_V3, rehearsal_only
from compare_reliability import FROZEN, GUARDED
from crossword.learning import update
from crossword.validation import require, validate_round


def history(out):
    """Give both selectors exactly the reference's five public plays."""
    counts = {}
    for step in range(1, 6):
        record = runner.read(out / "rounds" / f"{step}.json")
        row = record["content"]
        require(digest(row) == record["digest"], "changed round")
        board, sessions = validate_round(row["puzzle"])
        entries = tuple(replace(e, style=style) for e, style in
                        zip(board.entries, row["styles"], strict=True))
        counts, *_ = update(counts, replace(board, entries=entries), sessions, row["crossings"]["plan"])
    saved = runner.read(out / "frozen.json")["learned"]
    for field in ("groups", "types", "cues", "retries", "warnings", "observations"):
        require(counts[field] == saved[field], "inconsistent replay")
    return counts


def restore(search):
    """Read legacy traces without interpreting legacy counts as current state."""
    trace = search["generation"]
    entries, _ = _replay_entries(trace, search["support"])
    layouts = {}
    for arm in trace["arms"].values():
        for key, path in zip(arm["layout_ids"], verify_steps(arm), strict=True):
            layouts[key] = replay_layout(path, entries)
    boards, candidates = _replay_pool(layouts, trace["rendering"], trace["candidate_layouts"],
                                      search["support"])
    require(digest(sorted(boards)) == search["pool_digest"], "pool changed")
    return boards, candidates


def inspect(out, matched=False, guarded=False):
    train = runner.verified(out / "manifest.json")
    config = Config.load(out.parent / "config.json")
    rehearsal_only(config)
    require(train["settings"] == runner.read(out.parent / "config.json"), "changed configuration")
    plan = runner.verified(out / "evaluation.json")
    expected = (GUARDED if guarded else FROZEN) if matched else ANALYSIS
    inputs = plan["inputs"]
    for lock in (train, inputs):
        require(lock["analysis_digest"] == expected and lock["player"] == PLAYER_V3,
                "unexpected analysis or player version")
    require(inputs["training"] == digest(runner.read(out / "frozen.json")), "changed training state")
    require(all(train[k] == inputs[k] for k in ("settings", "policy", "code", "search", "python")),
            "training and evaluation disagree")
    require(list(plan["dates"]) == list(config.evaluation), "unexpected dates")
    counts = history(out)
    pending = []
    for i, (date, day) in enumerate(plan["dates"].items(), 1):
        info = day["learned"]
        saved = runner.verified(out / "choices" / f"{i}-learned.json")
        require(digest(saved) == info["lock"] and date == saved["date"], "invalid choice")
        boards, candidates = restore(saved["search"])
        rankings = dict(original=saved["ranks"]["D"])
        require(rankings["original"][0]["id"] == info["ids"]["D"], "changed winner")
        if matched:
            rankings["revised"] = rank(boards, candidates, counts)
        else:
            require(digest(rank(boards, candidates, counts)) == digest(rankings["original"]),
                    "current ranking differs from lock")
        pending.append((i, info, boards, rankings))

    # All new predictions are fixed before inspecting any diagnostic scores.
    rows = []
    for i, info, boards, rankings in pending:
        audit = runner.verified(out / "audit" / f"{i}-learned.json")
        require(sorted(audit) == info["audit"]["ids"] and set(audit) <= set(boards)
                and len(audit) == len({visible(b) for b in boards.values()}), "invalid census")
        by_board = {visible(boards[k]): row for k, row in audit.items()}
        for policy, ranking in rankings.items():
            best = ranking[0]
            observed = by_board[visible(boards[best["id"]])]["readers"]
            scores = [observed[p]["solved"] for p in LIMITS]
            if policy == "original":
                played = runner.verified(out / "evaluation" / f"final-{i}.json")["puzzle"]["plays"]
                require({p["persona"]: (p["words_solved"], p["gave_up"]) for p in played} ==
                        {p: (o["solved"], o["quit"]) for p, o in observed.items()}, "mismatched scores")
            errors = [abs(r["predicted"][p] - audit[r["id"]]["readers"][p]["solved"])
                      for r in ranking if r["id"] in audit for p in LIMITS]
            rows.append(dict(day=i, policy=policy, scores=scores,
                             hits=sum(5 <= v <= 6 for v in scores),
                             gap=sum(map(distance, scores)), quits=sum(r["quit"] for r in observed.values()),
                             ties=sum(r["score"][:-1] == best["score"][:-1] for r in ranking),
                             mae=mean(errors), sets=info["audit"]["answer_sets"], unique=len(audit),
                             all_in_band=mean(r["all_in_band"] for r in audit.values()),
                             any_quit=mean(r["any_quit"] for r in audit.values())))
    results = runner.read(out / "comparison.json")["totals"]
    require(sum(r["hits"] for r in rows if r["policy"] == "original") == results["D"]["hits"],
            "audit differs from scored choices")
    return dict(arms={k: v["hits"] for k, v in results.items()}, rows=rows,
                analysis=expected, inputs=[train["snapshots"], inputs["snapshots"], train["settings"],
                                           train["player"], train["python"], train["search"]])


def compare(reference, candidate, guarded=False):
    old, new = inspect(reference, True, guarded), inspect(candidate)
    require(old["inputs"] == new["inputs"], "unmatched input snapshots")
    return dict(reference=old, candidate=new)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference")
    cli.add_argument("candidate")
    cli.add_argument("--guarded", action="store_true", help="require the separate placement control")
    args = cli.parse_args()
    paths = [runner.run_path(Path("runs"), key) / "experiment" for key in (args.reference, args.candidate)]
    print(json.dumps(compare(*paths, guarded=args.guarded), indent=2))
