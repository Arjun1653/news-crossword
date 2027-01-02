"""Offline demonstration using temporary fictional reports and the real runner."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import fill

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import runner
from crossword.contracts import LIMITS
from stories import story
from test_grid import fixture
from test_runner import create_fixture


def mixed_fixture(root):
    """Alternate the event and transfer templates to exercise changes in the selector."""
    cfg = create_fixture(root)
    names = ("Vera Ruby Holly Helen Jack William Shane Trevor Gavin Terry Lucas Manny Ashton "
             "Barry Potter Murphy Dalia Alex Daryl Bella Austin Anna Martin Jacob Drake").split()
    for n, day in enumerate(cfg.training):
        rows = []
        for i, (entry, first) in enumerate(zip(fixture(), names, strict=True)):
            word = entry.answer.title()
            row = story(word, i, day)
            if (i+n) % 2 == 0:
                row["title"] = f"{first} {word} leaves Albion for Ravens in £4m deal"
                row["body"] = f"{first} {word} joined Ravens from Albion. " + row["body"]
            rows.append(row)
        runner.write(root / f"{day}.json", rows)
    return cfg


def show(log):
    explanation = log["explanation"]
    scores = "  |  ".join(f'{p.removesuffix("_fan").replace("_", " ")} {log["readers"][p]["solved"]}/8'
                           + (" (quit)" if log["readers"][p]["quit"] else "") for p in LIMITS)
    print(f'\nROUND {log["round"]}  |  {scores}')
    print("-" * 78)
    follow = explanation["follow_through"]
    if follow:
        check = follow["selection"]
        print(fill(f'Checking round {follow["round"]}. {follow["text"]}', 78))
        print(f'Forecast for {follow["reader"].replace("_", " ")}  |  '
              f'initial choice rescored {check["initial_rescored"]:.2f}  |  '
              f'selected {check["selected"]:.2f}\n')
    print(fill(explanation["summary"], 78))
    print(fill(explanation["expectation"]["text"], 78))


if __name__ == "__main__":
    print("FICTIONAL REPORTS  |  Sports, entertainment and current affairs")
    print("One shared puzzle each day. The target is five or six solves per reader.")
    print("All alternatives have forecasts only. Scores on different dates cannot establish cause.")
    with TemporaryDirectory() as temp:
        data = Path(temp)
        config = mixed_fixture(data)
        out = data / "runs" / "demo"
        runner.train(config, data, out, out / "submission")
        for line in (out / "improvement.jsonl").read_text(encoding="utf-8").splitlines():
            show(json.loads(line))
