"""Run the creator offline on invented news or check the separate delivery files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import fill

import omit_lesson
import replay
from crossword import runner
from crossword.contracts import LIMITS
from crossword.creator.select import digest
from crossword.validation import require


PINS = {f"{name}.json": pin for name, pin in replay.FINALS.items()} | {
    "improvement.jsonl": "d1c59a4a00d601343fa197fda838866761016eb4b61eeba4fda076613c406b66",
    "creator-report.pdf": "13941637d5555f74f52c0a54b511e99655cd89a96b76a84f4c9e0630051dbd37",
}


def verify_files(folder):
    """Check the five released byte streams, with no publisher or run access."""
    require({p.name for p in folder.iterdir()} == set(PINS),
            "use a folder containing just the three puzzles, improvement.jsonl and creator-report.pdf")
    contents = {}
    for name, pin in PINS.items():
        path = folder / name
        require(path.is_file() and not path.is_symlink(), f"missing or redirected {name}")
        data = path.read_bytes()
        require(sha256(data).hexdigest() == pin, f"file differs from release: {name}")
        contents[name] = data
    log = [json.loads(line) for line in contents["improvement.jsonl"].splitlines()]
    require(len(log) == 5, "expected five rounds")
    previous = digest({})
    for i, row in enumerate(log, 1):
        require(row["round"] == i and row["before"] == previous, "broken training chain")
        previous = row["after"]
    print("Five files match the release. The five logged state transitions connect.")
    print("Date          Sports    Entertainment    Current affairs    (* quit)")
    hits = quits = gap = 0
    for name in replay.FINALS:
        puzzle = json.loads(contents[name + ".json"])
        games = replay.replay({"puzzle": puzzle})
        scores = []
        for reader in LIMITS:
            last = games[reader][-1]
            n = last.solved
            hits += 5 <= n <= 6
            gap += max(5-n, n-6, 0)
            quits += last.stop == "quit"
            scores.append(str(n) + ("*" if last.stop == "quit" else ""))
        print(f"{puzzle['news_date']}    {scores[0]:<10}{scores[1]:<17}{scores[2]}")
    print(f"Replayed 9 games. {hits}/9 in range, mean gap {gap/9:.3f}, quits {quits}.")
    print("This checks the submitted games. The control boards and news archive are separate.")


def show_training(records):
    games = replay.replay(records[0])
    print("\nFirst moves on the same puzzle")
    for who, frames in games.items():
        first = frames[1]
        print(f"  {replay.label(who):<16} {first.word}  {first.clue}  ->  {first.guess or 'blank'}")
    print("\nRound    Sports    Entertainment    Current affairs    Outcomes so far")
    for record in records:
        log = record["log"]
        scores = [log["readers"][p]["solved"] for p in LIMITS]
        print(f"{log['round']:<9}{scores[0]:<10}{scores[1]:<17}{scores[2]:<19}"
              f"{record['after']['observations']}")
    print("\nRound 1  /  One update from the generated improvement log")
    update = records[0]["log"]["explanation"]["update"]
    clue = replay.entry(records[0]["puzzle"], update["word"])["clue"]
    print(f"{update['word']}  {clue}")
    print(fill(records[0]["log"]["explanation"]["summary"], 78))
    print("\nRound 2  /  Checking the prediction")
    print(fill(records[0]["log"]["explanation"]["expectation"]["text"], 78))
    print(fill(records[1]["log"]["explanation"]["follow_through"]["text"], 78))


def demonstrate_omission(config, data, out, records):
    """Use the same evidence fold and search as the private reviewer command."""
    earlier = records[:3]
    date = config.training[3]
    lock = runner.read(out / "selections/4.json")
    without = omit_lesson.search(config, data, date, *omit_lesson.rebuild(earlier, omit=2))
    restored = omit_lesson.search(config, data, date, *omit_lesson.rebuild(earlier))
    require(restored["search_digest"] == lock["search_digest"]
            and restored["comparison_digest"] == lock["comparison_digest"]
            and restored["winner"] == lock["selection"]["selected"],
            "restoration differs from the original decision")
    require(without["neutral_digest"] == restored["neutral_digest"], "neutral search changed")
    print("\nRebuild round 4 with the same news, seed and budget. Keep rounds 1 and 3 fixed.")
    for label, view in (("Without round 2", without), ("Restored", restored)):
        opener = view["facts"][view["opening"][0]]["answer"]
        print(f"  {label:<17} opens with {opener:<10} {len(view['ranking']):3} candidates"
              f"   winner {view['winner'][:8]}")
    shared = set(restored["ranking"]) & set(without["ranking"])
    print(f"{len(shared)} candidates in common. Neutral placements matched.")
    print("Restored search, rankings and winner match the original lock. No new plays.")


def demo(compare):
    # Use the existing public verification fixture, never a local data directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
    try:
        from fictional_news import scenario
    finally:
        sys.path.pop(0)
    with TemporaryDirectory() as tmp:
        data = Path(tmp).resolve()
        config = scenario(data, 41)
        out = data / "runs" / "review"
        args = config, data, out, out / "submission"
        print("FICTIONAL NEWS  /  Scenario 41  /  Running five rounds offline...", flush=True)
        runner.train(*args)
        runner.verify_training(*args)
        records = [runner.read(out / "rounds" / f"{i}.json")["content"] for i in range(1, 6)]
        show_training(records)
        demonstrate_omission(config, data, out, records)
        if compare:
            print("\nLocking both generators and both rankings before evaluation...", flush=True)
            runner.evaluate(*args, config.submission, lock_only=True)
            print("Choices locked. Playing 36 games followed by a separate pool audit...", flush=True)
            result = runner.evaluate(*args, config.submission)
            for arm, label in zip("ABCD", ("Initial", "Generation only", "Ranking only", "Both")):
                row = result["totals"][arm]
                print(f"  {arm}  {label:<17} {row['hits']}/9 in range   "
                      f"mean gap {row['mean_distance']:.3f}   quits {row['quits']}")
        print("\nThese are fictional results. The README reports the separate news evaluation.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare", action="store_true", help="also run the fictional evaluation")
    mode.add_argument("--submission", type=Path, help="check five supplied files instead of training")
    args = parser.parse_args(argv)
    try:
        if args.submission is not None:
            verify_files(args.submission)
        else:
            demo(args.compare)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"Review failed ({exc}). Check the checkout and input files.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
