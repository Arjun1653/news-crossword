"""Re-check exported structure and legal transitions without consulting the solver."""
import re
from .clues import leaks
from .contracts import LIMITS, TOPICS, Article, Candidate, day
from .creator.grid import reconstruct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(puzzle):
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
    slots = {s.id: s for s in board.slots}
    answers = {w["id"]: w["answer"] for w in words}
    require(sorted(p["persona"] for p in puzzle["plays"]) == sorted(LIMITS), "reader mismatch")
    for play in puzzle["plays"]:
        require(set(play) == {"persona", "attempts", "words_solved", "gave_up"}
                and isinstance(play["attempts"], list), "expected only public play fields")
        streak, limit = 0, LIMITS[play["persona"]]
        solved, visible, past = set(), {}, {}
        for move in play["attempts"]:
            require(isinstance(move, dict) and set(move) == {"word", "guess"}
                    and type(move["word"]) is str and type(move["guess"]) is str,
                    "expected only public attempt fields")
            key, guess = move["word"], move["guess"]
            require(key in slots and key not in solved and streak < limit, "ineligible play")
            cells = list(slots[key].cells())
            pattern = "".join(visible.get(c, ".") for c in cells)
            require(guess == "" or (len(guess) == len(cells) and re.fullmatch("[A-Z]+", guess)
                    and all(a == "." or a == b for a, b in zip(pattern, guess))), "impossible guess")
            attempts = past.setdefault(key, {})
            require(len(attempts) < 2 and pattern not in attempts
                    and (not guess or guess not in attempts.values()), "ineligible retry")
            attempts[pattern] = guess
            if guess == answers[key]:
                solved.add(key)
                visible.update(zip(cells, guess))
                streak = 0
            else:
                streak += 1
        require(type(play["words_solved"]) is int and play["words_solved"] == len(solved)
                and play["gave_up"] is (streak == limit), "incorrect result")
        if streak < limit:
            for key in slots.keys() - solved:
                pattern = "".join(visible.get(c, ".") for c in slots[key].cells())
                require(key in past and (len(past[key]) == 2 or pattern in past[key]),
                        "player stopped early")
    return board
