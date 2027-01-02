import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from .contracts import Config
from .creator.clues import extract
from .freeze import development_only
from .news import load_pool


def preflight(config, root):
    pool, rejects = load_pool(config.development, root)
    sample = next(iter(extract(pool)[0]), None)
    if not sample:
        raise ValueError("Local provider could not extract a supported answer")
    return dict(development=config.development, dates_disjoint=True,
                training_dates=len(config.training), reserved_dates=len(config.evaluation),
                provider=config.provider, coverage=Counter(a.topic for a in pool),
                rejected=rejects, probe=dict(clue=sample.clue, answer=sample.answer,
                                            source=sample.article.source()))


def main():
    parser = argparse.ArgumentParser(prog="python -m crossword", allow_abbrev=False)
    parser.add_argument("command", choices=["preflight", "collect", "create", "probe-player",
                                            "audit-player", "dev", "baseline", "train", "lock-evaluation", "evaluate"])
    parser.add_argument("--run-id")
    parser.add_argument("--official-training", action="store_true",
                        help="train only on the approved five locked snapshots")
    parser.add_argument("--submission-date")
    parser.add_argument("--sources", type=Path, default=Path("config/development.sources.json"))
    parser.add_argument("--config", default="config/run.json")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    try:
        if args.official_training and (args.command != "train" or args.submission_date is not None):
            raise ValueError("--official-training is for train only, without --submission-date")
        if args.command == "probe-player":
            from .player_probe import show
            show()
            return 0
        config = Config.load(args.config)
        development_only(config)
        previews = Path("runs") / "previews"
        if args.command == "baseline":
            from .baseline import run
            print(json.dumps(run(config, args.data, Path("runs"), args.run_id), indent=2))
            return 0
        if args.command == "collect":
            from .collect import collect
            print(json.dumps(collect(config.development, args.sources, args.data)))
            return 0
        if args.command == "create":
            from .creator.review import review
            print(json.dumps(review(config, args.data, previews / "creator"), indent=2))
            return 0
        if args.command == "audit-player":
            from .player_audit import run
            print(json.dumps(run(config, args.data, previews / "player"), indent=2))
            return 0
        if args.command == "preflight":
            print(json.dumps(preflight(config, args.data), indent=2))
            return 0
        from . import runner
        if args.command == "dev":
            result = runner.development(config, args.data, previews)
        else:
            out = runner.run_path(Path("runs"), args.run_id)
            submission = out / "submission"
            if args.command == "train":
                result = runner.train(config, args.data, out, submission,
                                      official=args.official_training)
            else:
                result = runner.evaluate(config, args.data, out, submission, args.submission_date,
                                         lock_only=args.command == "lock-evaluation")
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        print(f"{args.command} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
