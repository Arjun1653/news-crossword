"""Offline terminal replay of saved games. The renderer receives no answer key."""
import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
from textwrap import fill

from crossword.contracts import LIMITS
from crossword.creator.select import digest
from crossword.validation import require, validate_round
from lock_evaluation import FROZEN_SHA256, RUN_ID

# P3.5c checker-verified D exports. No private files are needed for the demo.
FINALS = {
    "final-1": "80a73f429340bcf6558b2a27a013ed8d8754404f76b3c93c23f2ba2350c6613b",
    "final-2": "9b92faf53df224661660e1b6a54fb5ad6d238198655b50548ff9705acb801376",
    "final-3": "1d4392113ed841142e33e9d22929aba214b96668fcba93d3cce30fcc26fc2851",
}
ROUNDS = tuple(f"round-{n}" for n in range(1, 6))
READERS = {"s": "sports_fan", "e": "entertainment_fan", "c": "current_affairs_fan"}
DEMO = Path(__file__).resolve().parent / "tests" / "fictional_replay.json"


def read_bytes(path):
    require(path.is_file() and path.resolve() == path.absolute(),
            f"missing or redirected file {path}")
    return path.read_bytes()


def pinned(path, expected):
    data = read_bytes(path)
    require(sha256(data).hexdigest() == expected, f"changed evidence at {path}")
    return json.loads(data)


def training(root, number, include_next):
    """Use the sealed checkpoint chain without invoking training or loading articles."""
    freeze = pinned(root / "frozen.json", FROZEN_SHA256)
    lines = read_bytes(root / "improvement.jsonl").splitlines()
    logs = [json.loads(line) for line in lines]
    require(digest(logs) == freeze["log"], "changed training log")

    def checkpoint(i):
        record = json.loads(read_bytes(root / "rounds" / f"{i}.json"))
        item = record["content"]
        require(digest(item) == record["digest"] == freeze["rounds"][i-1]
                and item["log"] == logs[i-1] and item["log"]["round"] == i
                and item["puzzle"]["puzzle_id"] == f"round-{i}", "changed checkpoint")
        return item

    current = checkpoint(number)
    later = checkpoint(number+1) if include_next and number < len(ROUNDS) else None
    return current, later


def final(root, name):
    puzzle = pinned(root / "submission" / f"{name}.json", FINALS[name])
    record = json.loads(read_bytes(root / "evaluation" / f"{name}.json"))
    seal = record.pop("integrity")
    require(seal == digest(record) and record["puzzle"] == puzzle
            and puzzle["puzzle_id"] == name, "evaluation differs from final export")
    return record


@dataclass(frozen=True)
class Frame:
    before: tuple[str, ...]
    after: tuple[str, ...]
    word: str
    clue: str
    cells: tuple
    pattern: str
    guess: str
    outcome: str
    solved: int
    streak: int
    crossings: tuple
    retry: int | None
    stop: str = ""
    skipped: int = 0


def frames(board, session):
    """Start each reader from the same mask. Fill only confirmed submissions."""
    slots = {slot.id: slot for slot in board.slots}
    rows = [list(row) for row in board.grid]
    grid = board.grid
    yield Frame(grid, grid, "", "", (), "", "", "", 0, 0, (), None)
    for event in session.attempts:
        slot = slots[event.word]
        cells = tuple(slot.cells())
        before = grid
        require(event.pattern == "".join(before[r][c] for r, c in cells), "wrong pattern")
        if event.outcome == "correct":
            for (r, c), ch in zip(cells, event.guess, strict=True):
                rows[r][c] = ch
            grid = tuple("".join(row) for row in rows)
        last = event.turn == len(session.attempts)
        yield Frame(before, grid, event.word, slot.clue, cells, event.pattern, event.guess,
                    event.outcome, event.solved, event.streak, event.new_letters,
                    event.previous_turn, session.stop if last else "",
                    session.summary()["unattempted"] if last else 0)


def replay(record):
    puzzle = record["puzzle"]
    full, sessions = validate_round(puzzle)
    board = full.masked()
    if "masked" in record:
        require(digest(asdict(board)) == digest(record["masked"]), "incorrect opening grid")
    games = {}
    for session in sessions:
        turns = tuple(frames(board, session))
        # Private diagnostics are a cross-check only. Never render candidate lists.
        if "traces" in record:
            trace = record["traces"][session.persona]
            for f, row in zip(turns[1:], trace, strict=True):
                require((f.word, f.pattern, f.guess, f.outcome == "correct", f.solved,
                         f.streak, list(f.after)) ==
                        (row["word"], row["pattern"], row["guess"], row["correct"],
                         row["solved"], row["streak"], row["visible"]), "trace mismatch")
        games[session.persona] = turns
    return games


def label(reader):
    return reader.removesuffix("_fan").replace("_", " ").title()


