from .creator.clues import extract, location, terms
from .creator.generation import construct
from .creator.decision import compare_selectors
from .news import load_pool


def support(entry):
    """Record one-based paragraph coordinates in the cleaned snapshot."""
    a = entry.article
    lines = a.body.splitlines()
    paragraph = next(i for i, line in enumerate(lines, 1) if entry.answer in terms(line))
    return dict(answer=entry.answer, clue=entry.clue, style=entry.style, topic=a.topic,
                url=a.url, title=a.title, published_at=a.published_at,
                location=location(a, entry.evidence),
                corroboration=paragraph)


def prepare(config, date, root, *, generation_state=None):
    pool, skipped = load_pool(date, root)
    audit = []
    pairs = {}
    candidates, rejected = extract(pool, audit, pairs)
    if len({c.article.url for c in candidates}) < 8:
        raise ValueError(f"Fact bank failed (0/{config.search_budget} placements). "
                         f"Need clues from eight different stories on {date}. "
                         f"Found {len({c.article.url for c in candidates})}. "
                         f"Rejections {rejected}. Expand the approved same-day sources.")
    boards, search = construct(candidates, config.seed, config.search_budget,
                               {} if generation_state is None else generation_state, pairs=pairs)
    evidence = dict(rejections=audit, support=[support(c) for c in candidates],
                    articles=len(pool), skipped=skipped, clue_rejections=rejected,
                    clues=len(candidates), **search)
    return pool, candidates, boards, evidence


def build(config, date, root, counts, *, generation_state=None):
    pool, candidates, boards, evidence = prepare(config, date, root, generation_state=generation_state)
    comparison = compare_selectors(boards, candidates, counts)
    return boards[comparison["selection"]["selected"]], pool, evidence | comparison


def export(board, puzzle_id, date, plays):
    words = []
    for slot, entry in zip(board.slots, board.entries, strict=True):
        words.append(dict(id=slot.id, direction=slot.direction, row=slot.row, col=slot.col,
                          answer=entry.answer, clue=entry.clue, topic=entry.article.topic,
                          source=entry.article.source()))
    return dict(puzzle_id=puzzle_id, news_date=date, grid=list(board.grid),
                words=words, plays=plays)
