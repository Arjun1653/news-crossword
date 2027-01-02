"""Exploratory fictional replay holding training fixed and omitting only guided rotations."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crossword import runner
from crossword.creator.select import rank
from crossword.engine import prepare
from crossword.evaluation import summary, visible
from crossword.game import play_all, sessions
from crossword.validation import require
from fictional_news import DEVELOPMENT, VERIFICATION, scenario
from measure_reliability import inspect


def contrast(out, sequence):
    saved = inspect(out)
    plan = runner.verified(out / "evaluation.json")
    state = runner.read(out / "frozen.json")["learned"]
    pending = []
    with TemporaryDirectory() as tmp:
        data = Path(tmp)
        cfg = scenario(data, sequence)
        for dates, snapshots in zip((cfg.training, cfg.evaluation), saved["inputs"][:2], strict=True):
            inputs = runner.fingerprint(cfg, data, dates)
            require(inputs["snapshots"] == snapshots and inputs["settings"] == saved["inputs"][2],
                    "wrong fictional sequence")
        for i, date in enumerate(cfg.evaluation, 1):
            saved_choice = runner.verified(out / "choices" / f"{i}-learned.json")
            limit = cfg.search_budget + 1
            with (patch("crossword.creator.grid.DIVERSITY_PERIOD", limit),
                  patch("crossword.creator.generation.DIVERSITY_PERIOD", limit)):
                pool, entries, boards, search = prepare(cfg, date, data, generation_state=state)
            arms = search["generation"]["arms"]
            require(not arms["guided"]["diverse_starts"] and
                    arms["neutral"] == saved_choice["search"]["generation"]["arms"]["neutral"],
                    "rotation control failed")
            winner = rank(boards, entries, state)[0]["id"]
            sets = {tuple(sorted(e.answer for e in b.entries)) for b in boards.values()}
            control = dict(sets=len(sets), unique=len({visible(b) for b in boards.values()}))
            pending.append((pool, boards[winner], control, winner == plan["dates"][date]["learned"]["ids"]["D"]))

    # Score only after all three alternative decisions have been fixed.
    results = []
    for row, (pool, board, control, same) in zip(saved["rows"], pending, strict=True):
        plays, _ = play_all(board, sessions(pool))
        scores = summary(plays)
        results.append(dict(day=row["day"], same_winner=same,
                            rotation={k: row[k] for k in ("hits", "quits", "sets", "unique")},
                            disabled=dict(control, hits=scores["hits"], quits=scores["quits"])))
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("candidate")
    cli.add_argument("sequence", type=int, choices=DEVELOPMENT + VERIFICATION)
    flags = cli.parse_args()
    out = runner.run_path(Path("runs"), flags.candidate) / "experiment"
    print(json.dumps(contrast(out, flags.sequence), indent=2))
