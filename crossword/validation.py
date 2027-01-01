"""Re-check exported structure and legal transitions without consulting the solver."""
from .observations import observe
from .clues import leaks
from .contracts import TOPICS, Article, Candidate, day
from .creator.grid import reconstruct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(puzzle):
    board, _ = validate_round(puzzle)
    return board


def validate_round(puzzle):
    """Rebuild the board and derive immutable feedback solely from the export."""
    date = puzzle["news_date"]
    day(date)
    require(bool(puzzle["puzzle_id"]), "missing puzzle ID")
    words = puzzle["words"]
    entries = []
    for w in words:
        source = w["source"]
        require(source["published_date"] == date and source["url"].startswith("https://")
                and source["title"].strip(), "invalid source")
        require(w["topic"] in TOPICS and w["clue"].strip()
                and not leaks(w["answer"], w["clue"]), "invalid clue")
        require(type(w["row"]) is int and type(w["col"]) is int, "noninteger coordinate")
        entries.append(Candidate(w["answer"], w["clue"], "",
                                 Article(source["title"], source["url"], date, w["topic"], ""), ""))
    board = reconstruct(puzzle["grid"], entries)
    for s, e, w in zip(board.slots, board.entries, words, strict=True):
        require((s.id, s.direction, s.row, s.col, e.answer) ==
                (w["id"], w["direction"], w["row"], w["col"], w["answer"]), "word mismatch")
    return board, observe(board, puzzle.get("plays"))
