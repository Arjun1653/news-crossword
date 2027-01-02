"""P3.5b only. Bind the official training run to the reviewed news without playing."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from crossword import freeze, runner
from crossword.contracts import Config
from crossword.creator.select import digest
from crossword.news import load_pool
from crossword.validation import require


# Kept outside crossword/ so that the exact engine sealed at training is used.
RUN_ID = "adaptive-v2"
FROZEN_SHA256 = "a088005a99e48dcbd83ca2ca8b632ae467fe3c4f72e7982f20022c98855fd486"
SNAPSHOTS = "d29b032b592cc092a7e81c2d051094415b76e200ac985e38f58a9bde56ec238a"


def lock_evaluation(config, data, runs, run_id, submission_date):
    freeze.official_training_only(config)
    require(run_id == RUN_ID and submission_date == config.submission,
            "expected the approved training run and submission date")
    out = runner.run_path(runs, run_id)
    frozen_path = out / "frozen.json"
    require(frozen_path.is_file() and not frozen_path.is_symlink()
            and sha256(frozen_path.read_bytes()).hexdigest() == FROZEN_SHA256,
            "missing or changed official training freeze")
    frozen, history = runner.verify_training(config, data, out, out / "submission", official=True)

    # Refuse replay after scoring, redirected outputs and gaps in a partial lock.
    for name in ("evaluation", "comparison.json", "audit", "pool-audit.json"):
        require(not (out / name).exists(), "scoring artifacts already present")
    directory = out / "choices"
    manifest = out / "evaluation.json"
    require(directory.resolve() == directory.absolute() and not manifest.is_symlink(),
            "redirected evaluation lock")
    files = ["inputs.json", *(f"{i}-{g}.json" for i in range(1, 4) for g in runner.ARMS),
             "commit.json"]
    found = set()
    for path in directory.glob("*.json"):
        require(path.is_file() and not path.is_symlink(), "invalid choice file")
        found.add(path.name)
    require(found == set(files[:len(found)]) and (not manifest.exists() or len(found) >= 7)
            and ("commit.json" not in found or manifest.is_file()), "incomplete lock sequence")

    for date in config.evaluation:
        path = data / f"{date}.json"
        require(path.is_file() and path.resolve() == path.absolute(), f"missing or redirected {date}")
    inputs = runner.fingerprint(config, data, config.evaluation)
    require(digest(inputs["snapshots"]) == SNAPSHOTS, "evaluation snapshots changed")
    for date in config.evaluation:
        _, rejected = load_pool(date, data)
        require(not rejected, f"unreviewed source rejections on {date}")

    # The reviewed engine owns both generators, both selectors and the census.
    plan, _ = runner._lock_choices(config, data, out, frozen, history)
    require(plan["inputs"] == dict(inputs, training=digest(frozen))
            and runner.verified(manifest) == plan
            and runner.read(directory / "commit.json") == {"manifest": digest(plan)},
            "evaluation lock did not reconcile")
    require(sha256(frozen_path.read_bytes()).hexdigest() == FROZEN_SHA256,
            "training freeze changed during lock")
    return dict(run=run_id, locked=plan["locked"], manifest=digest(plan),
                dates={date: {generator: dict(choices=row["ids"], pool=row["pool"],
                                              audit_size=len(row["audit"]["ids"]))
                              for generator, row in pools.items()}
                       for date, pools in plan["dates"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--submission-date", required=True)
    args = parser.parse_args()
    try:
        result = lock_evaluation(Config.load("config/run.json"), Path("data"), Path("runs"),
                                 args.run_id, args.submission_date)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Lock failed: {exc}. Preserve the run and check its inputs.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
