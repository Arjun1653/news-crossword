"""Small in-memory controls for demonstrating what the real solver can see."""
from .contracts import Article, Board, LIMITS, Slot, TOPICS
from .player.reader import remember
from .player.solver import choose
from .validation import require


def proposal(board, memory):
    move = choose(board, memory, {})
    return move["guess"] or "blank"


def probe():
    """No solution, scores, articles on disk or model access are needed."""
    clue = Slot("1A", "across", 1, 1, 4, "First name of Verran")
    board = Board(("....",), (clue,))
    rows = []
    for topic in TOPICS:
        results = []
        for person in LIMITS:
            guesses = []
            for name in ("Mira", "Nora"):
                # Deliberately unpublishable test inputs, never passed to a news collector.
                item = Article("Local festival announces guest", "", "", topic,
                               f"Organisers welcomed {name} Verran to the festival.")
                guesses.append(proposal(board, remember([item], person)))
            allowed = person == topic + "_fan"
            require(guesses == (["MIRA", "NORA"] if allowed else ["blank", "blank"]),
                    "reader failed the body swap control")
            results.append(" -> ".join(guesses))
        rows.append((topic, *results))
    public = Article("Mira Verran opens local festival", "", "", "other", "No extra details.")
    shared = [proposal(board, remember([public], p)) for p in LIMITS]
    require(shared == ["MIRA"] * 3, "shared headline control failed")
    rows.append(("public headline", *shared))

    performance = Slot("1A", "across", 1, 1, 6, "Performer on a stage tour")
    crossing = []
    for pattern in ("......", ".....R", "S....R"):
        move = choose(Board((pattern,), (performance,)), (), {})
        crossing.append((pattern, ", ".join(c["word"] for c in move["candidates"]), move["guess"]))
    return rows, crossing


def show():
    rows, crossing = probe()
    print("FICTIONAL CONTROLS  /  No answer key or training")
    print("First name of Verran (4). The body changes from Mira to Nora.")
    print("The final row puts Mira in a headline for everyone.\n")
    for row in [("Where published", "Sports", "Entertainment", "Current affairs"), *rows]:
        print("".join(cell.ljust(20) for cell in row).rstrip())
    print("\nPerformer on a stage tour (6). Compare the same clue with different letters.")
    print("Pattern    Candidates              Guess")
    for pattern, options, guess in crossing:
        print(f"{pattern:11}{options:24}{guess}")
