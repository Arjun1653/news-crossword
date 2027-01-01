import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from .contracts import Config
from .clues import starters
from .news import load_pool


def preflight(config, root):
    pool, rejects = load_pool(config.development, root)
    sample = next((c for a in pool for c in starters(a)), None)
    if not sample:
        raise ValueError("Local provider could not extract a supported answer")
    return dict(development=config.development, dates_disjoint=True,
                training_dates=len(config.training), reserved_dates=len(config.evaluation),
                provider=config.provider, coverage=Counter(a.topic for a in pool),
                rejected=rejects, probe=dict(clue=sample.clue, answer=sample.answer,
                                            source=sample.article.source()))


def main():
    parser = argparse.ArgumentParser(prog="python -m crossword")
    parser.add_argument("command", choices=["preflight", "collect", "dev", "train", "evaluate"])
    parser.add_argument("--run-id", default="official")
    parser.add_argument("--submission-date")
    parser.add_argument("--sources", type=Path, default=Path("config/development.sources.json"))
    parser.add_argument("--config", default="config/run.json")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    try:
        config = Config.load(args.config)
        if args.command == "collect":
            from .collect import collect
            print(json.dumps(collect(config.development, args.sources, args.data)))
        from . import runner
        out = runner.run_path(Path("runs"), args.run_id)
        submission = Path("submission") if args.run_id == "official" else out / "submission"
        if args.command == "train":
            result = runner.train(config, args.data, out, submission)
        elif args.command == "evaluate":
            result = runner.evaluate(config, args.data, out, submission, args.submission_date)
        elif args.command == "dev":
            result = runner.development(config, args.data, Path("runs"))
        else:
            result = preflight(config, args.data)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        print(f"{args.command} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
