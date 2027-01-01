"""Rank legal guesses from a masked board, local recall and common vocabulary."""
from .reader import keywords

DEFINITIONS = {
    "SINGER": "artist performer vocals music concert songs stage tour",
    "DANCER": "artist performer movement stage ballet tour",
    "ACTOR": "performer film movie starring role cast cinema",
    "ALBUM": "record collection music songs released artist",
    "MEDAL": "award podium gold winner silver bronze athlete",
    "WICKET": "cricket bowler dismissal batter ball",
    "MERGER": "combine deal companies rivals single agreement",
    "BUDGET": "annual spending government plan revenue",
    "BANKER": "finance salary bank loans bonuses",
    "FINAL": "deciding tournament match champion title",
    "DEAL": "transfer agreement contract signs worth",
    "GOAL": "scored strike football net",
    "CUP": "winner team world football trophy",
    "RATE": "central bank interest percent",
    "PROFIT": "earnings company revenue quarter",
    "STOCK": "shares exchange market trading",
    "COACH": "manager team trainer players",
    "TEAM": "squad players club sports",
    "TOUR": "concert music band dates venues",
    "TITLE": "champion winner trophy",
}
SYNONYMS = {"film": "movie", "victory": "win", "award": "prize", "coach": "manager",
            "quarterly": "quarter", "bonuses": "bonus", "films": "movie"}


def concepts(words):
    return {SYNONYMS.get(w, w) for w in words}


def confidence(first, second):
    return .75 * first + .25 * (first - second)


def suggest(clue, pattern, memory, rejected=()):
    query = concepts(keywords(clue))
    guesses = {}
    visible = 1 - pattern.count(".") / len(pattern)

    def offer(word, context, strength, source):
        if len(word) != len(pattern) or word in rejected or word.lower() in keywords(clue):
            return
        if any(x != "." and x != y for x, y in zip(pattern, word)):
            return
        overlap = query & context
        if not overlap:
            return
        fit = len(overlap) / max(1, len(query))
        score = .5 * fit + .3 * strength + .2 * visible
        if word not in guesses or score > guesses[word]["score"]:
            guesses[word] = dict(word=word, score=score, source=source, cues=sorted(overlap))

    retrieved = sorted(memory, key=lambda f: -len(query & concepts(f.terms)))[:5]
    for fact in retrieved:
        context = concepts(fact.terms)
        for word in fact.terms:
            offer(word.upper(), context, 1, fact.source)
    for word, definition in DEFINITIONS.items():
        offer(word, concepts(keywords(definition)), .5, "vocabulary")
    choices = sorted(guesses.values(), key=lambda item: (-item["score"], item["word"]))
    first, second = ([x["score"] for x in choices[:2]] + [0, 0])[:2]
    return confidence(first, second), choices


def choose(board, memory, history):
    """A skipped slot costs nothing. An explicit empty guess is a move."""
    moves = []
    for slot in board.slots:
        pattern = "".join(board.grid[y][x] for y, x in slot.cells())
        past = history.get(slot.id, [])
        if past and (past[-1]["correct"] or len(past) >= 2 or pattern == past[-1]["pattern"]):
            continue
        conf, candidates = suggest(slot.clue, pattern, memory, [x["guess"] for x in past])
        guess = candidates[0]["word"] if conf >= .35 else ""
        moves.append(dict(word=slot.id, guess=guess, pattern=pattern,
                          confidence=conf, candidates=candidates[:5]))
    return max(moves, key=lambda m: m["confidence"], default=None)
