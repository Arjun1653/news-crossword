"""Measure sensitivity to one recorded training round. No play or file output."""
import argparse
import json
from pathlib import Path
import sys

import lock_evaluation as gate
import score_evaluation as scoring
from crossword import learning, recovery, runner
from crossword.contracts import Config
from crossword.creator.select import digest
from crossword.validation import require


# Canonical digest of the completed P3.5c comparison. Only a completion check.
SCORED = "390f37a8684c441fdc5d0faa9dcc9cbf69a58891dc4ae17a1fc9126e41cbeda1"
TARGETS = {**{f"round-{i}": i-1 for i in range(2, 6)},
           **{f"final-{i}": 5 for i in range(1, 4)}}


def rebuild(rounds, omit=None):
    """Fold only checkpoint-verified outcomes, with the original crossing context."""
    state = learning.empty_state()
    history = []
    for number, record in enumerate(rounds, 1):
        if number == omit:
            continue
        for ref in record["contributions"]:
            require(ref["round"] == number, "misplaced contribution")
            history.append(ref)
            state["observations"] += 1
            for field, table in learning.VIEWS.items():
                if ref[field] is not None:
                    pair = state[table].setdefault(ref[field], [0, 0])
                    pair[int(not ref["success"])] += 1
        recovery.accumulate(state, record["crossings"]["observed"])
        learning.checked_state(state)
        if omit is None:
            require(state == record["after"], "restored state differs from checkpoint")
    return state if history else {}, history


def final_target(config, data, out, index, frozen):
    """Read one committed learned pool. Never enter the resumable scoring workflow."""
    require(digest(runner.read(out / "comparison.json")) == SCORED,
            "completed comparison required")
    plan = runner.verified(out / "evaluation.json")
    choices = out / "choices"
    require(digest(plan) == scoring.COMMIT
            and runner.read(choices / "commit.json") == {"manifest": scoring.COMMIT},
            "wrong evaluation commitment")
    inputs = runner.fingerprint(config, data, config.evaluation) | dict(training=digest(frozen))
    require(inputs == plan["inputs"] == runner.read(choices / "inputs.json")
            and digest(inputs["snapshots"]) == gate.SNAPSHOTS, "changed evaluation inputs")
    date = config.evaluation[index-1]
    item = runner.verified(choices / f"{index}-learned.json")
    lock = plan["dates"][date]["learned"]
    require(item["date"] == date and digest(item) == lock["lock"]
            and item["ids"]["D"] == lock["ids"]["D"], "wrong learned choice")
    comparison = dict(ranking=item["ranks"]["D"], initial_ranking=item["ranks"]["B"],
                      selection=item["selection"], evidence=item["evidence"])
    return date, frozen["learned"], digest(item["search"]), digest(comparison), lock["ids"]["D"]


def inputs(config, data, out, puzzle):
    paths = [out / name for name in ("manifest.json", "frozen.json", "improvement.jsonl",
                                     "submission/improvement.jsonl")]
    paths.extend(out / folder / f"{i}.json" for folder in ("rounds", "selections")
                 for i in range(1, 6))
    paths.extend(data / f"{date}.json" for date in config.training)
    index = int(puzzle[-1])
    final = puzzle.startswith("final-")
    if final:
        paths.extend(out / name for name in ("evaluation.json", "comparison.json",
                     "choices/commit.json", "choices/inputs.json", f"choices/{index}-learned.json"))
        paths.extend(data / f"{date}.json" for date in config.evaluation)
    hashes = scoring._hashes(paths)
    require(hashes[out / "frozen.json"] == gate.FROZEN_SHA256, "changed training freeze")
    frozen, history = runner.verify_training(config, data, out, out / "submission", official=True)
    records = [runner.read(out / "rounds" / f"{i}.json")["content"] for i in range(1, 6)]
    require([digest(r) for r in records] == frozen["rounds"], "changed checkpoint")
    if final:
        target = final_target(config, data, out, index, frozen)
    else:
        lock = runner.read(out / "selections" / f"{index}.json")
        target = (config.training[index-1], records[index-1]["before"], lock["search_digest"],
                  lock["comparison_digest"], lock["selection"]["selected"])
    count = TARGETS[puzzle]
    prior = [ref for ref in history if ref["round"] <= count]
    require(scoring._hashes(paths) == hashes, "inputs changed during verification")
    return records[:count], prior, target, hashes


