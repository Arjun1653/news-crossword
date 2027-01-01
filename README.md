# News Crossword

Can one crossword give three different readers a way into the day's news? A sports fan might recognise an opening clue, then use a crossing letter to work out an unfamiliar film title.

This Python project investigates that question using a creator, three fixed readers and an independent referee. The goal is to make difficulty measurable for each reader, with an explanation for the creator's next decision.

[Design and evaluation plan](docs/design.md)

## Run locally

Use Python 3.11 or newer from the repository root. The engine uses the standard library. Run the offline tests first. They include a five-round rehearsal, interruption and recovery, and paired evaluation on synthetic stories.

```sh
python -m unittest discover -s tests -v
python -m crossword probe-player
```

The probe needs no news downloads. Watch the real solver respond when a fictional guest's name changes inside one article, then when the name appears in a headline. A second example shows why two different crossing letters can carry different amounts of information. The Cedar Cup example compares recalling two participants with remembering who scored. Only the reader with access to the sports article can retrieve their names.

To try the development board, fetch the dated articles in [the development source list](config/development.sources.json) or supply a local snapshot. The collector needs network access and depends on the publisher still serving readable article pages. Check its failure report and inspect the resulting text before using it. It refuses to overwrite existing snapshots.

```sh
python -m crossword collect
python -m crossword preflight --config config/run.json
python -m crossword create
python -m crossword audit-player
```

The creator command uses only the development snapshot. It produces three local files under `runs/creator/` with the date in the filename.

- Open the HTML proof to reveal the grid and check individual clues against the source paragraphs. It contains answers and private news text.
- The masked JSON contains only cells and slots.
- The other JSON records the initial state, ranking, reason for selection, source locations, discarded proposals and pool digest.

### Inspect the readers

Open `runs/player/review.html` after running `audit-player`. It shows the three readers on the same development puzzle. Expand a move to see the confirmed letters, candidate scores, tentative alternatives and their sources. When a crossing may distinguish two answers the replay identifies the position and the competing words. Each move is also scored with the letters hidden and with only headlines available, holding the earlier feedback fixed. The audit fails if replacing inaccessible text and reversing the pool changes the memory or the decisions.

The private directory also contains `puzzle.json` with the three plays, `trace.json` with the evidence and `manifest.json` with the player fingerprint. Keep all of these files private. The audit reads only development news and performs no learning.

Use `python -m crossword dev` for a separate run with the three simulated readers. The creator never tries boards against those readers during selection.

## Data and experiments

Put one UTF-8 JSON array per date in `data/YYYY-MM-DD.json`. Each item needs exactly five string fields.

| Field | Meaning |
|---|---|
| `title` | Original headline |
| `url` | Canonical HTTPS publisher link |
| `published_at` | Original ISO 8601 timestamp with time zone |
| `topic` | `sports`, `entertainment`, `current_affairs` or `other` |
| `body` | Readable article text with paragraph breaks |

Supply more than eight distinct stories for each day, with all three interests represented. At least eight different reports must yield usable entries. If the creator cannot make a board, expand the reviewed same-day manifest in a separate data directory before locking an experiment. Source access, topic labels and completeness need editorial review. The length and duplicate checks alone cannot establish these. The public repository excludes article text, answer keys, local traces and experiment outputs.

## Reproduction

Version 0.4 adds associative recall, crossing decisions and supported guesses to the revised player. The creator is unchanged from version 0.3. The original five training days on `main` used different versions of both. Their results apply only to that experiment. Use a new run ID and fresh checkpoints for a revised experiment. Keep evaluation news unseen until that experiment is frozen.

Set dates in [the configuration](config/run.json) before training. The collector handles the development date only. Provide five separate training snapshots. Run evaluation only after the three evaluation snapshots are ready and the submission date matches the configuration.

```sh
python -m crossword train --config config/run.json --run-id revision
python -m crossword evaluate --run-id revision --submission-date 2027-01-03
```

Repeating an unchanged run reuses verified checkpoints. The comparison is saved to `runs/revision/comparison.json` after evaluation. No held-out results are claimed for this revision.
