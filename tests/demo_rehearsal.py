"""End-to-end offline rehearsal. Everything in this demo is fictional and temporary."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import runner
from crossword.freeze import SEED
from demo_explanations import mixed_fixture


def rehearsal_fixture(root):
    cfg = replace(mixed_fixture(root), seed=SEED, search_budget=24000)
    names = ("Rosa Adam Drake Shaun Lloyd Naomi Jay Kia Heidi Liam Peter Maeve Sanjay "
             "Priya Emma Sasha Alice Morgan Louise Rose Jude Oliver Ali Greg Owen").split()
    for offset, day in enumerate(cfg.evaluation):
        path = root / f"{day}.json"
        rows = runner.read(path)
        for i, (row, first) in enumerate(zip(rows, names, strict=True)):
            if (i + offset) % (offset + 2) == 0:
                word = row["title"].split()[0]
                row["title"] = f"{first} {word} leaves United for Eagles in £6m deal"
                row["body"] = f"{first} {word} joined Eagles from United. " + row["body"]
        runner.write(path, rows)
    return cfg


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        cfg = rehearsal_fixture(root)
        out = root / "runs" / "demo"
        args = cfg, root, out, out / "submission"
        print("FICTIONAL REHEARSAL")
        for row in runner.train(*args):
            print("Round", row["round"], row["scores"])
        plan = runner.evaluate(*args, cfg.submission, lock_only=True)
        for day, pools in plan.items():
            print(day, "locked boards per generator",
                  {k: v["audit"]["unique"] for k, v in pools.items()})
        result = runner.evaluate(*args, cfg.submission)
        for arm, data in result["totals"].items():
            print(arm, f'{data["hits"]}/9 in band, mean gap {data["mean_distance"]:.3f}, '
                       f'{data["quits"]} quits')
        for key, row in result["contrasts"].items():
            print(key, "hit change", row["hits"], "same boards", len(row["same_boards"]))
        print("Mean rates across dates", runner.read(out / "pool-audit.json")["mean_by_date"])