def search(config, data, date, state, history):
    _, candidates, boards, stats = runner.prepare(config, date, data, generation_state=state)
    comparison = runner.compare_selectors(boards, candidates, state, history=history)
    selection = comparison["selection"]
    generation = stats["generation"]
    require((generation["seed"], generation["budget"]) == (config.seed, config.search_budget)
            and generation["state"] == digest(learning.checked_state(state))
            and stats["pool_digest"] == selection["pool_digest"] == digest(sorted(boards)),
            "search does not match state, budget or candidate membership")
    guided = generation["arms"]["guided"]
    current = selection["current"]
    winner = selection["selected"]
    return dict(state=learning.checked_state(state), history_digest=digest(history),
                search_digest=digest(stats), comparison_digest=digest(comparison),
                pool_digest=stats["pool_digest"], placements=stats["placements"],
                exhausted=stats["search_exhausted"], layouts=stats["layouts"],
                facts=[dict(answer=row["answer"], source=digest(row["url"]), base=row["base"],
                            opening=row["opening"], attempts=n)
                       for row, n in zip(generation["bank"], guided["attempts_by_fact"], strict=True)],
                opening=guided["opening"], guided_digest=guided["placement_digest"],
                neutral_digest=generation["arms"]["neutral"]["placement_digest"],
                ranking=[r["id"] for r in comparison["ranking"]], winner=winner,
                answers=[e.answer for e in boards[winner].entries],
                grid=list(boards[winner].grid), clues=[e.clue for e in boards[winner].entries],
                forecast=current["winner"]["predicted"], margin=current["margin"])


def compare(config, data, runs, puzzle, omit):
    require(puzzle in TARGETS and type(omit) is int and 1 <= omit <= TARGETS[puzzle],
            "omit a training round strictly before the chosen puzzle")
    out = runner.run_path(runs, gate.RUN_ID)
    records, prior, target, hashes = inputs(config, data, out, puzzle)
    date, original, search_pin, comparison_pin, winner = target
    reduced, kept = rebuild(records, omit)
    require(kept == [r for r in prior if r["round"] != omit], "wrong retained observations")
    without = search(config, data, date, reduced, kept)

    # Restore from scratch, including later recorded observations in chronological order.
    restored, all_refs = rebuild(records)
    require(restored == original and all_refs == prior, "restoration differs from training")
    full = search(config, data, date, restored, all_refs)
    require((full["search_digest"], full["comparison_digest"], full["winner"]) ==
            (search_pin, comparison_pin, winner), "restored search or selection differs from lock")
    require(scoring._hashes(hashes) == hashes, "evidence changed during comparison")
    require(full["neutral_digest"] == without["neutral_digest"]
            and [(r["answer"], r["source"]) for r in full["facts"]] ==
                [(r["answer"], r["source"]) for r in without["facts"]],
            "neutral placements or source facts changed")
    old, new = set(full["ranking"]), set(without["ranking"])
    return dict(puzzle=puzzle, date=date, omitted=omit, seed=config.seed, budget=config.search_budget,
                snapshot=hashes[data / f"{date}.json"], retained=[i for i in range(1, len(records)+1)
                                                               if i != omit],
                restored=full, without=without, removed=sorted(old-new), added=sorted(new-old),
                shared=sorted(old & new), winner_changed=winner != without["winner"])


def lead(margin):
    if margin is None:
        return "only candidate"
    if margin["tied"]:
        return "tied on all criteria, stable ID decides"
    key = margin["criterion"]
    return f"{key.replace('_', ' ')} +{margin['advantage'][key]:.12g}"


