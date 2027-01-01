from .creator.clues import extract, terms
from .creator.grid import generate
from .creator.select import digest, rank, variants
from .news import load_pool


def support(entry):
    """Record one-based paragraph coordinates in the cleaned snapshot."""
    a = entry.article
    lines = a.body.splitlines()
    paragraph = next(i for i, line in enumerate(lines, 1) if entry.answer in terms(line))
    headline = entry.evidence == a.title
    return dict(answer=entry.answer, clue=entry.clue, style=entry.style, topic=a.topic,
                url=a.url, published_at=a.published_at,
                location="headline" if headline else f"paragraph {lines.index(entry.evidence)+1}",
                corroboration=paragraph)


def prepare(config, date, root):
    pool, skipped = load_pool(date, root)
    audit = []
    candidates, rejected = extract(pool, audit)
    if len({c.article.url for c in candidates}) < 8:
        raise ValueError(f"Need clues from eight different stories on {date}. "
                         f"Found {len({c.article.url for c in candidates})}. "
                         f"Rejections {rejected}. Expand the approved same-day sources.")
    layouts, tried = generate(candidates, config.seed, config.search_budget)
    boards = variants(layouts, candidates)
    evidence = dict(rejections=audit, support=[support(c) for c in candidates],
                    articles=len(pool), skipped=skipped, clue_rejections=rejected,
                    clues=len(candidates), placements=tried, layouts=len(layouts),
                    candidates=len(boards), pool_digest=digest(sorted(boards)),
                    search_exhausted=tried >= config.search_budget)
    return pool, candidates, boards, evidence


def build(config, date, root, counts):
    pool, candidates, boards, evidence = prepare(config, date, root)
    records = rank(boards, candidates, counts)
    evidence["ranking"] = records
    return boards[records[0]["id"]], pool, evidence


def export(board, puzzle_id, date, plays):
    words = []
    for slot, entry in zip(board.slots, board.entries, strict=True):
        words.append(dict(id=slot.id, direction=slot.direction, row=slot.row, col=slot.col,
                          answer=entry.answer, clue=entry.clue, topic=entry.article.topic,
                          source=entry.article.source()))
    return dict(puzzle_id=puzzle_id, news_date=date, grid=list(board.grid),
                words=words, plays=plays)