def screen(title, reader, turn, frame):
    lines = [title, f"{label(reader)}   |   Turn {turn}   |   {frame.solved}/8 solved"
             f"   |   Consecutive misses {frame.streak}/{LIMITS[reader]}", "-" * 68]

    def row(grid, r):
        return "".join(f"[{ch}]" if (r, c) in frame.cells else f" {ch} "
                       for c, ch in enumerate(grid[r]))

    if turn:
        lines.append(fill(f"{frame.word}   {frame.clue}", 68))
        result = f"{frame.guess}   {frame.outcome.upper()}" if frame.guess else "BLANK"
        lines.append(f"Before   {frame.pattern}     Guess   {result}")
        lines.append("")
        lines.append(f"{'Before guess':34}After feedback")
        lines.extend(f"{row(frame.before, r):34}{row(frame.after, r)}" for r in range(9))
        if frame.retry:
            lines.append(f"Retry of turn {frame.retry}")
        for cross in frame.crossings:
            lines.append(f"{cross.letter} in position {cross.position} from "
                         f"{cross.source_word} on turn {cross.source_turn}")
    else:
        lines.append("Opening grid   |   # blocked    . unknown    [ ] active entry")
        lines.extend(row(frame.before, r) for r in range(9))
    if frame.stop:
        end = {"quit": "Quit at miss limit", "solved": "All solved",
               "exhausted": "No more eligible attempts"}[frame.stop]
        lines.append(f"End   |   {end}   |   {frame.skipped} unattempted")
    return "\n".join(lines)


def attempts(puzzle, reader, word):
    play = next(p for p in puzzle["plays"] if p["persona"] == reader)
    return {i: x["guess"] for i, x in enumerate(play["attempts"], 1) if x["word"] == word}


def entry(puzzle, word):
    return next(w for w in puzzle["words"] if w["id"] == word)


def reuse(current, later, update):
    """Find the strongest feature overlap on the next winner for this reader."""
    who, word = update["reader"], update["word"]
    ref = next(r for r in current["contributions"] if r["reader"] == who and r["word"] == word)
    evidence = later["evidence"]
    if ref not in evidence["prior_attempts"]:
        return ["No recorded link to this attempt in the next comparison."]
    effects = evidence["effects"][later["log"]["selection"]["selected"]]
    choices = []
    for slot in later["puzzle"]["words"]:
        effect = effects[f"{who}/{slot['id']}"]
        shared = [k for k in ("group", "answer_type", "length", "context", "cue")
                  if ref[k] and effect["estimates"][k]["key"] == ref[k]]
        choices.append((shared, slot, effect))
    shared, slot, effect = max(choices, key=lambda item: len(item[0]))
    if not shared:
        return ["The next winner has no matching feature for this reader."]
    lines = [f"Next winner   {slot['id']}  {slot['answer']}  |  {slot['clue']}",
             "Shared evidence   " + ", ".join(shared).replace("_", " ")]
    bank = later["search"]["generation"]["bank"]
    for index, fact in enumerate(bank):
        if (fact["answer"], fact["url"]) == (slot["answer"], slot["source"]["url"]):
            count = later["search"]["generation"]["arms"]["guided"]["attempts_by_fact"][index]
            lines.append(f"Search base {fact['base'][who]:.6f}   |   {count} guided placements tried")
            break
    lines.append(f"Slot estimate on this board, including crossing help   "
                 f"{effect['initial']['q']:.6f} -> {effect['current']['q']:.6f}")
    seen = attempts(later["puzzle"], who, slot["id"])
    lines.append("Recorded guesses   " + (", ".join(f"turn {i} {g or '(blank)'}"
                                                    for i, g in seen.items()) or "unattempted"))
    return lines


def placement(generation, key):
    """Read the saved placement order without running a search."""
    layout = generation["candidate_layouts"][key]
    for arm in generation["arms"].values():
        if layout in arm["layout_ids"]:
            path = arm["paths"][arm["layout_ids"].index(layout)]
            return " ".join(generation["bank"][i]["answer"] for i in path)
    raise ValueError("missing placement history")


