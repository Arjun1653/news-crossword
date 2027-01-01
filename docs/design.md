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

The sports, entertainment and current affairs readers each see complete reporting for their interest and only headlines elsewhere. They read a wider pool before seeing any puzzle. Each session starts fresh. The referee owns the solution and reveals letters only after a correct answer.

## Evidence of learning

The creator pools attempts by topic familiarity, headline visibility and clue style. A Beta(2,2) prior keeps an isolated success or miss from dominating the next choice. A reader who never reached a word provides no direct evidence of that word's difficulty.

Train on five distinct days. Compare the initial and learned creator on three unseen days with the same candidate pools and fixed readers. Count how often each reader solves five or six entries, then report distance from that range and early exits. Show unchanged decisions and regressions alongside improvements. The revised creator has no held-out performance measurement.
