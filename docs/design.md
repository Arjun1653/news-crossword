# One board, three solving paths

## Creator

### Sources and clues

A reviewed manifest supplies canonical links and topic labels. Collection checks the publisher timestamp, page address, article markup and body quality. It retries a temporary fetch error once and records retrieval failures locally. The loading path handles private snapshots from other publishers as well. Publication times use the original date and offset. Near-duplicate reports are compared by overlapping sequences of four words.

The creator combines a small editorial vocabulary with explicit relations from titles and opening paragraphs. A scored match can support a winner and a runner-up clue. A film review can supply a title, cast member or director. Single words of three to nine letters are folded to A–Z when each letter maps individually. The answer must occur in the evidence and in the article body. Clues exposing their answer, competing same-length answers for the same clue, unsupported details and broken text are discarded. The private proof exposes exactly what a reviewer should inspect.

These are bounded heuristics. A publisher can change its markup, a full-looking text can be a teaser, and a rule can misread a quotation or a name. The system cannot independently authenticate a user-supplied snapshot. Unfamiliar writing styles may leave too few candidates. Review source quality before training and keep a fixed, documented collection policy. If search fails, the command stops with diagnostics.

### Search and ranking

The search starts on a movable board. Every new entry crosses a placed word and the full span must fit nine rows and columns. Each attempted placement consumes a fixed budget. After placement the board is centred, scanned again, numbered in reading order and checked for connectivity. Each layout has eight distinct answers from eight different articles. Rendering considers direct, indirect and mixed styles and rejects clues that disclose another entry. Before scoring, the creator favours two entries per interest where possible, fewer repeated headline names and a variety of clue forms. A stable seed produces the same candidate pool independently of reader results.

For each reader, a group uses topic familiarity, headline visibility and clue style. Given successes `s` and failures `f`, the starting estimate is `p = (2 + s) / (4 + s + f)`. A crossing's estimated value is the share of plausible alternatives excluded by that letter. The creator uses same-length near synonyms and same-kind names or works with shared context. An empty rival set contributes zero and appears as unavailable in the proof.

For each entry, take the largest product of a crossing’s value and the neighbouring entry’s estimated probability. Call this `h`. The adjusted estimate is `p + 0.25 × (1 − p) × h`. The multiplier is fixed. Estimates are summed per reader. Rank by the largest reader distance to the 5–6 target, then total distance, coverage, crossing value, source diversity and candidate ID. A stable-ID decision is a tie on all substantive measures. These estimates are predictions and need evaluation against recorded play.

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

The players have perfect confirmation, bounded lexical recall and no personal background beyond permitted news and ordinary vocabulary. A small vocabulary can still leave entries blank, and simple word associations can produce overconfident guesses. Capitalisation and nearby words can misidentify relationships. The vocabulary and matching rules were developed with access to example puzzles. Results on development and previously used training dates are regression checks. Actual human behaviour and performance on unseen dates remain unmeasured.

## Evidence of learning

The creator pools attempts by topic familiarity, headline visibility and clue style. A Beta(2,2) prior keeps an isolated success or miss from dominating the next choice. A reader who never reached a word provides no direct evidence of that word's difficulty.

Train on five distinct days. Compare the initial and learned creator on three unseen days with the same candidate pools and fixed readers. Count how often each reader solves five or six entries, then report distance from that range and early exits. Show unchanged decisions and regressions alongside improvements. The revised creator has no held-out performance measurement.
