"""Matched development diagnostics only. Never read a training or evaluation snapshot."""
import argparse
from dataclasses import replace
from math import fsum, sqrt
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import learning
from crossword.contracts import Config, LIMITS
from crossword.creator.crossings import project
from crossword.creator.select import rank
from crossword.engine import prepare
from crossword.evaluation import visible
from crossword.freeze import DEVELOPMENT
from crossword.game import play_all, sessions
from crossword.observations import observe
from demo_explanations import mixed_fixture
from test_runner import create_fixture


def forecasts(board, edges):
    prior = learning.profile({}, board)
    predictions = {}
    for field in ("raw", "base"):
        predictions[field] = {}
        for name in LIMITS:
            bases = {s.id: prior[f"{name}/{s.id}"][field] for s in board.slots}
            projection = project(edges, bases, .25)
            predictions[field][name] = {key: row["q"] for key, row in projection.items()}
    return predictions


def panel(label, config, root, dates, seeds, original):
    # This control only changes construction. Both forecasts use exactly the same boards.
    locked = {}
    policy = (lambda tags: .5) if original else learning.anchor
    for day in dates:
        for seed in seeds:
            with patch.object(learning, "anchor", policy):
                pool, entries, boards, _ = prepare(replace(config, seed=seed), day, root)
                ranking = rank(boards, entries, {})
            for row in ranking:
                board = boards[row["id"]]
                key = visible(board)
                if key not in locked:
                    locked[key] = pool, board, forecasts(board, row["edges"])

    scores = {"raw": [], "base": []}
    for pool, board, predictions in locked.values():
        plays, _ = play_all(board, sessions(pool))
        for session in observe(board, plays):
            for model, table in predictions.items():
                q = table[session.persona]
                error = fsum(q.values()) - session.summary()["solved"]
                brier = [(q[w.word] - w.solved)**2 for w in session.words if w.solved is not None]
                scores[model].append((session.persona, error, brier))

    print(label, seeds, "original" if original else "calibrated", len(locked), "distinct boards")
    for model, rows in scores.items():
        for reader in ("all", *LIMITS):
            subset = [(e, b) for p, e, b in rows if reader in ("all", p)]
            errors = [e for e, _ in subset]
            squares = [v for _, b in subset for v in b]
            print(f"  {model:4} {reader:20} MAE {mean(map(abs, errors)):.4f} "
                  f"bias {mean(errors):+.4f} RMSE {sqrt(mean(e*e for e in errors)):.4f} "
                  f"Brier {mean(squares):.4f} attempted {len(squares)}/{8*len(errors)}",
                  flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true", help="also use the local July snapshot")
    args = parser.parse_args()
    for original in (True, False):
        if args.development:
            config = Config.load("config/run.json")
            if config.development != DEVELOPMENT:
                raise ValueError("expected the pinned development date")
            for seeds in ((1703, 1704, 1705), (1706,)):
                panel("development", config, Path("data"), [DEVELOPMENT], seeds, original)
        for fixture in (create_fixture, mixed_fixture):
            with TemporaryDirectory() as folder:
                data = Path(folder)
                config = fixture(data)
                for seed in (47, 83):
                    panel(fixture.__name__, config, data, config.training, [seed], original)
