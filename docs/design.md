# One board, three solving paths

[Reviewer walkthrough](../README.md) / [Results on news](#results-on-news) / [Command guide](commands.md)

## Creator

### Sources and clues

A reviewed manifest supplies canonical links and topic labels. Collection checks the publisher timestamp, page address, article markup and body quality. It retries a temporary fetch error once and records retrieval failures locally. The loading path handles private snapshots from other publishers as well. Publication times use the original date and offset. Near-duplicate reports are compared by overlapping sequences of four words.

The creator combines a small editorial vocabulary with explicit relations from titles and opening paragraphs. A scored match can support a winner and a runner-up clue. A film review can supply a title, cast member or director. Single words of three to nine letters are folded to A–Z when each letter maps individually. The answer must occur in the evidence and in the article body. Clues exposing their answer, competing same-length answers for the same clue, unsupported details and broken text are discarded. The private proof exposes exactly what a reviewer should inspect.

These are bounded heuristics. A publisher can change its markup, a full-looking text can be a teaser, and a rule can misread a quotation or a name. The system cannot independently authenticate a user-supplied snapshot. Unfamiliar writing styles may leave too few candidates. Review source quality before training and keep a fixed, documented collection policy. If search fails, the command stops with diagnostics.

### Guided answer search

The creator extracts the same eligible facts for a date regardless of past scores. Each source and answer pair gets one index in a sorted bank. A second wording cannot give an answer an extra chance to start a layout. The guided search uses the direct wording to estimate each reader's [base accessibility](#learning-from-attempted-words) for that fact.

For an opening or a possible next answer at a crossing, the creator adds the estimates for the proposed entries and fills the remaining slots with the mean of the still eligible options. For example, a reader with 2.4 predicted solves from four entries and a remaining mean of 0.7 has a projected total of 5.2. The forecast excludes known source, answer and clue conflicts. When all remaining slots are needed for missing interests, only those interests contribute to the mean. This is an approximation. The remaining facts can still conflict with one another or fail to fit the grid.

The guided search first minimises the largest reader distance from 5–6, then the sum of those distances. On ordinary starts equal projections keep the seeded ordering, including the existing preference for shorter words and underrepresented interests at a crossing. The selector is a separate input. Changing its state alone leaves the candidate pool unchanged.

| Search | Placement attempts | Completed layouts | Ordering |
|---|---:|---:|---|
| Guided | 18,000 | 54 | Projected distance with periodic diversity starts |
| Neutral | 6,000 | 18 | Independent seeded order without feedback |

After the first completed guided layout, every third guided start with more than eight facts uses a different ordering for the opening and subsequent proposals. Within quarter-word tiers of worst projected distance, it prefers answers used less often in completed guided layouts, then less frequent triples of reader estimates. Each estimate contributes its quarter interval. Exact forecast and seeded order resolve remaining ties. `diverse_starts` records these rotations. They can change which layouts pass the final editorial filter, so more retained answer sets are not guaranteed. Both searches reject a placement that would extend an existing word along its own direction.

These frozen limits divide the original 24,000 attempts and 72 layouts. Both initial and learned generators use the same limits. Neutral exploration receives the integer part of one quarter of the attempt budget and its own random stream derived from the configured seed. Each search stops at its own first limit. Unused capacity stays unused. A failed or backtracked placement still consumes an attempt.

In the private creator JSON, `search.generation.bank` lists the facts, topics, families, reader estimates and opening forecasts. Under `arms.guided` and `arms.neutral`, `opening` is the initial preference order, `starts` lists the actual starting indices, `attempts_by_fact` counts placement calls and `paths` records each completed layout in construction order. The placement digest covers every attempt, including rejected positions. Match `layout_ids` to `candidate_layouts` to identify the origins of a retained board.

The creator combines the two sets of layouts, removing duplicates with the same grid and supporting sources. Up to three renderings per unique layout give a ceiling of 216 proposals. The final editorial filter operates on the union, so an unchanged neutral layout can still fall out of the final pool. Checkpoint replay reconciles the allocation, totals, state and candidate IDs for both selectors without another search.

### Choosing a crossing during placement

Consider placing SINGER through the S of SONG or the R of ROAD. A clue about a stage performer also fits DANCER. The S rules out DANCER, while the R leaves it possible. With base estimates of 0.8 for SONG and 0.2 for SINGER and the initial assistance coefficient of 0.25, the S adds 0.16 expected solves for this reader. The R adds zero. A different reader can have different starting points on this same board.

Guided search compares possible positions across open squares before trying them. If a placement crosses several entries, the search groups those intersections into one proposal. It tests each direction against the target's original rivals and keeps only the largest incoming gain per target and reader. The same [one-step assistance rule](#search-and-ranking) applies to partial and complete grids. Added gains affect the worst and total projected distances, so a helpful letter for a reader below five can outweigh a placement that helps only a reader already above six. Entries still have to pass the ordinary placement checks. A blocked proposal costs an attempt. No useful letter is guaranteed.

With no informative positions in the bank, the search keeps the original order of crossing squares. The neutral allocation always keeps that order and uses no history. Sorting a larger set of positions costs extra computation even under identical placement limits. The limits control calls to the placement checker, not elapsed time.

The private trace makes the comparison reproducible.

- `letter_values` follows the fact bank and then the letters within each word. Zero means known rivals all share that letter. A null value means no known rival.
- Each arm's `steps` records depth, fact index, row, column, row increment and column increment before centring. Coordinates start at zero and can be negative. The corresponding character in `outcomes` is K for kept, B for blocked, R for backtracked or D for a duplicate fill. D is included in the backtracked total.
- Each `routes` item follows the corresponding `layout_ids` item. The direct clues supply the highest-base starting set and one leading directed crossing per reader, or a missing reason. Exact ties use the first crossing in slot traversal order. The source of the best crossing may differ from the most accessible starting word. Neutral placement reports use a constant 0.5 base.
- After wording and selection, the creator recomputes the plan for the chosen clues before play. In `dev.crossings.json`, compare `plan.routes` with `observed.routes`. The observation uses public submissions and newly confirmed letters only. It distinguishes a visible letter before a first attempt or retry, an unused letter, a target already solved and an unsolved source. Quitting supplies no extra retry. Checkpoint replay reconstructs retained layouts from the recorded coordinates and checks the predicted routes separately from the observed sequence.

### Changing one identifying detail

Each eligible relation can nominate one optional phrase. For example, “Vera who moved from Albion to Ravens” and “Vera who moved to Ravens” differ only in the previous club. The creator checks the direction of the move against the source, locates each identifier in the headline or matched paragraph, and reproduces the shorter clue by deleting the marked span and restoring sentence case. A fee mentioned in a different transaction cannot supply a cue. If shortening exposes the answer or creates a same-length rival for the clue, the full version can still stand alone.

For each safe layout the creator reserves a version with all direct clues. It considers changing one slot at a time. For each reader it replaces that slot's base estimate in the direct total and measures the change in distance to 5–6. A smaller gap for one reader can coincide with larger gaps for the other two. The two best eligible edits by worst gap, then total gap, then slot order can join the direct version. Neutral layouts use empty evidence, including when both searches found the layout. A prior ambiguity warning for either wording pattern keeps the full context on guided layouts.

The private `rendering` record links every change to a source pair, a slot and all three projections. An order and candidate ID identify a rendered choice, while a skip reason explains omissions. The editorial filter and selector still act afterwards. Checkpoint checks cover the deletions, forecast arithmetic, rendering budget and selected wording. The estimates share evidence across wording styles and cue categories. They cannot establish a causal effect of a specific phrase, and the ambiguity check can miss alternatives outside the extracted facts.

### Search and ranking

The search starts on a movable board. Every new entry crosses a placed word and the full span must fit nine rows and columns. After placement the board is centred, scanned again, numbered in reading order and checked for connectivity. Each layout has eight distinct answers from eight different articles. Rendering rejects duplicate clues and disclosures of another entry, including spellings split across punctuation. Before scoring, the creator favours two entries per interest where possible, fewer repeated headline names and a variety of clue forms. The same input snapshot, seed, settings and generation state reproduce the candidate pool without consulting the current day's readers.

Each entry starts with a [base accessibility estimate](#learning-from-attempted-words) for each reader. A crossing's estimated value is the share of plausible alternatives excluded by that letter. The creator uses same-length near synonyms and same-kind names or works with shared context. An empty rival set contributes zero and appears as unavailable in the proof.

For each entry, take the largest product of a crossing’s value and the neighbouring entry’s base estimate. Call this `h`. The adjusted estimate is `q = b + a × (1 − b) × h`, with [assistance coefficient](#crossing-assistance-and-recovery) `a` initially 0.25. Only base estimates pass between neighbours. Estimates are summed per reader. Rank by the largest reader distance to the 5–6 target, then total distance, risk, coverage, crossing value, source diversity, unresolved competition and candidate ID. A stable-ID decision is a tie on all substantive measures. These estimates are predictions and need evaluation against recorded play.

### Comparing two selectors

`prepare` constructs one pool with its own generation state. `compare_selectors` scores that pool from empty counts and again from the supplied selection state. Both passes use the same eligible facts, including alternatives for the crossing calculation. Repeating this comparison on both pools isolates the effect of selection under each generator.

For each reader, sum the eight adjusted estimates with `math.fsum`. Measure how far the sum falls below five or exceeds six, with a zero gap inside the band. For example, forecasts of 4.5, 6.5 and 5 have a worst gap of 0.5 and a total gap of 1. They beat 4.49, 5 and 6 even though the latter total gap is only 0.51. The largest gap takes priority. Round the worst and total gaps to 12 decimal places only after computing them from full forecasts. This matches the precision used during construction.

If both gaps tie, minimise the worst reader probability of missing the band, then the mean miss probability, then the highest probability of quitting. For each reader, combine the eight independent word probabilities into a distribution of total solves. Conditional on each total, enumerate all orders of successes and misses with equal weight and stop at that reader's consecutive miss limit. A reader can quit with five solves. The recorded variance describes the independent total before stopping. The mean score used by the first two criteria also precedes stopping. Actual readers choose their own order, may retry and can miss several related clues together. The risk estimates are approximate.

Next prefer more represented interests, then a larger sum of directed letter values, then more distinct article URLs. The first and last of these often coincide across the pool because of editorial and construction requirements. The crossing sum measures available information, while the reader forecast credits only the best incoming opportunity per word. For any remaining tie, prefer lower unresolved competition. Count distinct eligible alternatives of equal length sharing a named or numeric clue anchor. For each alternative multiply the failure estimates of crossing words whose letters could rule it out. Use the worst reader's residual for that alternative and sum across alternatives and slots. This broader comparison can find incidental overlaps. It is separate from the stricter rival list used for crossing credit. If every component ties, use ascending candidate ID. The first differing component decides the result.

| Selection field | How to read it |
|---|---|
| `initial` and `current` | Each gives the count-state digest, assistance coefficient, winner, runner-up, margin and IDs tied for first before the ID rule. |
| `margin.advantage` | A positive value favours the winner. A negative value records a trade-off on a later criterion. Never add these components. |
| `margin.distance_reduction` | Other board's gap minus the winner's gap for each reader under this selector. |
| `original_choice_rescored` | Where the initial winner ranks under current evidence, including revised forecasts and gaps. |
| `margin_over_original` | Compares the two choices under current evidence only. Null if the choice stayed the same. |
| `status` | Changed, unchanged, or a single option. One board supplies no evidence of preference and has no runner-up or margin. |

In a fictional training run, `selections/<round>.json` commits the decision and digests of the search and comparison before the first reader session. Only the chosen board is played. An interrupted round must reproduce that commitment before playing. A completed checkpoint retains both full rankings. Replay rebuilds each layout from saved placements, restores the direct clue or verified one-slot edit, checks the editorial pool and recalculates both rankings. It compares the complete decision, the played board, the masked board and the pre-play commitment. This detects inconsistent records in a trusted workspace. It cannot authenticate files against someone replacing the entire history.

With prior counts, inspect `content.evidence.effects` in a round checkpoint. Each winning board has one row per reader and slot, including the parent, type, cue, length and context estimates, strongest crossing sources, both adjusted scores and their difference. Sum those differences for one reader to recover the change in that board's forecast. To inspect a group, match its key to the same field in `prior_attempts`. Follow the round, reader, word and one-based turns back to the earlier public plays. A retry still contributes one final outcome. Distinguishing retries also inform the pooled coefficient. Standalone comparisons with counts alone leave attempt references null. The references document inputs and cannot establish a causal effect. No outcome is inferred for an unplayed option.

## Readers and referee

All readers see the same wider daily pool of headlines. Each also gets complete reporting for one interest. The quit limits are three consecutive misses for sports, four for entertainment and six for current affairs. No reader gets the body of an `other` story.

### What the reader can know

The projection step uses the reviewed topic label. It copies only the title and a local number for unrelated stories, and adds the body for an in-topic story. A reader's source numbers are assigned after sorting the permitted fields. Neither the URL nor the order in which articles were collected enters recall. No selected-story list crosses this boundary.

Each session makes fresh, immutable notes. A headline contributes up to five salient terms and each permitted sentence up to eight. Notes can include adjacent capitalised pairs, plus up to four scores, numbers or short acronyms as context. A name clue can then recall the correct first name associated with a surname, even if another person appears nearby. The reader retains no raw article text between puzzles.

A note can also preserve the role attached to a named participant. For example, a striker mentioned in an article about a cup final is a plausible scorer. A direct scoring statement provides stronger support. The reader can link an event in a headline to a participant in a permitted sentence from that same story. Both notes count against the retrieval budget. A shared generic word such as “cup” alone is insufficient, and an event association cannot replace an explicitly requested first or last name.

This is an application-level boundary within trusted Python code. It depends on correct topic labels and a fixed input pool. A headline may genuinely reveal an off-topic fact. A fact reported in two places can be learned from either permitted mention. There is no external language model, embedding service or web retrieval during play.

### How a guess is made

For each eligible slot, retrieve at most five notes that match the clue and offer a compatible term. A small, separately maintained English vocabulary can supply everyday words. It contains no news-specific name list. The solver checks explicit name associations, clue context, length, earlier rejections and every confirmed letter. A fully confirmed pattern can be copied directly. Recalled news terms must be present in an accessible note.

Each guess receives `0.50 × cue fit + 0.30 × support + 0.20 × fraction of letters visible`. Cue fit counts distinct matched concepts as a fraction of the query. Support is 1 for a direct article note, 0.8 for headline recall, 0.5 for vocabulary and 0.45 for a related participant without a remembered match to the exact role. These are design assumptions. If the top two scores are a and b, confidence is `0.75 × a + 0.25 × (a − b)`. This ranks guesses without estimating a probability.

### From tentative answers to a move

The reader keeps at most five words within 0.12 of the leading score per eligible slot. These pencil marks are recomputed from permitted evidence and confirmed letters each turn. Only the referee changes squares.

A clear answer has confidence of at least 0.35, a single leading possibility in pencil and stronger evidence than a loose association. When several such entries are available, consider the uncertain entries they cross. At each intersection, measure the fraction of pairs of tentative answers that differ there. A letter shared by every possibility carries no value. The proposed crossing must be consistent with at least one possible letter. Add at most 0.12 times the best separation fraction to the priority of a clear answer. This is a planning preference and leaves its confidence unchanged.

When there is no clear entry, try the highest-confidence supported word. A blank is a committed miss too, so use one only if no eligible clue has any defensible option. Ties between slots use clue number and direction. Equal candidate scores use alphabetical order. The solver never sees the five-to-six objective or any other reader's decisions.

The referee holds the key. A correct guess reveals the whole entry and clears the streak. A wrong word or blank reveals nothing and adds one miss. Only a new crossing permits a retry, at most once per slot. A rejected word cannot be repeated. A reader stops at its miss limit, after solving all entries or when no eligible move remains. The reader sees only its own feedback. The learner receives observable attempts and outcomes.

### What the checks establish

The offline probe uses deliberately fictional names. With a reliable crossing, the solver considers DANCER and SINGER, then tries SONG first to resolve the initial letter. With a weaker crossing, the same solver can guess DANCER, miss, solve SONG and retry SINGER. The development audit verifies the origin of each displayed candidate and repeats each session after changing hidden inputs. Removing a cue from one move tests that decision under the same prior feedback. A fresh game without that cue could take a different route.

The players have perfect confirmation, bounded lexical recall and no personal background beyond permitted news and ordinary vocabulary. A small vocabulary can still leave entries blank, and simple word associations can produce overconfident guesses. Capitalisation and nearby words can misidentify relationships. The vocabulary and matching rules were developed with access to example puzzles. Results on development and previously used training dates are regression checks. The [held-out evaluation](#results-on-news) measured three new dates with these fixed players. Human performance remains unmeasured.

## Integration baseline

The development replay has two separate checks. First, the version recorded by the original player audit pins the SHA-256 digest of the player package, referee, shared contracts and text helpers. The manifest also records the effective vocabulary, reading permissions, miss limits and strategy settings. The reader is deterministic. Seed 1703 controls the creator's search. Keep the reviewed source files with LF line endings as specified in the repository.

Second, each baseline ID binds the complete engine source, Python version, configuration and development snapshot to a single selection. The manifest records the candidate pool digest, predictions, winning ID and digests of the ordered plays, masked board, exported puzzle and separate private trace. Files are checked as canonical JSON, so object key ordering is immaterial and move order is significant. The manifest is written last. A partial directory cannot be resumed as a complete run.

The referee sends only word IDs and guesses into the public attempt sequence. Validation checks legal transitions independently and rejects extra play or attempt fields. A checkpoint integrity check covers private diagnostics, while the learner can recompute its update without them. The checks detect accidental drift in a trusted local application. Someone able to replace both the checking code and the evidence could bypass them.

## Reconstructing feedback

`validation.validate_round` reconstructs the entries from the exported puzzle. Then `observations.observe` checks all three readers against that board. Each replay starts with no letters. The only inputs from the reader are the ordered word IDs and guesses. Reported scores and quit flags must agree with the replay. The observer has no dependency on the player, referee, original articles or audit trace.

Each attempt captures its pattern **before** the guess and its miss streak and solved count **after** the guess. Turns and letter positions start at one. Only a correct submission can supply a new letter. A crossing records its source turn, source word, destination word, position and letter. The session keeps all such opportunities, even when the reader quits before trying the destination. The attempt's `new_letters` refers to those same events since its preceding attempt or since the opening move. Count each crossing once.

In a fictional test, ROAD reveals the last R of SINGER. DANCER fits and is rejected. NEST and SONG then reveal N and S. The retry sees `S.N..R`, with only N and S new. Solving it contributes one success for this word. A failed retry contributes one failure, although both misses still count in the game. A slot never tried remains unknown. This records when help became available. It cannot establish whether the reader needed that help.

The learner consumes immutable sessions in canonical reader order. The synthetic runner saves a separate observation record and reconstructs it from the public plays on checkpoint verification. It rejects discrepancies even if the enclosing checksum was recomputed. Private diagnostic data never enters that reconstruction.

## Learning from attempted words

The creator tags each candidate before play. The `accessibility-v4` rule starts with three views of each attempted reader–word outcome. Only the parent table determines the observation total. A miss followed by a successful retry contributes one success. An unreached word contributes nothing.

| View | Grouping | Estimate |
|---|---|---|
| Parent | Interest match × whole-word headline exposure × direct or indirect wording | `p = (2 + successes) / (4 + attempts)` |
| Answer type | Headline exposure × ordinary term, given name, surname, work title or other entity | `(type successes + 4 × p) / (type attempts + 4)` |
| Primary cue | Interest match × one identifying detail | `(cue successes + 4 × p) / (cue attempts + 4)` |

The raw estimate is the arithmetic mean of those three numbers. The calibrated pooled estimate adjusts its remaining prior share as described below. A type can share evidence across interests. A cue can share evidence across wording styles. Each uses the current entry’s parent, so the same child counts can produce different estimates for different entries. An unseen parent starts at 0.5. A missing or unrecognised child inherits its parent exactly.

For example, three successes in four attempts give a parent estimate of 0.625. With one success for the type and one failure for the cue, the child estimates are 0.7 and 0.5. The mean is about 0.6083. Reversing the outcomes gives 0.375, 0.3 and 0.5, averaging about 0.3917.

The creator recognises its own clue templates. The first supported cue wins in this order — amount, named person, team, event, place, role. For example, “Surname of actor Vera” uses the person, while “Director of ‘Sunrise’, by surname” uses the role. A date or match score alone cannot supply an amount. Some useful details, including company and film names, lack a cue class. The rule can miss or misclassify unfamiliar wording.

The runner records the rule version and the selected board’s pre-play and updated estimates in each private checkpoint. Each view includes a key, success and failure counts, estimate and support label. Unsupported and unseen cases are separate. One to three observations are labelled sparse. Replay rebuilds the tags from the clue, answer, headline, topic and saved style, then checks both profiles. The learned tables contain only category counts. Historical flat counts are incompatible.

These estimates describe attempts, which depend on the reader reaching a clue. The views overlap and cannot establish the causal effect of a cue. Changing selection in a fictional example establishes that feedback reaches the ranking code. Measuring improvement requires an independent evaluation.

## Crossing assistance and recovery

Before play the creator records both directions of every crossing. The same letter can be useful in one direction and have unknown value in the other. The private report lists the source, target, one-based target position, letter, eliminated rivals and value. The rival set comes from the creator's dictionary and eligible clues of the same topic, answer family and length with a common named cue. Duplicate answers count once. The set stays fixed through the session, including after an unexpected guess.

| What the newly visible letters rule out | Classification | Effect on the retry analysis |
|---|---|---|
| At least one original rival | Distinguishing | Updates the assistance coefficient |
| None of the known rivals | Shared | Contributes to the comparison rate |
| No known rival to test | Unknown | Tracked separately with zero predicted bonus |

Each letter's value is the fraction of original rivals eliminated. A zero means all rivals share it. A null value means no comparison was possible. When several letters arrive after a miss, take the union of eliminated rivals and count one outcome at the retry. An earlier letter cannot earn credit again. The report also lists letters made available without a retry. Quitting or leaving a slot untouched supplies no retry outcome.

For distinguishing retries across all readers, use `a = 0.5 × (2 + recoveries) / (4 + retries)`. With no retries the observed rate is unavailable and the prior coefficient remains 0.25. Three recoveries from three distinguishing retries yield about 0.357. Three unsuccessful retries yield about 0.143. Shared and unknown cases have their own observed rates. Readers choose what to retry and other clues may help, so these figures measure association with timing.

### Repeated wrong answers

Two distinct readers submitting the same nonblank wrong answer to one slot trigger a review, even if they later recover. A matching dictionary definition, compatible occupation description or matching eligible clue supports a possible competing interpretation. A related sense, shared name or shared event alone is weaker evidence. The review cannot establish what the reader was thinking. Blanks give no competing interpretation.

The creator preserves final solve outcomes. It stores a separate caution count for the wording style, answer family and primary cue, with no ranking bonus. The private checkpoint retains the actual guess and turn references. The improvement log omits guesses and rival lists. The replay checks the crossing plan against the saved creator evidence and reconstructs the retry and warning records from validated public moves. Guided wording uses these cautions to retain identifying context.

## Checking a lesson

The synthetic runner builds one `explanation` per round from the verified public sessions and creator records. A later explanation checks the preceding expectation. It never changes the earlier entry. The pre-play selection lock binds the digest of that earlier expectation. On resume, the runner reconstructs each complete log entry before carrying its prediction forward. The run and its private submission directory receive byte-identical copies of `improvement.jsonl`.

1. Read `observed` and `diagnosis` for all readers. The error is actual solves minus the original forecast. A run of at least two consecutive misses is flagged even if a later solve resets the streak. A target hit can include a quit. Unattempted words supply no evidence. An unresolved attempt could reflect missing knowledge or unclear wording. A repeated wrong answer merits review, and only a supported competing interpretation earns a plausible ambiguity flag.
2. Inspect `update`. The example follows the reader farthest from target, breaking ties by quit and then fixed persona order. Among this reader's attempted words it uses the largest absolute change in base estimate, breaking ties in board order. This is an illustration of the update. It has no effect on ranking. Each `contributing_attempts` row points to one reader, word and one-based turns. Use its `views` to reconcile the group, type, cue, length and context counts separately. A retry still supplies one outcome. An individual miss can accompany an increase when other readers succeed on similar clues.
3. Compare `original_forecast` with `same_board_rescored`. The latter uses updated counts and the updated assistance coefficient on the original crossing graph. There is no second play. Below five, the hypothesis is that the next chosen board will forecast more solves for this reader and be closer to target than the initial selector's choice. Above six, it predicts fewer solves and a smaller gap. Within the band, it predicts another in-band forecast. These are hypotheses about one reader within a joint decision. No rule forces them to hold.
4. In the next record, inspect `follow_through.selection`. Both options are scored with the same current estimates on that day's single generated pool. The check uses 12 decimal places for the directional comparison. It reports `appeared` when the winner meets the expectation, `missed` when another eligible option would have met it, and `unavailable` when none could. The selector may leave the winner unchanged in any of these cases.
5. Check `search` for guided placement attempts on underlying facts eligible for the earlier group, and compare the corresponding slots in both choices. Wording is decided after placement. For cautions, `wording` checks each matching guided edit against the recorded decision to keep identifying context. Neutral exploration is excluded. No matching guided edit means unavailable.
6. Check `play` for the actual distance change and `group_play` for successes among attempted matching slots. A missing match is marked incomparable. A forecast can be met while play moves farther from target. Different dates and new clues limit attribution. The fifth update keeps an explicitly untested expectation and never consumes evaluation feedback.

The offline demo uses fabricated event and transfer templates with synthetic topic labels. The names, events and shifts in player scores are test inputs and observations on those inputs. They provide no estimate of human solving ability.

## Forecast calibration

The group, type and cue estimates start at 0.5 when no outcomes are available. That makes headline answers and details outside a reader's interest equally accessible before any learning. The development replay showed systematic underprediction. On the original selected board, crossings contributed only 0.3125 above a base of four. The three readers solved six, eight and six.

To retain the observed counts, adjust only the fraction of the raw mean still supplied by the prior. For group, type and cue counts `g, t, c`, compute

~~~text
share = 4/(4+g) * (1 + 4/(4+t) + 4/(4+c)) / 3
pooled = raw + (anchor - 0.5) * share
~~~

Use 0.90 for recognised headline types except entities, 0.65 for headline entities, 0.80 for recognised details within the reader's interest and 0.20 for other recognised details. An unknown type keeps 0.50 as its anchor. The adjustment is equivalent to changing the prior mean of this query before smoothing its two child views. It adds no observations. Two further views refine this estimate. Length separates three to four, five to six and seven to nine letters within exposure and answer type. Context separates zero, one or multiple capitalised or numeric identifiers shared by clue and headline, within interest match and exposure. A pre-play rival replaces this count with a contested tag. The identifier heuristic can miss names or include incidental capitalised words.

For each view use `(successes + 12 * pooled) / (attempts + 12)`. Missing evidence inherits the pooled estimate. Average the two estimates to get the final base `b`. The weight of twelve limits the effect of several correlated outcomes on the same story. Search, wording, ranking and explanations use this same base. The neutral placement reserve stays unguided.

The earlier P3.4c development study compared the original prior, a uniform 0.75, an exposure rule, and two strengths of the typed rule. It also removed the crossing adjustment as a diagnostic. The frozen typed rule improved average absolute score error and attempted-word Brier score on both July and fictional panels. Event entities proved harder than most other headline answers. The crossing adjustment reduced July score error slightly while marginally increasing word-level error. Its initial coefficient stays at 0.25.

Run `python tests/check_calibration.py --development` to compare the original and frozen forecasts on identical boards from both generators. The script fixes the boards and predictions before diagnostic play. It counts each distinct visible puzzle once per panel. Score error is forecast minus actual solves, including the effect of unattempted words on the final total. Brier score averages squared probability error over attempted words only. Smaller is better for both absolute error and Brier score.

| Original generator, cold start | Boards | Original MAE | Revised MAE | Original Brier | Revised Brier |
|---|---:|---:|---:|---:|---:|
| July, seeds 1703 to 1705 | 57 | 3.040 | 0.638 | 0.229 | 0.052 |
| July, seed 1706 | 30 | 2.790 | 0.760 | 0.228 | 0.065 |
| Fictional events, seed 47 | 48 | 1.625 | 0.842 | 0.250 | 0.212 |
| Fictional mixed reports, seed 47 | 139 | 3.062 | 0.898 | 0.218 | 0.072 |

In that earlier study the revised forecast on the original July choice is 6.07, 7.135 and 6.07. With the same budget the new search retained 12 boards across four answer sets, down from 33 across eleven. Its selected board scored 7, 6 and 6 against 5.9225, 5.9225 and 5.3225. Two readers reached the target in both cases. Other seeds reuse stories. These checks measure development sensitivity and give no independent test dates.

A separate comparison of six fictional five-round runs per policy reduced average absolute score error from 1.45 to 1.04. Across rounds two through five, error rose on three of the six runs. In a stress test made entirely of article details the revised forecast still overestimated by 1.71 words on average. It does not model early stopping. Treat the estimates as ranking heuristics.

## Frozen four-way comparison

The development defaults are seed 1703 and 24,000 attempted placements per generator. The analysis digest in `crossword/freeze.py` pins the reviewed creator and measurement sources and the plan in `runner.protocol()`. Each run additionally binds the exact configuration, Python version, complete engine, player policy and snapshot hashes. Fictional fixtures may use smaller budgets. A completed fifth round binds both states and the improvement log in `frozen.json`. Evaluation verifies all five checkpoints and both log copies before opening evaluation inputs.

| Generator | Initial selector | Learned selector |
|---|---|---|
| Initial | A | C |
| Learned | B | D |

Each date has one pool per generator. Both selectors rank that exact pool. The six files under `choices/` named by day and generator contain search records, rankings and winners. The aggregate `evaluation.json` binds the six files, twelve choices and census IDs before the first play. Resume checks each lock and reconstructs the saved boards. Each arm receives fresh sessions, including repeated choices. Only D supplies final puzzles. Scores never feed back into selection or learning.

Read `comparison.json` by matching the same date and reader. The primary contrast is D minus A. Count scores of five or six out of nine first. On equal hits, a smaller mean distance indicates smaller misses. Check the worst miss, each reader's mean gap, quits, unattempted entries and days with all three in range. B minus A and D minus C measure generation under fixed selectors. C minus A and D minus B measure selection on fixed pools. Keep ties, unchanged puzzles and regressions visible.

After all twelve choices have been scored, audit every distinct visible puzzle per generator with new sessions. Match grid, positions, answers and clues independently of source identity. Record answer-set diversity separately. `pool-audit.json` gives denominators, budget use, valid yield and five overlapping rates for each date. They measure all three in range, at least two in range, any above six, any below five and any quit. Average dates equally. These plays supply no additional independent dates or delivery files.

In the P3.4c rehearsal A and D tied at three hits out of nine, while C reached six. The learned pools had a higher fraction of boards with all readers in range and a higher quit rate. A better pool can still produce a disappointing choice. These are fictional results.

## Creator comparison on fictional news

P3.4d keeps the player, seed, miss limits, placement budgets and target unchanged. It adds the two pooled views, score and quit distributions, a competition tie-break, guided rotations and a broader fictional test. The simulation uses 18 invented reports per day with overlapping names and clubs, headlines, body-only facts, and differing numbers of detailed reports. The three reserved sequences use separate names and different dates but share templates with development. Real news may behave differently.

The control is the published P3.4c Git tree `8f6380e`. The candidate was pinned before opening 41, 53 and 67. On 67 the original control failed before scoring. A longer word extended a shorter one along its own direction, leaving only seven entries. The independent grid scan refused it. The new placement check prevents this. Rerunning all five candidate sequences with that check preserved every comparison and pool report byte for byte. The extra control on 67 includes only that correction and its source pin. It stays separate from the frozen comparison.

Each row covers five training days followed by three evaluation days with three readers each. A uses initial generation and selection, B learns generation, C learns selection, and D learns both. The replay column applies the new selector to the old learned pools using the old five public training plays per reader. The choices are calculated before joining the census outcomes. It isolates selection on those histories. It cannot predict the later training choices a different selector would make.

| Sequence | Earlier A/B/C/D hits | Replay hits | P3.4d A/B/C/D hits |
|---|---|---:|---|
| 11 development | 6/6/6/3 | 5 | 6/6/9/7 |
| 23 development | 7/6/7/4 | 5 | 5/3/8/8 |
| 41 verification | 3/5/4/6 | 7 | 8/6/5/5 |
| 53 verification | 7/7/7/5 | 8 | 1/4/5/8 |
| 67 verification | Incomplete | Unavailable | 9/9/7/8 |
| 67 placement-only control | 5/4/3/5 | 7 | Same run as above |

A hit means five or six solves, even if the reader quit. Mean gap measures distance outside that interval in words. Forecast MAE averages the absolute error in solves over readers and distinct visible boards in each learned pool, then gives each date equal weight. Tied leaders include the winner before the final ID comparison.

| Completed pairs | Policy | Hits | Mean gap | Quits | All readers hit | Pool MAE | Mean tied leaders |
|---|---|---:|---:|---:|---:|---:|---:|
| Development | P3.4c D | 7/18 | 0.778 | 3 | 1/6 | 0.913 | 3.50 |
| Development | Replay | 10/18 | 0.444 | 8 | 2/6 | 0.901 | 1.00 |
| Development | P3.4d D | 15/18 | 0.167 | 7 | 3/6 | 0.834 | 1.00 |
| Verification 41 and 53 | P3.4c D | 11/18 | 0.500 | 5 | 3/6 | 0.910 | 4.83 |
| Verification 41 and 53 | Replay | 15/18 | 0.167 | 3 | 4/6 | 0.843 | 1.00 |
| Verification 41 and 53 | P3.4d D | 13/18 | 0.278 | 4 | 2/6 | 0.982 | 1.00 |

**What changed.** On the two complete verification pairs, the new selector improved error and hits on the old boards. The complete new system improved hits by two, both for the entertainment reader in aggregate. It produced fewer days with all three readers in range. The average fraction of learned boards with all three in range fell from 31.9% to 26.2%. The share with any quit rose from 51.4% to 57.0%. The candidate predicted 0.87 quits across its 18 selected sessions and saw four. There were no retries during its five fictional training sequences. The controlled retry tests remain important. Selection gains did not establish reliable calibration or better generation.

**Learning within P3.4d.** Across all three verification sequences A/B/C/D scored 18/19/17/21 out of 27. D beat A only on 53. The gain on that sequence outweighed losses on 41 and 67. On the earlier, familiar rehearsal A/B/C/D scored 3/3/9/9. On the separate July development replay P3.4d predicted 6.155, 6.17 and 5.555 and scored 6, 6 and 5. Each version selected its own board.

**Exploratory diversity check.** Hold each P3.4d training history fixed and disable rotation only during evaluation. The neutral placement traces remained identical. Across the nine reserved dates, disabling rotation raised the sum of daily distinct answer sets from 451 to 473, raised hits from 21 to 23 and reduced quits from eight to four. Development moved in the same direction, from 292 to 295 sets, 15 to 17 hits and seven to four quits. This comparison answers what would happen if we changed generation after training. Changing it from the first round also changes the evidence the creator learns from.

## Policy freeze

We chose **P3.4d with rotation enabled** for the five-round run. The decision keeps the reviewed creator and reader rules, seed 1703, the 18,000 guided and 6,000 neutral placement budgets, and the four-way evaluation protocol. The learning rule stays fixed while the evidence counts update automatically after each training day.

To check the rotation decision, we replayed the same fictional sequences from empty counts with rotation enabled or disabled throughout training and evaluation. Both versions used the same reports, player and search limits. These are retrospective checks on familiar scenarios. The table shows the fully learned system D on sequences 41, 53 and 67.

| Across nine fictional dates | P3.4d | Rotation disabled throughout |
|---|---:|---:|
| Reader scores of five or six | 21/27 | 21/27 |
| Total words outside the target range, summed over readers | 6 | 8 |
| Quits | 8 | 8 |
| Unattempted entries | 2 | 2 |
| Dates with all three readers in range | 4/9 | 6/9 |

Disabling rotation helped on the two development sequences, raising hits from 15 to 17 out of 18. On the three sequences above it produced more dates with all readers in range. Both policies tied on individual hits, our primary score, and P3.4d had smaller misses. The earlier 23/27 depended on keeping the original training history. These few related scenarios cannot establish how either policy performs on unseen news.

**Quit estimates are approximate.** The model expected about 1.38 quits across the 27 P3.4d sessions above. We observed eight. All eight ended with consecutive blanks after successful guesses. Six readers reached the last entry and four still scored five. The uniform ordering assumption understates this clustering. Removing only the explicit quit tie-break changed none of the 25 training and 60 evaluation choices across the five P3.4d sequences. Stopping still affects the earlier probability of reaching the target. Report actual quits, unattempted entries and target hits separately.

The official run started from empty counts. The learned state was frozen after round five and all twelve choices were locked before evaluation play.

## Results on news

[The results table](../README.md#results-on-held-out-news) gives all 36 scores from the three new dates. The creator trained on 14–18 December 2026. It began with no evidence and collected 24, 23, 24, 24 and 24 outcomes. These dates had been used for regression. Neither agent saw the final news before the training freeze.

### Following one update

On training day one the sports reader left 1D blank on turn seven. All three readers contributed to the estimate. They solved 10 of 14 direct clues from headlines outside their own interests. The estimated chance of solving this particular clue fell from 0.900 to 0.610. The next day’s 8A shared several features. The initial selector’s choice ranked 46th among 157 boards under the new estimates. The forecast still missed. The sports fan quit with four solves. A shared feature and a later choice do not isolate the effect of one blank.

For a stronger check I withheld all of round two’s observations in memory and kept rounds one and three fixed. On round four the candidate count fell from 26 to 11. Seven boards were shared, 19 disappeared and four appeared. The original winner was absent. In all 25 valid combinations of an earlier round and later target, restoring the observations reproduced the original search and selection digests. Withholding a round changed the winner in all 25 cases. The alternatives were never played. This measures dependence on evidence, not improvement. The [offline demo](../review.py) exercises the same procedure with invented stories.

### Matched comparisons

Each pair compares the same date and reader. Closer and further refer to distance from five or six solves.

| Change | Hits gained | Closer | Same gap | Further | Same visible board, dates |
|---|---:|---:|---:|---:|---:|
| D vs A, full system | 5 | 7 | 1 | 1 | 0 |
| B vs A, generation | 5 | 7 | 1 | 1 | 0 |
| D vs C, generation | 5 | 6 | 2 | 1 | 0 |
| C vs A, ranking | 0 | 1 | 8 | 0 | 1 |
| D vs B, ranking | 0 | 0 | 9 | 0 | 0 |

A and C chose the same visible puzzle on 2 January. Both choices received fresh games. C reduced the sports overshoot by one word on 1 January, but the score was still seven. Each configuration had one quit and zero unattempted words across its nine games. D predicted 0.204 quits in total. Misses can cluster after a reader has used up the easy answers, which the uniform ordering assumption misses.

### Candidate quality before ranking

After scoring the twelve choices, the evaluator played all 57 distinct boards within their respective pools. These 171 additional sessions were excluded from the primary comparison and from learning. Each count below is a number of boards except for the answer-set column.

| Date | Generation | Boards | Answer sets | All three in range | At least two in range | Any quit |
|---|---|---:|---:|---:|---:|---:|
| 31 Dec 2026 | Initial | 3 | 1 | 0 | 0 | 0 |
| 31 Dec 2026 | Learned | 12 | 4 | 9 | 9 | 0 |
| 1 Jan 2027 | Initial | 9 | 2 | 0 | 0 | 0 |
| 1 Jan 2027 | Learned | 18 | 6 | 0 | 15 | 0 |
| 2 Jan 2027 | Initial | 6 | 2 | 0 | 6 | 3 |
| 2 Jan 2027 | Learned | 9 | 3 | 0 | 9 | 6 |

Giving each date equal weight, the share of boards with at least two readers in range rose from 33.3% to 86.1%. The share with all three in range rose from 0% to 25%, entirely on 31 December. The share with any quit rose from 16.7% to 22.2%. Boards share facts and clues, so the census adds no independent news days.

The [command guide](commands.md) separates the offline examples from the original run. The evaluation articles came from The Guardian, The Indian Express and India Today. Each final entry was checked against its publisher and the stored text. Article dates retain the original publisher time zone. The checks covered the evidence for the clues, not independent verification of the news events.
