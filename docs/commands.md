# Command guide

[Start with the evaluator walkthrough](../README.md) · [Read the technical design](design.md)

All commands run from the repository root. Use Python 3.11+ with the standard library. For a clean environment, run `python -m venv .venv` and use the interpreter at `.venv/Scripts/python.exe` on Windows or `.venv/bin/python` on macOS and Linux. Keep the source files and their LF line endings intact because the engine checks their hashes.

| Available inputs | What you can run |
|---|---|
| Repository alone | [Offline exercises](#offline-exercises), `python -B review.py`, `python -B review.py --compare` and the full tests |
| Five supplied files | [Verify the submission](../README.md#check-the-submission) and replay any one exported puzzle |
| A reviewed development snapshot | [Generate a board and audit the readers](#development-news) |
| Original private archive | [Replay, omit a lesson or verify the frozen experiment](#original-run) |

## Offline exercises

### Replay a saved puzzle offline

Start with the fictional example included in the repository. This opens an empty grid in the terminal.

~~~sh
python -B replay.py --demo
~~~

Press **Enter** to advance one guess. Type **5** and press Enter, then switch between **s** (sports), **e** (entertainment) and **c** (current affairs). Each reader sees the same puzzle and keeps their own confirmed letters. Switching keeps the turn number or stops at the new reader's last turn if earlier. Use **b** to step back, **0** to restart the view, **end** for the stopping point and **q** to exit.

The left grid shows the letters available before the guess. The right grid adds letters only after a correct answer. Brackets mark the active word. Each new crossing identifies the earlier turn that supplied it. A blank is an attempt. An unattempted word has no recorded guess at all.

If you have an exported puzzle with its three plays, open it directly. Replace the path with your copy. This checks the board and moves but cannot establish where an external file came from.

~~~sh
python -B replay.py --file final-1.json
~~~

### Watch five fictional rounds offline

```sh
python tests/demo_explanations.py
```

This runs the creator, three fixed readers and the learning loop in a temporary directory. The fictional stories alternate exhibition and transfer clues to exercise different choices. The demo needs no downloads, API keys or previous runs. It prints the scores, one estimate traced to a turn, the next expectation and what actually happened. It removes its temporary files when it exits.

Watch the transition from round two to three. The creator expects a higher forecast closer to target. On the next date the initial choice forecasts 5.96 solves for the sports fan under the updated model. The selected board forecasts 5.73. Both estimates fall inside the target, so no higher forecast can reduce the gap further. The log marks the expected change as unavailable. Only the selected board has observed scores.

For a second case, run `python -m unittest discover -s tests -p test_explanation.py -v`. A controlled choice shows how improving one reader's forecast can lose the joint decision. See [how to check a lesson](design.md#checking-a-lesson) for the links between public turns, estimates, search and play. These examples test the explanation mechanism. They do not measure performance on unseen news.

### Inspect a one-cue change

Run `python -m unittest discover -s tests -p test_wording.py -v` for an offline example. On a fixed grid the creator can remove “from Albion” from “Vera who moved from Albion to Ravens”. The tests show how previous results change which two edits it constructs, how one edit can help one reader and hurt two others in the forecast, and when it keeps the full clue.

In the private creator JSON, open `search.generation.rendering.decisions`. Pick a layout and compare its `parent` with an entry in `edits`. Use the zero-based `pair` index in `rendering.pairs` to see both clues, the removed phrase and the locations of the surviving details. These are pre-play estimates. Only the selected puzzle goes to the readers.

The last example’s private JSON requires a generated preview. The tests above use invented inputs.

## Rehearse the frozen comparison

Run the full fictional experiment offline in a temporary directory.

~~~sh
python tests/demo_rehearsal.py
python tests/check_calibration.py
~~~

The first command runs five training rounds, locks six pools and twelve decisions, then plays each configuration and audits both pools. The second compares two forecasts on identical boards using fictional reports. Add `--development` to the second command to include the local July snapshot. Neither script reads the reserved training or evaluation news.

### Compare earlier versions on invented news

This optional historical experiment is separate from the short reviewer demo. Use a full Git checkout with the previous release in its history. From the repository root, use new run IDs for each pair. The reference command extracts the exact earlier tree into a temporary folder. Each version generates its own copy of the same invented reports under `runs/`. Each complete pair includes two full training runs and a census of every distinct board in twelve pools.

~~~sh
python tests/compare_reliability.py reference 41 --run-id old41
python tests/compare_reliability.py candidate 41 --run-id new41
python tests/measure_reliability.py old41 new41
~~~

Repeat for 11 and 23 (development) or 53 (verification). For 67 the earlier version stops before scoring because one placement extends an existing word. Preserve that interrupted folder. To reproduce the separate diagnostic, use `guarded-reference 67 --run-id guarded67` and `candidate 67 --run-id new67` with the first script, then run `python tests/measure_reliability.py guarded67 new67 --guarded`. The diagnostic applies only the placement check and its corresponding source pin to the disposable copy.

The measurement script checks version locks, histories and common inputs. In the reference rows, `revised` shows what the new selector would have chosen given the exact earlier training plays and evaluation boards. The candidate rows include the effects of its own training and generation. See [results and limitations](design.md#creator-comparison-on-fictional-news). Keep generated records private.

Run `python tests/check_diversity.py new41 41` to isolate rotation on the candidate's saved training history. This offline diagnostic recreates the invented reports in a temporary directory, checks that the neutral placements match and fixes all three alternative decisions before play. It leaves the original experiment unchanged.

## Development news

### Run the development puzzle

To try the development board, fetch the dated articles in [the development source list](../config/development.sources.json) or supply a local snapshot. The collector needs network access and depends on the publisher still serving readable article pages. Check its failure report and inspect the resulting text before using it. It refuses to overwrite existing snapshots.

```sh
python -m crossword collect
python -m crossword preflight --config config/run.json
python -m crossword create
python -m crossword audit-player
```

The creator command uses only the development snapshot. It produces three local files under `runs/previews/creator/` with the date in the filename.

- Open the HTML proof to reveal the grid and check individual clues against the source paragraphs. It contains answers and private news text.
- The masked JSON contains only cells and slots.
- The other JSON records the initial state, ranking, reason for selection, source locations, discarded proposals and pool digest.

### Inspect the readers

Open `runs/previews/player/review.html` after running `audit-player`. It shows the three readers on the same development puzzle. Expand a move to see the confirmed letters, candidate scores, tentative alternatives and their sources. When a crossing may distinguish two answers the replay identifies the position and the competing words. Each move is also scored with the letters hidden and with only headlines available, holding the earlier feedback fixed. The audit fails if replacing inaccessible text and reversing the pool changes the memory or the decisions.

The private directory also contains `puzzle.json` with the three plays, `trace.json` with the evidence and `manifest.json` with the player fingerprint. Keep all of these files private. The audit reads only development news and performs no learning.

### Inspect what the creator can observe

Run `python -m crossword dev` with the development snapshot. The creator selects one board before play. The command writes five private files under `runs/previews/` without updating the creator.

| File | Contents |
|---|---|
| `dev.json` | The puzzle, answer key and three public play records |
| `dev.accessibility.json` | Pre-play answer types, primary cues, length, context, support counts and base estimates for the chosen board |
| `dev.crossings.json` | Creator rivals, directed letter values, predicted assistance, visible letters, retries and ambiguity warnings |
| `dev.observations.json` | Reconstructed patterns, crossing sources, retries, streaks and one outcome per reader and word |
| `dev.trace.json` | Private diagnostics including the solver's candidate lists and confidence |

To check a retry, find its `previous_turn` in the same reader's attempts. Each `new_letters` entry identifies the intervening correct submission and the position it revealed. A word with no attempts has a `null` outcome and contributes no evidence. The learner uses only the creator's own features and the reconstructed observations.

### Check how feedback affects the next choice

Run `python -m unittest discover -s tests -p test_generation.py -v` to isolate answer generation. Two fictional histories have the same overall success counts. Swapping which type of answer succeeded changes the first fact tried and the resulting candidate set. Both searches use the same neutral exploration. The comparison finishes before selection or play.

To inspect a development search, open `search.generation` in the creator's private evidence JSON. The [search guide](design.md#guided-answer-search) explains the fact indices, projected scores, search limits and discarded proposals. The development command always starts from empty evidence.

Run `python -m unittest discover -s tests -p test_routes.py -v` to isolate grid placement. The same eight answers, clues and base estimates are used twice. Only the fictional retry outcomes change. The third placement tried changes, and the neutral search repeats exactly. A separate fixture shows three readers with different possible starting words on the same grid.

To check whether a predicted crossing actually appeared, compare `routes.planned` and `routes.observed` in a new development baseline manifest. Check the source turn, visible letter, next target attempt and stop reason. A letter can appear without a later guess. Even a correct guess after the letter appears does not prove the reader needed it.

Run `python -m unittest discover -s tests -p test_accessibility.py -v` offline. One example holds all eight parent estimates fixed and reverses which cue has more successful attempts. The two fictional boards swap rank without playing either one. Another example checks that a retry counts just once and an unreached clue adds no evidence.

The development preview starts with no previous observations, so the creator uses exposure and answer type to set its initial forecasts. The [scoring rules](design.md#learning-from-attempted-words) explain how the synthetic rehearsal updates them.

Run `python -m unittest discover -s tests -p test_recovery.py -v` to see how the timing of a new letter changes the evidence. In a fictional example, SINGER and DANCER share their last R. Only SINGER starts with S. The tests also cover a reader quitting with a useful letter available, and two readers independently submitting the same wrong answer.

### Compare two selectors without playing the alternatives

Run `python -m unittest discover -s tests -p test_selection.py -v`. In the two-layout example each fictional reader solves two words and leaves two blanks. Switch which clue categories succeeded, keeping the same totals and the same two boards. Watch for the change in the worst reader's predicted distance from 5–6.

| Earlier successes | Layout with APPLE | Layout with GARDEN | Selected layout |
|---|---:|---:|---|
| Event clues | 0.117 | 0.154 | APPLE |
| Surname clues | 1.707 | 1.623 | GARDEN |

These are predicted distances. Smaller is better. Neither layout is played in this test. A separate test keeps all eight words and clues fixed and changes only the fictional retry counts.

For a development example, run `python -m crossword create`. The private HTML proof shows the predicted scores and what settled the choice. Open `selection` in the accompanying JSON for the two winners, runners-up, margins and all tied leaders. Both selectors start empty in this preview. See [how to read a comparison](design.md#comparing-two-selectors) for the evidence available after earlier rounds.

### Reproduce the integration baseline

With the 15 July 2024 development snapshot in place, run this command twice from the repository root using the same checkout and Python version.

~~~sh
python -m crossword baseline --run-id my-baseline
~~~

The first invocation reports `created`. It uses seed 1703 and empty creator counts, selects one puzzle, then plays it with three fresh readers. Each reader repeats the same puzzle with hidden article bodies replaced and source order reversed. A change in the projected news, memory, moves or private trace fails the check.

The second invocation reports `verified` only if the locked inputs, regenerated choice, all ordered guesses and diagnostic evidence agree. It writes nothing. Inspect `runs/my-baseline/manifest.json` for the fingerprints. The same directory holds `masked.json`, `puzzle.json` with public plays and answers, and a separate private `trace.json`. If you have the external format checker, run it on `puzzle.json`. Keep the entire directory private.

Restore the original version and inputs to verify an existing run. Use a fresh ID for a new development check after a creator change or an interrupted write. A new ID cannot bypass the player freeze. Disposable previews under `runs/previews/` can be regenerated independently.

## Data and experiments

Put one UTF-8 JSON array per date in `data/YYYY-MM-DD.json`. Each item needs exactly five string fields.

| Field | Meaning |
|---|---|
| `title` | Original headline |
| `url` | Canonical HTTPS publisher link |
| `published_at` | Original ISO 8601 timestamp with time zone |
| `topic` | `sports`, `entertainment`, `current_affairs` or `other` |
| `body` | Readable article text with paragraph breaks |

Supply more than eight distinct stories for each day, with all three interests represented. At least eight different reports must yield usable entries. If the creator cannot make a board, expand the reviewed same-day manifest in a separate data directory before locking an experiment. Source access, topic labels and completeness need editorial review. The length and duplicate checks alone cannot establish these. The public repository excludes publisher text, official answer keys, local traces and experiment outputs.

For your own fictional dates, copy [the configuration](../config/run.json) into `fictional.json`, set a new development date and supply a `fiction/` directory of dated snapshots with five chronological training days followed by three evaluation days including the day before submission. Use a fresh run ID. The lock command lets you inspect the choices before scoring. Evaluation can also prepare the lock itself.

~~~sh
python -m crossword train --config fictional.json --data fiction --run-id rehearsal
python -m crossword lock-evaluation --config fictional.json --data fiction --run-id rehearsal --submission-date 2010-01-10
python -m crossword evaluate --config fictional.json --data fiction --run-id rehearsal --submission-date 2010-01-10
~~~

Resume by repeating the same command with the same inputs. Inspect `runs/rehearsal/comparison.json` for the four configurations and `pool-audit.json` for the separate census. Only D supplies the three final puzzles in the run's private submission folder. The rehearsal runner refuses the reserved project dates. The sample commands assume 2–6 January 2010 for training, 7–9 January for evaluation and 10 January for submission. Use 1 January as the development date. Use the year 2010 in all fields.

## Original run

**Requires private data.** These commands document the experiment and its recovery steps. They are unnecessary for the public demo or the five-file check. The official training, lock and scoring commands have already completed. Do not run the lock command after scoring.

### Inspect the private run

The following commands require the original local evidence. The separate launcher keeps the sealed engine unchanged. It reads the saved records without fetching news, calling the player, updating the creator or writing files.

~~~sh
python -B replay.py --run-id adaptive-v2 --puzzle final-1
python -B replay.py --run-id adaptive-v2 --puzzle final-3 --reader s --turn 8 --once
python -B replay.py --run-id adaptive-v2 --puzzle round-1 --reader s --turn 7 --once
python -B replay.py --run-id adaptive-v2 --puzzle round-1 --lesson
~~~

Use `round-1` through `round-5` or `final-1` through `final-3`. On the first final puzzle, compare the sports reader's turns 4 and 7. Both had crossing letters available. One guess succeeded and the other was blank. The final sports session on the third puzzle ends at the miss limit with five solves.

**Reviewer mode reveals answers.** Use `--lesson` on a training round to follow the logged attempt into the pooled estimates and the next day's search. Compare the two selectors' placement orders, forecasts and the played result. The initial pick is rescored under the same learned estimates. Only the chosen board has observed scores. Overlapping feature counts share evidence, so the comparison cannot isolate the effect of a single guess. Round five ends with its untested expectation.

### What changes if the creator misses one round of feedback?

From the original private run, try building round four without round two. The creator still sees the recorded outcomes from rounds one and three. It uses the same news, seed and placement budget. The command then restores round two in memory and checks the entire search, both rankings, supporting evidence and winner against the original lock.

~~~sh
python -B omit_lesson.py --run-id adaptive-v2 --puzzle round-4 --omit-round 2
python -B omit_lesson.py --run-id adaptive-v2 --puzzle final-1 --omit-round 5
~~~

Choose an earlier training round for any target from `round-2` through `round-5`. To omit round five, use one of `final-1` through `final-3`. These targets require the completed evaluation and use its locked learned generator and selector (D). No command here plays a board or writes to the run.

Read the opening preferences first. Then check whether the original winner survived in the new pool. If it disappeared, the change started during construction. The margin shows the first criterion separating each winner from its own runner-up. Margins on different criteria have different units. Equal winners are valid. These comparisons measure sensitivity to saved feedback. Later plays stay fixed, so the comparison cannot tell us what readers would have done on the alternative boards.

**Keep the output private.** It reveals answers. Add `--json` for the full counts, fact estimates, ordered candidate IDs, membership differences, winning grids, clues and verification digests. Without the private run, exercise the same workflow on fictional reports with `python -B -m unittest discover -s tests -p test_omit_lesson.py -v`.

### Official training

This command requires the exact private snapshots for 14–18 December 2026 and the approved `config/run.json`. The earlier implementation used these dates for regression. The revised run started with empty evidence. Use the fictional rehearsal above to exercise the workflow without private inputs.

~~~sh
python -B -m crossword train --config config/run.json --run-id adaptive-v2 --official-training
~~~

The flag applies to training only. Both evaluation commands remain restricted to rehearsals. Keep the engine, Python version and input files unchanged. After an interruption, repeat the same command with the same ID. It checks the manifest, pre-play commitments and completed rounds before continuing. A completed run verifies the freeze without new games. Investigate any mismatch before proceeding.

Within the private run directory, `selections/` records each choice before play. Each `rounds/<n>.json` contains the export under `content.puzzle` and the decision and update evidence alongside it. The five entries in `improvement.jsonl` match the copy in the run's own `submission/` directory. `frozen.json` binds both states to the manifest, rounds and log.

The readers scored five or six in 10 of 15 training sessions. Two sessions ended at the miss limit, including one with five solves. The training scores alone cannot establish improvement on unseen dates.

### Lock the official evaluation before play

This step requires the verified private training run and the three reviewed snapshots. The separate launcher keeps the trained package byte-identical. From the repository root, run

~~~sh
python -B lock_evaluation.py --run-id adaptive-v2 --submission-date 2027-01-03
~~~

Before search, the launcher checks the training freeze, dates and hashes of all three inputs. A and C share the initial generator's pool. B and D share the learned generator's pool. The engine records both rankings, the choices and every distinct visible board ID for the later census. The private `choices/commit.json` binds the aggregate `evaluation.json` manifest. An interrupted lock can resume with the same command. Repeating a complete lock before scoring checks it without generating new pools or playing any puzzles.

The dated inputs came from The Guardian, The Indian Express and India Today. Coverage varied by day. We expanded the first and third dates after the initial reports yielded too few usable facts. Before generation we excluded a flagged article ending, a political designation mistaken for a personal name and a headline typo that carried into the clue. The same reviewed news was used in all four conditions on each date. These dates have now been scored. Keep article text and experiment records private.

### Score or verify the official comparison

This command requires the original private run and the exact pre-play commitment. Once scoring has started, use this command for recovery or verification.

~~~sh
python -B score_evaluation.py --run-id adaptive-v2 --submission-date 2027-01-03
~~~

The launcher verifies the training freeze, source fingerprints, rankings and complete lock before play. It resumes from saved decisions and completed audit pools. A completed run verifies without new games. Preserve the files and investigate any mismatch.

Within the private run, `comparison.json` records all 36 reader results and five paired comparisons. Only D supplies `submission/final-1.json` through `final-3.json`. After those files are fixed, the runner audits every distinct visible board in each pool with fresh readers. The 171 diagnostic sessions in the 57-board census are separate from the nine official D sessions. See `pool-audit.json` for the equally weighted date averages.