def describe(report):
    full, less = report["restored"], report["without"]
    omit = report["omitted"]
    kept = ", ".join(map(str, report["retained"])) or "none (cold start)"
    lines = [
        f"REVIEWER ONLY   |   {report['puzzle']}   {report['date']}   |   Includes answers",
        f"Omit round {omit}. Keep recorded plays from rounds {kept}.",
        f"Snapshot {report['snapshot'][:12]}   Seed {report['seed']}   "
        f"Placement limit {report['budget']} each", "",
        f"{'':22}{'Original':>16}{'Without round '+str(omit):>20}"]

    def row(label, first, second):
        lines.append(f"{label:<22}{str(first):>16}{str(second):>20}")

    row("Observed words", full["state"]["observations"], less["state"]["observations"])
    row("State digest", digest(full["state"])[:10], digest(less["state"])[:10])
    row("Placements tried", full["placements"], less["placements"])
    row("Layouts", full["layouts"], less["layouts"])
    row("Candidates", len(full["ranking"]), len(less["ranking"]))
    row("Winner", full["winner"][:10], less["winner"][:10])
    lines.extend(["", "Guided search   |   First four opening preferences"])
    for label, view in (("Original", full), ("Omitted", less)):
        opening = [view["facts"][i]["answer"] for i in view["opening"][:4]]
        lines.append(f"{label:<11}" + " > ".join(opening))
    pairs = list(zip(full["facts"], less["facts"], strict=True))
    a, b = max(pairs, key=lambda pair: abs(pair[0]["attempts"] - pair[1]["attempts"]))
    lines.append(f"Largest change in guided placement attempts   {a['answer']}   "
                 f"{a['attempts']} -> {b['attempts']}" if a["attempts"] != b["attempts"]
                 else "Guided attempt counts per fact stayed the same.")
    delta, answer, reader, before, after = max(
        (abs(v - y["base"][p]), x["answer"], p, v, y["base"][p])
        for x, y in pairs for p, v in x["base"].items())
    lines.append(f"Largest base estimate change   {answer}   {reader}   "
                 f"{before:.6f} -> {after:.6f}" if delta else "Base estimates stayed the same.")
    lines.extend(["", f"Candidate IDs   {len(report['shared'])} shared, "
                  f"{len(report['removed'])} removed, {len(report['added'])} added"])
    for key in ("removed", "added"):
        if report[key]:
            lines.append(f"{key.title()} examples   " + ", ".join(v[:10] for v in report[key][:3]))
    for label, view in (("Original", full), ("Omitted", less)):
        lines.extend([f"{label:<11}" + " ".join(view["answers"]),
                      " " * 11 + "Lead over second place   " + lead(view["margin"])])
    if report["winner_changed"]:
        if full["winner"] in less["ranking"]:
            rank = less["ranking"].index(full["winner"]) + 1
            lines.append(f"Winner changed. The original winner now ranks {rank}.")
        else:
            lines.append("Winner changed. The original winner left the pool.")
    else:
        lines.append("Winner unchanged.")
    lines.extend(["", f"Restored and verified   Search {full['search_digest'][:12]}   "
                  f"Selection {full['comparison_digest'][:12]}   Winner {full['winner'][:10]}",
                  "Recorded plays stayed fixed. No new games or scores were produced."])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run-id", required=True, choices=[gate.RUN_ID])
    parser.add_argument("--puzzle", required=True, choices=TARGETS)
    parser.add_argument("--omit-round", required=True, type=int, choices=range(1, 6))
    parser.add_argument("--json", action="store_true", help="include all candidate IDs and counts")
    args = parser.parse_args(argv)
    try:
        report = compare(Config.load("config/run.json"), Path("data"), Path("runs"),
                         args.puzzle, args.omit_round)
        print(json.dumps(report, indent=2, sort_keys=True) if args.json else describe(report))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        print(f"Cannot verify lesson comparison ({exc}). Preserve the original run.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
