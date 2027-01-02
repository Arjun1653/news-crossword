# News Crossword

Can one news crossword challenge a sports fan, an entertainment fan and a current affairs reader equally? Each plays the same connected **9 × 9 grid with eight answers**. The creator aims for **five or six solves per reader**. Seven or eight means the puzzle was too easy.

On three held-out news dates, the trained creator reached that range in **7 of 9 games**, up from **2 of 9**. Changing which puzzles it generated accounted for all five extra hits. Changing the ranking alone added none.

[Run the demo](#run-the-demo) · [How it learns](#how-it-learns) · [Results](#results-on-held-out-news) · [Check the submission](#check-the-submission) · [Technical design](docs/design.md)

## Run the demo

Use Python 3.11 or newer from the repository root. I tested the release with Python 3.14.7. The commands use the standard library, run offline after cloning and need no package installation, API keys or private files.

```sh
git clone https://github.com/Arjun1653/news-crossword.git
cd news-crossword
python -B review.py
```

The demo creates [fictional reports](tests/fictional_news.py) in a temporary directory and runs the actual five-round training loop. It took 13 seconds on my machine, or 65 seconds with `--compare`. Watch for three things.

1. **Different starts.** On the first grid, sports starts with a captain, entertainment with a writer-director and current affairs with a minister. Each reader solves five words.
2. **A recorded mistake.** The sports fan leaves 4D blank on turn six. After the round, the estimated solve probability for this clue falls from 90% to about 61%. Several outcomes contribute to that estimate.
3. **A decision you can reverse.** Remove round two’s feedback and keep rounds one and three fixed. The fourth search opens with ROOKS and offers 126 candidates. Restore the feedback and it opens with PAY and offers 90. Only 12 candidates overlap. The demo checks the restored search, both rankings and winner against the original pre-play record. This shows sensitivity to play, even when learning produces fewer options.

| To inspect | Run from the repository root |
|---|---|
| Switch readers on a saved fictional puzzle | `python -B replay.py --demo` |
| See what happens when a name moves from article body to headline | `python -B -m crossword probe-player` |
| Extend the demo through all four configurations and the pool audit | `python -B review.py --compare` |
| Run the offline test suite | `python -B -m unittest discover -s tests -v` |

In replay, press **Enter** for the next guess. Try **5**, then **e**, **c** and **s** to compare turn five. Press Enter after each command. **b** steps back, **0** resets the view and **q** exits. Each reader only sees letters earned in their own game.

## How it learns

I used deterministic Python rules for extraction and recall, a statistical model for difficulty and a bounded search for construction. This lets me change just one reader’s evidence or one training round and replay the decision with the same search budget. The trade-off is narrower clue variety and weaker handling of paraphrases than a human reader would have.

### Building a puzzle people can enter

The [creator](crossword/creator/clues.py) extracts names, terms and relationships from dated stories. I chose extractive rules so a reviewer can trace a clue and answer to a specific passage. The [grid search](crossword/creator/grid.py) uses seeded backtracking to fit eight words from eight articles. A second scan rejects disconnected grids, unintended words and mismatched numbering.

A crossing is most useful when it distinguishes plausible answers. In the probe, the final **R** fits both **SINGER** and **DANCER**. An initial **S** resolves the choice. The creator estimates that help during [placement](crossword/creator/generation.py). It can also [remove a context cue](crossword/creator/wording.py) when the shorter clue remains supported.

### Keeping the player honest

| Reader | Full articles | Gives up after |
|---|---|---:|
| Sports | Cricket, football and other sports | 3 consecutive misses |
| Entertainment | Film, music and celebrities | 4 consecutive misses |
| Current affairs | Politics, business and technology | 6 consecutive misses |

All other coverage is headline-only. A [reader](crossword/player/reader.py) builds fresh, limited notes from the whole permitted news pool. The [solver](crossword/player/solver.py) receives a masked board and uses those notes, everyday vocabulary and crossing letters. It has no answer key or target score. A separate [referee](crossword/game.py) confirms correct letters, resets the streak on success and counts a blank as a miss. A new crossing permits one retry. The [isolation checks](tests/test_player.py) exercise the boundaries.

### Changing the next search

One command ran all five rounds on 14–18 December 2026. The creator started with empty counts. The player, referee and settings stayed fixed. These dates had also been used for earlier regression tests.

- **Observe.** The [learner](crossword/learning.py) counts one final outcome per attempted word and reader. A successful retry counts once. One word went unattempted, leaving 119 observations out of 120. The learner cannot use the solver’s private confidence or candidate lists.
- **Estimate.** Five days give little evidence about individual names. I pooled outcomes by reader interest, headline exposure and wording, then refined estimates by features such as answer type, length and identifying cue. Smoothing limits the effect of a few lucky solves.
- **Build and rank.** Each generator can try 18,000 guided placements and 6,000 neutral ones. The [selector](crossword/creator/select.py) first minimises the largest predicted gap from the target, then the total gap. Risk of missing the range or quitting helps break ties. Trial games would leak the outcome, so each choice is locked before play.
- **Check the prediction.** The [generated log](crossword/explanation.py) links attempts to the update, a prediction and the following round’s evidence. A failed forecast remains visible. The fifth prediction stays untested.

## Results on held-out news

I froze the learned state before evaluation. Each date used the same reviewed articles, seed, search limits and readers across versions. Both selectors ranked the same candidates from each generator. All 12 decisions were locked before the first evaluation game.

Each date lists **sports / entertainment / current affairs** solves. The mean gap counts words outside the 5–6 range, with zero for either target score.

| Learned component | 31 Dec 2026 | 1 Jan 2027 | 2 Jan 2027 | In range | Mean gap |
|---|---|---|---|---:|---:|
| A · Neither | 7 / 8 / 7 | 8 / 7 / 7 | 5 / 6 / 4 | 2/9 | 1.000 |
| B · Generation | 6 / 6 / 5 | 7 / 6 / 6 | 5 / 7 / 5 | 7/9 | 0.222 |
| C · Ranking | 7 / 8 / 7 | 7 / 7 / 7 | 5 / 6 / 4 | 2/9 | 0.889 |
| **D · Both, submitted** | **6 / 6 / 5** | **7 / 6 / 6** | **5 / 7 / 5** | **7/9** | **0.222** |

**Where the gain came from.** On 31 December the initial generator produced one distinct answer set. The trained generator produced four. B and D picked different boards on every date but had identical scores. Compared with A, D moved seven games closer, left one unchanged and moved one further away.

**What went wrong.** On 2 January current affairs improved from four to five, while entertainment rose from six to seven. In every version the sports fan quit after five solves and three misses. Five still counts as a hit. In the separate [57-board audit](docs/design.md#results-on-news), the share of boards with a quit rose from 16.7% to 22.2% when weighting dates equally.

**Would a human enjoy it?** Confirmed crossings offer a way into another topic, but 16 of 24 clues ask for part of a name. Two answers recur across days. One clue uses the opposing club as a hint, which can mislead. A person can remember yesterday’s story, pencil in a mistake or dispute a clue. Three days of simulated play cannot establish enjoyment or a reliable effect on future news.

The offline comparison deliberately includes a counterexample. On fictional sequence 41, A scores 8/9 and D scores 5/9. [Earlier experiments and rejected changes](docs/design.md#policy-freeze) explain why the final rules were frozen before the news evaluation.

## Check the submission

With the five separately supplied files together in their own directory, replace `PATH_TO_FILES` with that directory.

```sh
python -B review.py --submission "PATH_TO_FILES"
python -B replay.py --file "PATH_TO_FILES/final-1.json"
```

The first command checks the exact three JSONs, five-entry improvement log and one-page PDF against their release hashes. It checks the state transitions and reconstructs all nine submitted games. The second lets you inspect one move at a time. Try the sports reader’s turns 4 and 7 to compare two guesses with crossing letters available.

The public repository includes the engine, settings, tests and fictional inputs. Publisher text, private traces, answer keys from the news run and submission files remain outside GitHub. The five files verify the submitted outcomes. Rebuilding the original controls requires the archived snapshots and checkpoints.

[Command guide and data format](docs/commands.md) · [Architecture and scoring rules](docs/design.md) · [Training and evaluation code](crossword/runner.py) · [Configuration](config/run.json)
