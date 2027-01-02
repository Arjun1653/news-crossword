"""Run either reviewed tree on identical synthetic reports, with fresh private output."""
import argparse
from dataclasses import asdict
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import runner
from crossword.contracts import Config
from fictional_news import DEVELOPMENT, VERIFICATION, scenario

REFERENCE = "8f6380e6ceb7b43c5b69c236b2f534646f300169"


FROZEN = "867fd19834ef5df9f8368d698e2de216b61b8c5b7356e62e62dcc9f8eeae76af"
GUARDED = "e90138e1084416bd7b2dc97cdcc3d7c757f15aaa32306442cc26e91d3a7ca936"


def placement_control(folder):
    """Secondary diagnostic only. Apply just the placement fix to a temporary archive."""
    grid = Path(folder) / "crossword/creator/grid.py"
    pin = Path(folder) / "crossword/freeze.py"
    line = b"            if board[y, x] != letter:"
    guard = b"""            # A new run may cross existing words, but cannot swallow an
            # existing run in the same direction (for example SEA in SEALS).
            if i and (y-dr, x-dc) in board:
                return
"""
    if grid.read_bytes().count(line) != 1 or pin.read_bytes().count(FROZEN.encode()) != 1:
        raise ValueError("unexpected control source")
    grid.write_bytes(grid.read_bytes().replace(line, guard + line))
    pin.write_bytes(pin.read_bytes().replace(FROZEN.encode(), GUARDED.encode()))


def exercise(root):
    config = Config.load(root / "config.json")
    out = root / "experiment"
    args = config, root / "fiction", out, out / "submission"
    steps = runner.train(*args)
    plan = runner.evaluate(*args, config.submission, lock_only=True)
    print(root.name, "training", [list(row["scores"].values()) for row in steps],
          "census", [v["audit"]["unique"] for row in plan.values() for v in row.values()], flush=True)
    report = runner.evaluate(*args, config.submission)
    print(root.name, {k: v["hits"] for k, v in report["totals"].items()}, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("version", choices=("reference", "guarded-reference", "candidate"))
    cli.add_argument("sequence", type=int, choices=DEVELOPMENT + VERIFICATION)
    cli.add_argument("--run-id", required=True)
    flags = cli.parse_args()
    root = runner.run_path(Path("runs"), flags.run_id)
    root.mkdir(parents=True, exist_ok=False)
    config = scenario(root / "fiction", flags.sequence)
    runner.write(root / "config.json", asdict(config))
    if flags.version == "candidate":
        exercise(root)
        return

    # This harness comes from the new tests. The child imports only the archived
    # engine, including the old player and analysis locks.
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "reference.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), REFERENCE], check=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)
        if flags.version == "guarded-reference":
            placement_control(folder)
        script = ("import sys; from pathlib import Path; "
                  "sys.path.append(sys.argv[1]); from compare_reliability import exercise; "
                  "exercise(Path(sys.argv[2]))")
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script,
                        str(Path(__file__).resolve().parent), str(root.resolve())],
                       cwd=folder, check=True)


if __name__ == "__main__":
    main()
