# News Crossword

Can one crossword give three different readers a way into the day's news? A sports fan might recognise an opening clue, then use a crossing letter to work out an unfamiliar film title.

This Python project investigates that question using a creator, three fixed readers and an independent referee. The goal is to make difficulty measurable for each reader, with an explanation for the creator's next decision.

[Design and evaluation plan](docs/design.md)

## Run locally

Use Python 3.11 or newer from the repository root. The engine uses the standard library. Run the offline tests first. They include a five-round rehearsal, interruption and recovery, and paired evaluation on synthetic stories.

```sh
python -m unittest discover -s tests -v
```

To try the development board, fetch the dated articles in [the development source list](config/development.sources.json) or supply a local snapshot. The collector needs network access and depends on the publisher still serving readable article pages. Check its failure report and inspect the resulting text before using it. It refuses to overwrite existing snapshots.

```sh
python -m crossword collect
python -m crossword preflight --config config/run.json
python -m crossword dev
```

The development command writes the puzzle and separate private trace to `runs/`. The initial clue provider masks a supported term in a headline or a short passage. A limited reader vocabulary and term-based recall make this a simulation, not a human difficulty benchmark.

## Data and experiments

Put one UTF-8 JSON array per date in `data/YYYY-MM-DD.json`. Each item needs exactly five string fields.

| Field | Meaning |
|---|---|
| `title` | Original headline |
| `url` | Canonical HTTPS publisher link |
| `published_at` | Original ISO 8601 timestamp with time zone |
| `topic` | `sports`, `entertainment`, `current_affairs` or `other` |
| `body` | Readable article text with paragraph breaks |

Supply more than eight distinct stories for each day, with all three interests represented. Source access, topic labels and completeness need editorial review. The length and duplicate checks alone cannot establish these. The public repository excludes article text, answer keys, local traces and experiment outputs.

Set the date split in [the configuration](config/run.json) before training. The collector handles the development date only. Provide the five training snapshots separately and keep the three evaluation dates unseen until the creator is frozen.

```sh
python -m crossword train --config config/run.json --run-id official
python -m crossword evaluate --run-id official --submission-date 2027-01-03
```

The second command needs all three evaluation snapshots and a submission date matching the configuration. Use a new run ID for a changed experiment. Repeating an unchanged run reuses verified checkpoints. Compare the original and learned versions in `runs/official/comparison.json` after evaluation.

**Current status.** The five training rounds completed. Ten of fifteen reader sessions solved five or six entries. The learned ranking selected a different candidate from the initial ranking on three of the five days. Held-out improvement has yet to be measured.
