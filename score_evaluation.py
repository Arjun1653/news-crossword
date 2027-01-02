"""Score the committed P3.5b choices, then run the isolated visible-board census."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import lock_evaluation as gate
from crossword import freeze, runner
from crossword.contracts import Config
from crossword.creator.select import digest
from crossword.validation import require


# Exact aggregate committed before the first official play, independent of disk.
COMMIT = "445dc9da1bde5f319e5a51deb56102f5d7ba09114a5280593c94a3a087c39637"


def _hashes(paths):
    result = {}
    for path in paths:
        require(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(),
                f"missing or redirected evidence: {path}")
        result[path] = sha256(path.read_bytes()).hexdigest()
    return result


def _outputs(out, indices):
    # Match the frozen runner's write order, including the comparison before D copies.
    plays = [out / "evaluation" / f"{'final' if arm == 'D' else arm}-{i}.json"
             for i in indices for pair in runner.ARMS.values() for arm in pair]
    scores = [*plays, out / "comparison.json",
              *(out / "submission" / f"final-{i}.json" for i in indices)]
    audits = [out / "audit" / f"{i}-{gen}.json" for i in indices for gen in runner.ARMS]
    outputs = [*scores, *audits, out / "pool-audit.json"]
    for folder in ("evaluation", "submission", "audit"):
        root = out / folder
        require(root.resolve() == root.absolute(), "redirected result directory")
        require(all(p in outputs for p in root.glob("*.json")), "unexpected result file")
    existing = [p for p in outputs if p.exists() or p.is_symlink()]
    require(existing == outputs[:len(existing)], "gap in committed results")
    _hashes(existing)
    for p in (*plays, *audits):
        if p in existing:
            runner.verified(p)
    return scores, outputs


def score_evaluation(config, data, runs, run_id, submission_date):
    freeze.official_training_only(config)
    require(run_id == gate.RUN_ID and submission_date == config.submission,
            "expected the approved training run and submission date")
    out = runner.run_path(runs, run_id)
    indices = range(1, len(config.evaluation) + 1)
    choices = out / "choices"
    parts = [choices / f"{i}-{gen}.json" for i in indices for gen in runner.ARMS]
    locked = [out / "evaluation.json", choices / "commit.json", choices / "inputs.json", *parts]
    require({p for p in choices.glob("*.json")} == set(locked[1:]), "incomplete choice set")
    protected = _hashes([*locked, out / "frozen.json", out / "manifest.json",
                         out / "improvement.jsonl", out / "submission/improvement.jsonl",
                         *(out / folder / f"{i}.json" for i in range(1, 6)
                           for folder in ("rounds", "selections")),
                         *(data / f"{d}.json" for d in (*config.training, *config.evaluation))])
    require(protected[out / "frozen.json"] == gate.FROZEN_SHA256, "changed training freeze")
    manifest = runner.verified(locked[0])
    require(digest(manifest) == COMMIT and runner.read(locked[1]) == {"manifest": COMMIT},
            "wrong evaluation commit")
    require(digest(manifest["inputs"]["snapshots"]) == gate.SNAPSHOTS,
            "wrong evaluation snapshots")
    scores, outputs = _outputs(out, indices)
    frozen, history = runner.verify_training(config, data, out, out / "submission", official=True)
    # All files must already exist. A complete manifest forces verification of saved
    # searches, both rankings and census IDs for every date before any session.
    plan, evidence = runner._lock_choices(config, data, out, frozen, history)
    require(digest(plan) == COMMIT and _hashes(protected) == protected, "changed lock")

    comparison = runner._score(config, data, out, out / "submission", plan, evidence)
    require(_hashes(protected) == protected, "inputs changed during comparison")
    protected.update(_hashes(scores))
    runner._audit(config, data, out, plan, evidence)
    require(_hashes(protected) == protected, "audit changed inputs or scored results")
    _hashes(outputs)
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--submission-date", required=True)
    args = parser.parse_args()
    try:
        results = score_evaluation(Config.load("config/run.json"), Path("data"), Path("runs"),
                                   args.run_id, args.submission_date)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Evaluation failed: {exc}. Preserve the existing evidence.", file=sys.stderr)
        return 1
    print(json.dumps({arm: row["hits"] for arm, row in results["totals"].items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