def lesson(current, later):
    log = current["log"]
    x = log["explanation"]
    u = x["update"]
    who, word = u["reader"], u["word"]
    slot = entry(current["puzzle"], word)
    seen = attempts(current["puzzle"], who, word)
    require(list(seen) == u["turns"] and (list(seen.values())[-1] == slot["answer"]) == u["success"],
            "attempt reference mismatch")
    lines = [f"REVIEWER ONLY   |   Round {log['round']}   |   {log['date']}   |   Includes answers",
             f"{label(who)}   {word}   {slot['answer']}   |   {slot['clue']}",
             "   ".join(f"Turn {i}   {g or '(blank)'}" for i, g in seen.items()),
             f"Selector on this date   {log['selection']['status']}", "", x["summary"], "",
             "Evidence pooled across readers   |   solves / attempted words"]
    for field in ("group", "answer_type", "length", "context", "cue"):
        view = u["after"][field]
        if view["key"]:
            a, b = (u[phase][field]["counts"] for phase in ("before", "after"))
            lines.append(f"{view['key']:<38} {a[0]}/{sum(a)} -> {b[0]}/{sum(b)}")
    lines.extend([f"Base solve estimate   {u['before']['base']:.6f} -> {u['after']['base']:.6f}",
                  "These counts overlap. One attempt alone cannot explain a change.", "",
                  "RECORDED EXPECTATION", x["expectation"]["text"]])
    if later:
        next_log = later["log"]
        follow = next_log["explanation"]["follow_through"]
        require(follow["expectation_digest"] == digest(x["expectation"])
                and current["after"] == later["before"], "broken follow-through")
        decision = next_log["selection"]
        old = decision["original_choice_rescored"]
        new = decision["current"]["winner"]
        generation = later["search"]["generation"]
        lines.extend(["", f"NEXT ROUND   |   {next_log['date']}", *reuse(current, later, u), "",
                      f"Same {decision['candidates']} candidates   |   {decision['status']}",
                      f"Initial pick {old['id'][:8]} now ranks {old['rank']}. "
                      f"Learned pick {new['id'][:8]} ranks 1.",
                      "Placement order from each selector's pick",
                      "Initial    " + placement(generation, old["id"]),
                      "Learned    " + placement(generation, new["id"])])
        margin = decision["margin_over_original"]
        if margin:
            lines.append("First difference vs initial pick   " + margin["criterion"].replace("_", " "))
        lines.append("Forecasts under learned estimates    Initial pick    Selected    Actual")
        for reader in LIMITS:
            actual = next_log["readers"][reader]
            lines.append(f"{label(reader):<36} {old['predicted'][reader]:>8.3f}"
                         f"    {new['predicted'][reader]:>8.3f}       {actual['solved']}"
                         + (" quit" if actual["quit"] else ""))
        lines.extend([follow["text"], "Only the selected board was played."])
    return "\n".join(fill(s, 78, replace_whitespace=False) for s in lines)


def navigate(title, games, reader, turn, once=False):
    while True:
        turns = games[reader]
        require(0 <= turn < len(turns), "turn outside this session")
        print(screen(title, reader, turn, turns[turn]))
        if once:
            return
        print("\nEnter next   b back   0 start   end last   number jump   q quit")
        print("s sports   e entertainment   c current affairs   |   Switch at same turn")
        try:
            command = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return
        if command == "q":
            return
        if command in READERS:
            reader = READERS[command]
            turn = min(turn, len(games[reader])-1)
        elif command in ("", "n"):
            turn = min(turn+1, len(turns)-1)
        elif command == "b":
            turn = max(0, turn-1)
        elif command == "end":
            turn = len(turns)-1
        elif command.isdecimal() and len(command) <= 2 and int(command) < len(turns):
            turn = int(command)
        else:
            print("Choose a command or a turn in this session.")
        print()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="use a saved fictional puzzle")
    source.add_argument("--file", type=Path, help="open a standalone exported puzzle")
    source.add_argument("--puzzle", choices=(*ROUNDS, *FINALS), help="use a private saved puzzle")
    parser.add_argument("--run-id", choices=[RUN_ID])
    parser.add_argument("--reader", choices=tuple(READERS), default="s")
    parser.add_argument("--turn", type=int, default=0)
    parser.add_argument("--once", action="store_true", help="print just one frame")
    parser.add_argument("--lesson", action="store_true", help="review a training round with spoilers")
    args = parser.parse_args(argv)
    if bool(args.puzzle) != bool(args.run_id):
        parser.error("use --run-id together with --puzzle")
    if args.lesson and args.puzzle not in ROUNDS:
        parser.error("--lesson needs a saved training round")
    try:
        if args.puzzle:
            root = Path("runs") / args.run_id
            if args.puzzle in ROUNDS:
                record, later = training(root, int(args.puzzle[-1]), args.lesson)
                if args.lesson:
                    print(lesson(record, later))
                    return 0
            else:
                record = final(root, args.puzzle)
            title = f"{args.run_id}   |   {args.puzzle}"
        else:
            record = {"puzzle": json.loads(read_bytes(DEMO if args.demo else args.file))}
            require(all(w["clue"].isprintable() for w in record["puzzle"]["words"]),
                    "non-printable clue")
            title = "FICTIONAL DEMO" if args.demo else "EXTERNAL PUZZLE   |   Unverified origin"
        games = replay(record)
        title += "   |   " + record["puzzle"]["news_date"]
        navigate(title, games, READERS[args.reader], args.turn, args.once)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, StopIteration) as exc:
        print(f"Cannot replay saved evidence ({exc}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Windows pipes can default to a legacy code page that drops accented clues.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
