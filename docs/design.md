# One board, three solving paths

## Creator

Start with dated news from a single day. Construct a connected 9×9 board of eight entries and keep source evidence for each clue. Generate candidate boards independently of the learning state so different versions can rank the same options.

A useful crossing should remove a plausible alternative. Imagine a six-letter performer. Both SINGER and DANCER end with R, so that crossing does little to distinguish them. An initial S would settle this particular choice. The creator can weight each crossing by the estimated likelihood that a reader solves the neighbouring entry.

## Readers and referee

The sports, entertainment and current affairs readers each see complete reporting for their interest and only headlines elsewhere. They read a wider pool before seeing any puzzle. Each session starts fresh. The referee owns the solution and reveals letters only after a correct answer.

## Evidence of learning

The planned creator pools attempts by topic familiarity, headline visibility and clue style. A Beta(2,2) prior keeps an isolated success or miss from dominating the next choice. A reader who never reached a word provides no direct evidence of that word's difficulty.

Train on five distinct days. Compare the initial and learned creator on three unseen days with the same candidate pools and fixed readers. Count how often each reader solves five or six entries, then report distance from that range and early exits. Show unchanged decisions and regressions alongside improvements. All results are pending.
