from .creator.clues import extract
from .creator.grid import generate
from .creator.select import digest, rank, variants
from .news import load_pool


def prepare(config, date, root):
    pool, skipped = load_pool(date, root)
    candidates, rejected = extract(pool)
    layouts, tried = generate(candidates, config.seed, config.search_budget)
    boards = variants(layouts, candidates)
    evidence = dict(articles=len(pool), skipped=skipped, clue_rejections=rejected,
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
